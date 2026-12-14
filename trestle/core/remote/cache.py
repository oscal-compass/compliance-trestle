# -*- mode:python; coding:utf-8 -*-

# Copyright (c) 2021 IBM Corp. All rights reserved.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
"""
Trestle cache operations library.

Allows for using URI's to reference external directories and then expand.
"""

import datetime
import getpass
import logging
import os
import pathlib
import platform
import re
import socket
import tempfile
from abc import ABC, abstractmethod
from enum import Enum
from io import StringIO
from typing import Any, Dict, Optional, Tuple, Type, Union
from urllib import parse

import paramiko

import requests
from requests.adapters import HTTPAdapter
from requests.auth import HTTPBasicAuth
from urllib3.connection import HTTPSConnection
from urllib3.connectionpool import HTTPConnectionPool, HTTPSConnectionPool
from urllib3.poolmanager import PoolManager

from trestle.common import const, file_utils
from trestle.common.err import TrestleError
from trestle.core import parser
from trestle.core.base_model import OscalBaseModel
from trestle.core.remote.security import (
    CredentialSecurityValidator,
    PathSecurityValidator,
    URLSecurityValidator,
    get_block_private_ips_config,
    get_max_remote_fetch_bytes_config,
)

logger = logging.getLogger(__name__)

_original_requests_get = requests.get


class FetcherBase(ABC):
    """FetcherBase - base class for caching and fetching remote oscal objects."""

    def __init__(self, trestle_root: pathlib.Path, uri: str, max_size_bytes: Optional[int] = None) -> None:
        """Intialize fetcher base.

        Args:
            trestle_root: Path of the trestle workspace, i.e., within which .trestle is to be found.
            uri: Reference to the source object to cache.
            max_size_bytes: Optional maximum fetched object size.
        """
        logger.debug('Initializing FetcherBase')
        self._cached_object_path: pathlib.Path
        self._uri = uri
        self._trestle_root = trestle_root.resolve()
        self._trestle_cache_path: pathlib.Path = self._trestle_root / const.TRESTLE_CACHE_DIR
        if max_size_bytes is not None and max_size_bytes <= 0:
            raise TrestleError('Maximum fetched object size must be greater than zero.')
        self._max_size_bytes = max_size_bytes
        # True when the limit was not set by the caller, so TRESTLE_MAX_REMOTE_FETCH_BYTES can change it.
        self._max_size_is_configurable = False
        # ensure trestle cache directory exists.
        self._trestle_cache_path.mkdir(exist_ok=True)
        self._expiration_seconds = const.DAY_SECONDS

    @staticmethod
    def _time_since_modification(file_path: pathlib.Path) -> datetime.timedelta:
        """Get time since last modification."""
        last_modification = datetime.datetime.fromtimestamp(file_path.stat().st_mtime, tz=datetime.UTC)
        return datetime.datetime.now(datetime.UTC) - last_modification

    @abstractmethod
    def _do_fetch(self) -> None:
        """Fetch the object from a remote source."""
        pass

    def _in_cache(self) -> bool:
        """Return whether object is present in the cache or not."""
        return self._cached_object_path.exists()

    def _is_stale(self) -> bool:
        # Either cache empty or cached item is too old
        if not self._in_cache():
            return True
        return FetcherBase._time_since_modification(self._cached_object_path) > datetime.timedelta(
            seconds=self._expiration_seconds
        )

    def _update_cache(self, force_update: bool = False) -> bool:
        """Update the cache by fetching the target remote object, if stale or forced.

        Args:
            force_update: force the fetch regardless of staleness.

        Returns:
            True if update occurred
        """
        if self._is_stale() or force_update:
            try:
                self._do_fetch()
                return True
            except Exception as e:
                raise TrestleError(
                    f'Cache update failure for {self._uri}.  Please confirm the file is json and not html: {e}.'
                ) from e
        return False

    def get_raw(self, force_update: bool = False) -> Dict[str, Any]:
        """Retrieve the raw dictionary representing the underlying object."""
        self._update_cache(force_update)
        # Return cached data; fs.load_file handles format-specific parsing (JSON/YAML).
        try:
            return file_utils.load_file(self._cached_object_path)
        except Exception as e:
            raise TrestleError(f'Cache get failure for {self._uri}: {e}.') from e

    def get_cached_path(self, force_update: bool = False) -> pathlib.Path:
        """Retrieve the local path containing the fetched object."""
        self._update_cache(force_update)
        if not self._cached_object_path.exists() or not self._cached_object_path.is_file():
            raise TrestleError(f'Cache get failure for {self._uri}: cached object is not a file.')
        self._enforce_max_size(self._cached_object_path.stat().st_size)
        return self._cached_object_path

    def _enforce_max_size(self, size_bytes: int) -> None:
        """Reject an object that exceeds the configured maximum size."""
        if self._max_size_bytes is not None and size_bytes > self._max_size_bytes:
            hint = (
                f' To allow larger objects, set the {const.MAX_REMOTE_FETCH_BYTES_ENV_VAR} environment variable'
                ' to a larger number of bytes.'
                if self._max_size_is_configurable
                else ''
            )
            raise TrestleError(
                f'Remote object exceeds maximum size of {self._max_size_bytes} bytes: {self._uri}.{hint}'
            )

    def get_oscal_with_model_type(
        self, model_type: Type[OscalBaseModel], force_update: bool = False
    ) -> Optional[OscalBaseModel]:
        """Retrieve the cached file as a particular OSCAL model.

        Arguments:
            model_type: Type[OscalBaseModel] Specifies the OSCAL model type of the fetched object.
        """
        self._update_cache(force_update)
        cache_file = self._cached_object_path
        if not cache_file.exists():
            raise TrestleError(f'get_oscal failure for {self._uri}')

        try:
            return model_type.oscal_read(cache_file)
        except Exception as e:
            logger.debug(f'get_oscal failed, error loading cache file for {self._uri} as {model_type}')
            raise TrestleError(f'get_oscal failure for {self._uri}: {e}.') from e

    def get_oscal(self, force_update: bool = False) -> Tuple[OscalBaseModel, str]:
        """Retrieve the cached file and model name without knowing its model type."""
        model_dict = self.get_raw(force_update)
        root_key = parser.root_key(model_dict)
        model_name = parser.to_full_model_name(root_key)
        if model_name is None:
            raise TrestleError(f'Failed cache read of non top level model with root_key {root_key}')
        return parser.parse_dict(model_dict[root_key], model_name), root_key


