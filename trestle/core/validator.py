# -*- mode:python; coding:utf-8 -*-
# Copyright (c) 2020 IBM Corp. All rights reserved.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at

#     https://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
"""Base class for all validators."""

import argparse
import logging
import pathlib
from abc import ABC, abstractmethod
from typing import Optional

import trestle.common.file_utils
from trestle.common.common_types import TopLevelOscalModel
from trestle.common.err import TrestleError
from trestle.common.model_utils import ModelUtils
from trestle.core import oscal_backward_compatibility
from trestle.core.commands.common.return_codes import CmdReturnCodes
from trestle.core.models.file_content_type import FileContentType

logger = logging.getLogger(__name__)


class Validator(ABC):
    """Validator base class."""

    def error_msg(self) -> Optional[str]:
        """Error message used to describe this validator."""
        # subclasses can override as needed
        return self.__doc__

    @abstractmethod
    def model_is_valid(
        self, model: TopLevelOscalModel, quiet: bool, trestle_root: Optional[pathlib.Path] = None
    ) -> bool:
        """
        Validate the model.

        args:
            model: An Oscal model that can be passed to the validator.
            quiet: Don't report msgs unless invalid.

        returns:
            Whether or not the model passed this validation test.
        """

    @staticmethod
    def _resolve_model_path(model_dir: pathlib.Path, model_type: str) -> pathlib.Path:
        """Resolve top-level model path preserving .yml/.yaml/.json extensions."""
        file_ext = FileContentType.path_to_file_extension(model_dir / model_type)
        if not file_ext:
            extension_type = trestle.common.file_utils.get_contextual_file_type(model_dir)
            file_ext = FileContentType.to_file_extension(extension_type)
        return model_dir / f'{model_type}{file_ext}'

    def validate(self, args: argparse.Namespace) -> int:
        """Perform the validation according to user options."""
        trestle_root = args.trestle_root  # trestle root is set via command line in args. Default is cwd.

        # validate by type - all of type or just specified by name
        if args.type:
            models = []
            if args.name:
                models = [args.name]
            else:
                models = ModelUtils.get_models_of_type(args.type, trestle_root)
            models_path = trestle_root / ModelUtils.model_type_to_model_dir(args.type)
            for m in models:
                model_dir = models_path / m
                if not model_dir.exists():
                    logger.warning(f'File load error File {model_dir} not found for load.')
                    return CmdReturnCodes.OSCAL_VALIDATION_ERROR.value
                model_path = self._resolve_model_path(model_dir, args.type)
                if _check_compat(model_path):
                    return CmdReturnCodes.OSCAL_VALIDATION_ERROR.value
                try:
                    _, _, model = ModelUtils.load_distributed(model_path, trestle_root)
                except TrestleError as e:
                    logger.error(f'INVALID: Model {model_path} failed to load:\n{e}')
                    return CmdReturnCodes.OSCAL_VALIDATION_ERROR.value
                if not self.model_is_valid(model, args.quiet, trestle_root):  # type: ignore
                    logger.info(f'INVALID: Model {model_path} did not pass the {self.error_msg()}')
                    return CmdReturnCodes.OSCAL_VALIDATION_ERROR.value
                if not args.quiet:
                    logger.info(f'VALID: Model {model_path} passed the {self.error_msg()}')
            return CmdReturnCodes.SUCCESS.value

        # validate all
        if args.all:
            model_tups = ModelUtils.get_all_models(trestle_root)
            for mt in model_tups:
                model_dir = trestle_root / ModelUtils.model_type_to_model_dir(mt[0]) / mt[1]
                model_path = self._resolve_model_path(model_dir, mt[0])
                if _check_compat(model_path):
                    return CmdReturnCodes.OSCAL_VALIDATION_ERROR.value
                try:
                    _, _, model = ModelUtils.load_distributed(model_path, trestle_root)
                except TrestleError as e:
                    logger.error(f'INVALID: Model {model_path} failed to load:\n{e}')
                    return CmdReturnCodes.OSCAL_VALIDATION_ERROR.value
                if not self.model_is_valid(model, args.quiet, trestle_root):  # type: ignore
                    logger.info(f'INVALID: Model {model_path} did not pass the {self.error_msg()}')
                    return CmdReturnCodes.OSCAL_VALIDATION_ERROR.value
                if not args.quiet:
                    logger.info(f'VALID: Model {model_path} passed the {self.error_msg()}')
            return CmdReturnCodes.SUCCESS.value

        # validate file
        if args.file:
            file_path = trestle_root / args.file
            if _check_compat(file_path):
                return CmdReturnCodes.OSCAL_VALIDATION_ERROR.value
            try:
                _, _, model = ModelUtils.load_distributed(file_path, trestle_root)
            except TrestleError as e:
                logger.error(f'INVALID: Model {file_path} failed to load:\n{e}')
                return CmdReturnCodes.OSCAL_VALIDATION_ERROR.value
            if not self.model_is_valid(model, args.quiet, trestle_root):  # type: ignore
                logger.info(f'INVALID: Model {file_path} did not pass the {self.error_msg()}')
                return CmdReturnCodes.OSCAL_VALIDATION_ERROR.value
            if not args.quiet:
                logger.info(f'VALID: Model {file_path} passed the {self.error_msg()}')
        return CmdReturnCodes.SUCCESS.value


def _check_compat(model_path: pathlib.Path) -> bool:
    """Run pre-parse OSCAL compatibility checks on a JSON file.

    Logs all issues found.  Returns True if any ERROR-level issues are present
    (meaning validation should be halted), False if only warnings or nothing.
    """
    if model_path.suffix != '.json':
        return False
    issues = oscal_backward_compatibility.check_file(model_path)
    if not issues:
        return False
    has_errors = False
    for issue in issues:
        if issue.severity == 'ERROR':
            logger.error(str(issue))
            has_errors = True
        else:
            logger.warning(str(issue))
    return has_errors