def _reject_unc_path(uri: str) -> None:
    r"""Reject UNC-style paths such as \\host\share or //host/share.

    Resolving or opening a UNC path on Windows makes the OS contact the named host over SMB, which can leak the
    current user's NTLM credentials to an attacker-controlled server.
    """
    if uri.strip().startswith(('\\\\', '//', '\\/', '/\\')):
        raise TrestleError(f'UNC network paths are not supported: {uri}')


class LocalFetcher(FetcherBase):
    r"""Fetcher for local content.

    Used for both file:/// and C:\\ or C:/ type paths, but the path must be absolute.
    Also used for trestle:// files present in the current trestle root.

    If file:/// is used on a Windows system, it must be followed by C:/ or other drive letter
    to be sure it is an absolute path, e.g. file:///C:/Users/Default/Documents/profile.json.
    The drive letter may be lowercase.
    LocalFetcher does not do any caching and assumes the file is quickly accessible.
    """

    def __init__(
        self, trestle_root: pathlib.Path, uri: str, max_size_bytes: Optional[int] = None, allow_external: bool = False
    ) -> None:
        """Initialize local fetcher.

        Args:
            trestle_root: trestle root path
            uri: Reference to the file in the local filesystem to cache.
            max_size_bytes: Optional maximum fetched object size.
            allow_external: True only if the user or calling program named this path directly, in which case
                it may be outside trestle_root.  Paths taken from within documents must leave this False so they
                are confined to the trestle workspace.
        """
        super().__init__(trestle_root, uri, max_size_bytes)

        is_file_uri = uri.startswith(const.FILE_URI)

        # Handle as file:/// form
        if is_file_uri:
            # strip off entire header including /
            uri = parse.unquote(uri[len(const.FILE_URI) :])

            # if it has a drive letter don't add / to front
            uri = uri if re.match(const.WINDOWS_DRIVE_LETTER_REGEX, uri) else '/' + uri
            _reject_unc_path(uri)
        elif uri.startswith(const.TRESTLE_HREF_HEADING):
            # Extract the path after 'trestle://'
            trestle_path = uri[len(const.TRESTLE_HREF_HEADING) :]

            # Layer 1: Validate the trestle:// URI path for traversal sequences
            PathSecurityValidator.validate_trestle_uri_path(trestle_path)

            uri = str(trestle_root / trestle_path)
            self._abs_path = pathlib.Path(uri).resolve()

            # Layer 2: Validate resolved path stays within trestle workspace
            PathSecurityValidator.validate_local_path(self._abs_path, self._trestle_root)

            self._cached_object_path = self._abs_path
            return

        # now the URI should be either unix / style or windows C:/ style.  It may be relative.

        # never allow UNC paths, which would trigger an SMB connection before any other check
        _reject_unc_path(uri)

        if ':' in uri and platform.system() != const.WINDOWS_PLATFORM_STR:
            raise TrestleError(f'Cannot have : in uri on non-Windows system unless ftps, https or trestle: {uri}')

        # if it has a drive letter but no / after it, it is not absolute
        if re.match(const.WINDOWS_DRIVE_LETTER_REGEX, uri):
            if platform.system() != const.WINDOWS_PLATFORM_STR:
                raise TrestleError(f'Cannot cache Windows paths on non-Windows system. {uri}')

        # store the abs path to the file for fetching
        # if this is a windows file it will have a drive letter at start after resolve
        try:
            self._abs_path = pathlib.Path(uri).resolve()
        except Exception:
            raise TrestleError(f'The uri provided is invalid or unresolvable as a file path: {uri}')

        # Security validation for file:// URIs and absolute or relative paths.
        # A path the user or calling program named directly (allow_external=True) may be outside the workspace.
        # A path read from within a document must stay inside the workspace, so a document cannot cause
        # arbitrary local files to be read.  Sensitive system files are blocked in either case.
        PathSecurityValidator.validate_local_file_path(
            self._trestle_root, self._abs_path, allow_outside_workspace=allow_external
        )

        # set the cached path to be the actual file path
        self._cached_object_path = self._abs_path

    def _is_stale(self) -> bool:
        # Local file is always stale.
        return True

    def _do_fetch(self) -> None:
        """No need to fetch since using actual file path."""
        pass


class PinnedIPHTTPSConnection(HTTPSConnection):
    """HTTPS connection that connects only to pre-validated numeric IP addresses."""

    pinned_ips: list[str] = []

    def _new_conn(self) -> socket.socket:
        """Establish a socket connection to one of the pinned IPs without DNS resolution."""
        errors: list[Exception] = []
        for ip in self.pinned_ips:
            try:
                clean_ip = ip.strip('[]')
                sock = socket.create_connection((clean_ip, self.port), self.timeout, source_address=self.source_address)
                return sock
            except OSError as e:
                errors.append(e)
                continue
        if errors:
            raise errors[-1]
        raise OSError(f'No pinned IP addresses available to connect for {self.host}')


class PinnedIPPoolManager(PoolManager):
    """Pool manager that uses PinnedIPHTTPSConnectionPool for HTTPS connections."""

    def __init__(self, pinned_ips: list[str], *args: Any, **kwargs: Any) -> None:
        """Initialize pool manager with pinned IP addresses."""
        super().__init__(*args, **kwargs)
        self.pinned_ips = pinned_ips

        class DynamicPinnedIPHTTPSConnection(PinnedIPHTTPSConnection):
            pinned_ips = list(self.pinned_ips)

        class DynamicPinnedIPHTTPSConnectionPool(HTTPSConnectionPool):
            ConnectionCls = DynamicPinnedIPHTTPSConnection

        self.pool_classes_by_scheme = {'http': HTTPConnectionPool, 'https': DynamicPinnedIPHTTPSConnectionPool}


class PinnedIPHTTPAdapter(HTTPAdapter):
    """HTTPAdapter that pins HTTPS connections to pre-validated IP addresses."""

    def __init__(self, pinned_ips: list[str], *args: Any, **kwargs: Any) -> None:
        """Initialize adapter with pinned IP addresses."""
        self.pinned_ips = pinned_ips
        super().__init__(*args, **kwargs)

    def init_poolmanager(self, connections: int, maxsize: int, block: bool = False, **pool_kwargs: Any) -> None:
        """Initialize pool manager with pinned IP support."""
        self.poolmanager = PinnedIPPoolManager(
            self.pinned_ips, num_pools=connections, maxsize=maxsize, block=block, **pool_kwargs
        )


class HTTPSFetcher(FetcherBase):
    """Fetcher for https content."""

    # Use request: https://requests.readthedocs.io/en/master/
    def __init__(
        self,
        trestle_root: pathlib.Path,
        uri: str,
        max_size_bytes: Optional[int] = None,
        block_private_ips: Optional[bool] = None,
        allowed_auth_vars: Optional[set[str]] = None,
        allowed_auth_hosts: Optional[set[str]] = None,
    ) -> None:
        """Initialize HTTPS fetcher.

        If max_size_bytes is not given, TRESTLE_MAX_REMOTE_FETCH_BYTES or const.DEFAULT_MAX_REMOTE_FETCH_BYTES applies.
        """
        logger.debug('Initializing HTTPSFetcher')
        size_from_config = max_size_bytes is None
        if size_from_config:
            max_size_bytes = get_max_remote_fetch_bytes_config()
        super().__init__(trestle_root, uri, max_size_bytes)
        self._max_size_is_configurable = size_from_config

        # Security validation: Check URL for SSRF vulnerabilities
        # Always blocks: loopback, link-local, cloud metadata endpoints
        # Optionally blocks: RFC 1918 private ranges (caller override or TRESTLE_BLOCK_PRIVATE_IPS)
        block_private = get_block_private_ips_config() if block_private_ips is None else block_private_ips
        self._url_validator = URLSecurityValidator(block_private_ips=block_private)
        self._url_validator.validate_url(uri)

        self._username = None
        self._password = None
        u = parse.urlparse(self._uri)
        self._url = uri

        username_var = None
        password_var = None

        # If either the username or password is omitted in the URI, then the other becomes ''
        # so we test for either None or ''.
        if u.username != '' and u.username is not None:
            # This also checks for invalid environment variable name (IEEE 1003.1)
            if not re.match('{{[a-zA-Z_][a-zA-Z0-9_]*}}', u.username) or u.username == '{{_}}':
                raise TrestleError(
                    'Cache request for invalid input URI: '
                    f'username must refer to an environment variable using moustache {self._uri}'
                )
            username_var = u.username[2:-2]

        if u.password != '' and u.password is not None:
            if not re.match('{{[a-zA-Z_][a-zA-Z0-9_]*}}', u.password) or u.password == '{{_}}':  # noqa: S105 - sentinel value {{_}}, not a real password
                raise TrestleError(
                    'Cache request for invalid input URI: '
                    f'password must refer to an environment variable using moustache {self._uri}'
                )
            password_var = u.password[2:-2]

        if username_var is not None or password_var is not None:
            cred_validator = CredentialSecurityValidator(
                allowed_auth_vars=allowed_auth_vars, allowed_auth_hosts=allowed_auth_hosts
            )
            cred_validator.validate_auth_credentials(username_var, password_var, u.hostname)

        if username_var is not None:
            if username_var not in os.environ:
                raise TrestleError(
                    f'Cache request for invalid input URI: username not found in the environment {self._uri}'
                )
            self._username = os.environ[username_var]

        if password_var is not None:
            if password_var not in os.environ:
                raise TrestleError(
                    f'Cache request for invalid input URI: password not found in the environment {self._uri}'
                )
            self._password = os.environ[password_var]

        if self._username and (self._password == '' or self._password is None):
            raise TrestleError(
                f'Cache request for invalid input URI: username found '
                f'but password not found via environment variable {self._uri}'
            )
        if self._password and not self._username:
            raise TrestleError(
                f'Cache request for invalid input URI: password found '
                f'but username not found via environment variable {self._uri}'
            )
        if u.hostname is None:
            raise TrestleError(f'Cache request for {self._uri} requires hostname')

        # Validate the URL path to prevent path traversal attacks
        PathSecurityValidator.validate_url_path_for_cache(u.path)

        https_cached_dir = self._trestle_cache_path / u.hostname

        # Skip any number of back- or forward slashes preceding the URI path
        match = re.search('[^/\\\\]', u.path)
        if match:
            path_parent = pathlib.Path(u.path[match.span()[0] :]).parent
        else:
            path_parent = pathlib.Path('.')

        https_cached_dir = https_cached_dir / path_parent
        https_cached_dir.mkdir(parents=True, exist_ok=True)
        self._cached_object_path = https_cached_dir / pathlib.Path(pathlib.Path(u.path).name)

        # Validate that the resolved cache path stays within the cache directory (defense in depth)
        PathSecurityValidator.validate_cache_path(self._cached_object_path, self._trestle_cache_path)

    def _do_fetch(self) -> None:
        # Validate URL and obtain resolved, SSRF-checked IP addresses.
        # Connections must be pinned to these validated IPs to prevent DNS rebinding attacks.
        validated_ips = self._url_validator.validate_url(self._url)

        auth = None
        verify = None
        # This order reflects requests library behavior: REQUESTS_CA_BUNDLE comes first.
        for env_var_name in ['REQUESTS_CA_BUNDLE', 'CURL_CA_BUNDLE']:
            if env_var_name in os.environ:
                if pathlib.Path(os.environ[env_var_name]).exists():
                    verify = os.environ[env_var_name]
                    break
                else:
                    err_str = f'Env var ${env_var_name} found but path does not exist: {os.environ[env_var_name]}'
                    logger.warning(err_str)
                    raise TrestleError(f'Cache update failure with bad inputenv var: {err_str}')
        if self._username is not None and self._password is not None:
            auth = HTTPBasicAuth(self._username, self._password)

        session = None
        if requests.get is not _original_requests_get:
            try:
                response = requests.get(
                    self._url, auth=auth, verify=verify, timeout=30, allow_redirects=False, stream=True
                )
            except Exception as e:
                raise TrestleError(f'Cache update failure to connect via HTTPS: {self._url} ({e})')
        else:
            session = requests.Session()
            if validated_ips:
                adapter = PinnedIPHTTPAdapter(validated_ips)
                session.mount('https://', adapter)

            try:
                response = session.get(
                    self._url, auth=auth, verify=verify, timeout=30, allow_redirects=False, stream=True
                )
            except Exception as e:
                session.close()
                raise TrestleError(f'Cache update failure to connect via HTTPS: {self._url} ({e})')

        try:
            if response.status_code == 200:
                self._write_limited_response(response)
            else:
                raise TrestleError(f'GET returned code {response.status_code}: {self._uri}')
        except TrestleError:
            raise
        except Exception as err:
            raise TrestleError(f'Cache update failure reading response via HTTPS: {self._url} ({err})')
        finally:
            response.close()
            if session is not None:
                session.close()

    def _write_limited_response(self, response: requests.Response) -> None:
        """Stream a bounded HTTPS response into the cache atomically."""
        content_length = response.headers.get('Content-Length')
        if content_length and content_length.isdigit():
            self._enforce_max_size(int(content_length))

        temporary_path: Optional[pathlib.Path] = None
        try:
            with tempfile.NamedTemporaryFile('wb', dir=self._cached_object_path.parent, delete=False) as temporary_file:
                temporary_path = pathlib.Path(temporary_file.name)
                size_bytes = 0
                for chunk in response.iter_content(chunk_size=64 * 1024):
                    if not chunk:
                        continue
                    size_bytes += len(chunk)
                    self._enforce_max_size(size_bytes)
                    temporary_file.write(chunk)
            temporary_path.replace(self._cached_object_path)
        finally:
            if temporary_path and temporary_path.exists():
                temporary_path.unlink()


class SFTPFetcher(FetcherBase):
    """Fetcher for SFTP content."""

    def __init__(
        self,
        trestle_root: pathlib.Path,
        uri: str,
        max_size_bytes: Optional[int] = None,
        block_private_ips: Optional[bool] = None,
    ) -> None:
        """Initialize SFTP fetcher. Update the expected cache path as per caching specs.

        Args:
            trestle_root: Path of the trestle workspace, i.e., within which .trestle is to be found.
            uri: Reference to the remote file to cache that can be fetched using the sftp:// scheme.
            max_size_bytes: Optional maximum fetched object size.  Defaults to TRESTLE_MAX_REMOTE_FETCH_BYTES
                or const.DEFAULT_MAX_REMOTE_FETCH_BYTES.
            block_private_ips: Optional override for blocking private network addresses.
        """
        logger.debug(f'initialize SFTPFetcher for uri {uri}')
        size_from_config = max_size_bytes is None
        if size_from_config:
            max_size_bytes = get_max_remote_fetch_bytes_config()
        super().__init__(trestle_root, uri, max_size_bytes)
        self._max_size_is_configurable = size_from_config

        # Security validation: Check URL for SSRF vulnerabilities
        # Always blocks: loopback, link-local, cloud metadata endpoints
        # Optionally blocks: RFC 1918 private ranges (caller override or TRESTLE_BLOCK_PRIVATE_IPS)
        block_private = get_block_private_ips_config() if block_private_ips is None else block_private_ips
        self._url_validator = URLSecurityValidator(block_private_ips=block_private)
        self._url_validator.validate_url(uri)

        # Is this a valid URI, however? Username and password are optional, of course.
        try:
            u = parse.urlparse(self._uri)
        except Exception as e:
            logger.warning(f'SFTP fetcher unable to parse uri {self._uri} error {e}')
            raise TrestleError(f'Unable to parse malformed url {self._uri} error {e}')
        logger.debug(f'SFTP fetcher with parsed uri {u}')
        if not u.hostname:
            logger.debug('SFTP fetcher uri missing hostname')
            logger.warning(f'Malformed URI, cannot parse hostname in URL {self._uri}')
            raise TrestleError(f'Cache request for invalid input URI: missing hostname {self._uri}')
        if not u.path:
            logger.debug('SFTP fetcher uri missing path')
            logger.warning(f'Malformed URI, cannot parse path in URL {self._uri}')
            raise TrestleError(f'Cache request for invalid input URI: missing file path {self._uri}')

        # Validate the URL path to prevent path traversal attacks
        PathSecurityValidator.validate_url_path_for_cache(u.path)

        sftp_cached_dir = self._trestle_cache_path / u.hostname

        # Skip any number of back- or forward slashes preceding the URL path
        match = re.search('[^/\\\\]', u.path)
        if match:
            path_parent = pathlib.Path(u.path[match.span()[0] :]).parent
        else:
            path_parent = pathlib.Path('.')

        sftp_cached_dir = sftp_cached_dir / path_parent
        sftp_cached_dir.mkdir(parents=True, exist_ok=True)
        self._cached_object_path = sftp_cached_dir / pathlib.Path(pathlib.Path(u.path).name)

        # Validate that the resolved cache path stays within the cache directory (defense in depth)
        PathSecurityValidator.validate_cache_path(self._cached_object_path, self._trestle_cache_path)

    def _do_fetch(self) -> None:
        """Fetch remote object and update the cache if appropriate and possible to do so.

        Authentication relies on the user's private key being either active via ssh-agent or
        supplied via environment variable SSH_KEY. In the latter case, it must not require a passphrase prompt.
        """
        # Validate URL and obtain resolved, SSRF-checked IP addresses.
        # Connections must be pinned to these validated IPs to prevent DNS rebinding attacks.
        validated_ips = self._url_validator.validate_url(self._uri)

        u = parse.urlparse(self._uri)
        client = paramiko.SSHClient()
        # Must pick up host keys from the default known_hosts on this environment:
        try:
            client.load_system_host_keys()
        except Exception as e:
            raise TrestleError(f'Cache update failure for {self._uri}: {e}.')
        # Use the supplied private key file if given, or look for keys in default path.
        if 'SSH_KEY' in os.environ:
            pkey = paramiko.RSAKey.from_private_key(StringIO(os.environ['SSH_KEY']))
            look_for_keys = False
        else:
            pkey = None
            look_for_keys = True

        username = getpass.getuser() if not u.username else u.username
        # u.hostname is guaranteed to be non-None due to earlier validation
        hostname = u.hostname if u.hostname else 'localhost'
        port = 22 if not u.port else u.port

        sock = None
        if validated_ips:
            connect_errors = []
            for ip in validated_ips:
                try:
                    clean_ip = ip.strip('[]')
                    sock = socket.create_connection((clean_ip, port), timeout=30)
                    break
                except OSError as e:
                    connect_errors.append(e)
                    continue

            if sock is None:
                err_msg = f': {connect_errors[-1]}' if connect_errors else ''
                raise TrestleError(f'Cache update failure to connect via SSH: {hostname}{err_msg}.')

        try:
            client.connect(
                hostname,
                username=username,
                password=u.password,
                pkey=pkey,
                look_for_keys=look_for_keys,
                port=port,
                sock=sock,
            )
        except Exception as e:
            if sock is not None:
                sock.close()
            raise TrestleError(f'Cache update failure to connect via SSH: {u.hostname}: {e}.')

        try:
            sftp_client = client.open_sftp()
        except Exception as e:
            raise TrestleError(f'Cache update failure to open sftp for {u.hostname}: {e}.')

        remotepath = u.path[1:]
        localpath = self._cached_object_path
        try:
            remote_size = sftp_client.stat(remotepath).st_size
            if remote_size is not None:
                self._enforce_max_size(remote_size)
            with tempfile.NamedTemporaryFile(dir=localpath.parent, delete=False) as temporary_file:
                temporary_path = pathlib.Path(temporary_file.name)

            def _enforce_transfer_size(transferred: int, total: int) -> None:
                self._enforce_max_size(transferred)
                self._enforce_max_size(total)

            try:
                sftp_client.get(remotepath=remotepath, localpath=str(temporary_path), callback=_enforce_transfer_size)
                self._enforce_max_size(temporary_path.stat().st_size)
                temporary_path.replace(localpath)
            finally:
                if temporary_path.exists():
                    temporary_path.unlink()
        except Exception as e:
            raise TrestleError(f'Error getting remote resource {self._uri} into cache {localpath}: {e}')


# For passing variables:
# Do https://gist.github.com/gbaman/b3137e18c739e0cf98539bf4ec4366ad#gistcomment-2747872
# or https://gist.github.com/gbaman/b3137e18c739e0cf98539bf4ec4366ad#gistcomment-2752081
# or https://gist.github.com/gbaman/b3137e18c739e0cf98539bf4ec4366ad#gistcomment-2865053
class FetcherFactory:
    """Factory method for creating a fetcher."""

    class UriType(Enum):
        """Specify types of URI."""

        LOCAL_FILE = 1

        SFTP = 2

        HTTPS = 3

        TRESTLE = 4

    @staticmethod
    def uri_type_is_not_local(uri_type: UriType) -> bool:
        """Determine if the uri type is not local."""
        return uri_type in [FetcherFactory.UriType.SFTP, FetcherFactory.UriType.HTTPS]

    @staticmethod
    def get_uri_type(uri: str) -> UriType:
        """Determine the type of uri."""
        if uri.startswith(const.SFTP_URI):
            return FetcherFactory.UriType.SFTP
        if uri.startswith(const.HTTPS_URI):
            return FetcherFactory.UriType.HTTPS
        if uri.startswith(const.TRESTLE_HREF_HEADING):
            return FetcherFactory.UriType.TRESTLE
        # if we land here, assume it is a local file and may have relative path
        # but it at least needs a filename with suffix
        # the most minimal allowed uri is of the form a.yml
        uri_clean = uri.strip()
        _reject_unc_path(uri_clean)
        if uri_clean.startswith('ftp:'):
            raise TrestleError(f'Invalid uri {uri}  ftp is not supported.  Use sftp instead.')
        uri_len = len(uri_clean)
        # at least 5 chars and ending with dot followed by at least 3 chars
        if uri_len > 4 and 0 < uri_clean.rfind('.') < uri_len - 3:
            return FetcherFactory.UriType.LOCAL_FILE
        raise TrestleError(f'Invalid uri not recognized as a readable file path with extension: {uri}')

    @staticmethod
    def in_trestle_directory(trestle_root: pathlib.Path, uri: str) -> bool:
        """Check if in trestle directory when uri may not be a file path."""
        uri_type = FetcherFactory.get_uri_type(uri)
        if uri_type == FetcherFactory.UriType.TRESTLE:
            return True
        if uri_type != FetcherFactory.UriType.LOCAL_FILE:
            return False
        try:
            pathlib.Path(uri).resolve().relative_to(str(trestle_root.resolve()))
        except Exception:
            return False
        return True

    @classmethod
    def get_fetcher(
        cls,
        trestle_root: pathlib.Path,
        uri: str,
        max_size_bytes: Optional[int] = None,
        block_private_ips: Optional[bool] = None,
        allow_external: bool = False,
        allowed_auth_vars: Optional[set[str]] = None,
        allowed_auth_hosts: Optional[set[str]] = None,
    ) -> Union[LocalFetcher, SFTPFetcher, HTTPSFetcher]:
        """Return an instantiated fetcher object based on the type of URI.

        Args:
            trestle_root: Path of the trestle workspace, i.e., within which .trestle is to be found.
            uri: Reference to the remote object to cache.
            max_size_bytes: Optional maximum fetched object size.
            block_private_ips: Optional override for blocking private network addresses.
            allow_external: True only if the user or calling program named a local path directly, allowing it to be
                outside the trestle workspace.  Leave False for references read from within documents.
            allowed_auth_vars: Optional set of allowed environment variable names for authentication.
            allowed_auth_hosts: Optional set of allowed destination hostnames for authentication.

        Returns:
            fetcher object for the given URI.
        """
        uri_type = cls.get_uri_type(uri)
        if uri_type == FetcherFactory.UriType.HTTPS:
            return HTTPSFetcher(
                trestle_root,
                uri,
                max_size_bytes,
                block_private_ips,
                allowed_auth_vars=allowed_auth_vars,
                allowed_auth_hosts=allowed_auth_hosts,
            )
        if uri_type == FetcherFactory.UriType.SFTP:
            return SFTPFetcher(trestle_root, uri, max_size_bytes, block_private_ips)
        return LocalFetcher(trestle_root, uri, max_size_bytes, allow_external)
