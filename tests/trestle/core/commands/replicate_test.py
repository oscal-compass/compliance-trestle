# Copyright (c) 2020 IBM Corp. All rights reserved.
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
"""Tests for trestle replicate command."""

import argparse
import shutil
import sys
from pathlib import Path

import pytest
from _pytest.monkeypatch import MonkeyPatch

import trestle.common.err as err
from tests import test_utils
from trestle.cli import Trestle
from trestle.common import const
from trestle.common.model_utils import ModelUtils
from trestle.core.commands import create
from trestle.core.commands.replicate import ReplicateCmd
from trestle.oscal.catalog import Catalog

subcommand_list = const.MODEL_TYPE_LIST


def mock_return(*args, **kwargs):
    """Mock successful function call with no return value."""
    return


def _copy_local(source_model_path, source_model_name, model_alias):
    plural_alias = ModelUtils.model_type_to_model_dir(model_alias)
    full_model_path = source_model_path / plural_alias / source_model_name
    local_model_path = Path(plural_alias) / source_model_name
    shutil.rmtree(local_model_path, ignore_errors=True)
    shutil.copytree(full_model_path, local_model_path)


def test_replicate_cmd_no_file(tmp_trestle_dir: Path, monkeypatch: MonkeyPatch) -> None:
    """Confirm failure when file does not exist."""
    for subcommand in subcommand_list:
        test_args = f'trestle replicate {subcommand} -n mock_file_name -o random_named_{subcommand}'.split()
        monkeypatch.setattr(sys, 'argv', test_args)
        rc = Trestle().run()
        assert rc != 0


@pytest.mark.parametrize('regen', ['', '-r'])
def test_replicate_cmd(testdata_dir, tmp_trestle_dir, regen, monkeypatch: MonkeyPatch) -> None:
    """Test replicate command."""
    # prepare trestle project dir with the file
    test_utils.ensure_trestle_config_dir(tmp_trestle_dir)

    test_data_source = testdata_dir / 'split_merge/step4_split_groups_array'

    source_name = 'mycatalog'
    rep_name = 'repcatalog'
    _copy_local(test_data_source, source_name, 'catalog')

    catalogs_dir = tmp_trestle_dir / 'catalogs/'
    rep_file = catalogs_dir / rep_name / 'catalog.json'

    # execute the command to replicate the model into replicated
    test_args = f'trestle replicate catalog -n {source_name} -o {rep_name} {regen}'.split()
    monkeypatch.setattr(sys, 'argv', test_args)
    rc = Trestle().run()
    assert rc == 0

    # now load the replicate and compare

    rep_model_type, rep_model_alias, rep_model_instance = ModelUtils.load_distributed(rep_file, tmp_trestle_dir)

    expected_model_type, _ = ModelUtils.get_stripped_model_type(rep_file.resolve(), tmp_trestle_dir)

    expected_model_instance = Catalog.oscal_read(testdata_dir / 'split_merge/load_distributed/catalog.json')

    assert rep_model_type == expected_model_type
    assert rep_model_alias == 'catalog'
    # last modified should be different
    assert expected_model_instance.metadata.last_modified != rep_model_instance.metadata.last_modified
    # set last modified equal so that equality can pass
    expected_model_instance.metadata.last_modified = rep_model_instance.metadata.last_modified
    assert (expected_model_instance == rep_model_instance) == (regen == '')


@pytest.mark.parametrize('regen', ['', '-r'])
def test_replicate_cmd_failures(testdata_dir, tmp_trestle_dir, regen, monkeypatch: MonkeyPatch) -> None:
    """Test replicate command failure paths."""

    def load_distributed_permission_error(*args, **kwargs):
        raise PermissionError

    def load_distributed_error(*args, **kwargs):
        raise err.TrestleError('load_distributed_error')

    def load_distributed_return(*args, **kwargs):
        model_instance = Catalog.oscal_read(local_data_file)
        return any, 'catalog', model_instance

    def execute_trestle_error(*args, **kwargs):
        raise err.TrestleError('execute_trestle_error')

    # prepare trestle project dir with the file
    test_utils.ensure_trestle_config_dir(tmp_trestle_dir)
    source_name = 'minimal_catalog'
    test_data_file = testdata_dir / 'json' / (source_name + '.json')
    catalogs_dir = Path('catalogs/')
    local_data_file = catalogs_dir / source_name / 'catalog.json'
    (catalogs_dir / source_name).mkdir()
    shutil.copy(test_data_file, local_data_file)
    rep_name = 'repcatalog'
    rep_file = catalogs_dir / rep_name / 'catalog.json'
    shutil.rmtree(catalogs_dir / rep_name, ignore_errors=True)
    (catalogs_dir / rep_name).mkdir()

    # now create pre-existing replica to force error
    rep_file.touch()

    test_args = f'trestle replicate catalog -n {source_name} -o {rep_name} -tr {tmp_trestle_dir}'.split()
    monkeypatch.setattr(sys, 'argv', test_args)
    rc = Trestle().run()
    assert rc == 1

    shutil.rmtree(catalogs_dir / rep_name, ignore_errors=True)

    args = argparse.Namespace(
        trestle_root=tmp_trestle_dir, name=source_name, output=rep_name, verbose=0, regenerate=False
    )

    # Force PermissionError:
    monkeypatch.setattr(
        'trestle.core.commands.replicate.ModelUtils.load_distributed', load_distributed_permission_error
    )
    with pytest.raises(PermissionError):
        ReplicateCmd.replicate_object('catalog', args)

    # Force TrestleError only:
    monkeypatch.setattr('trestle.core.commands.replicate.ModelUtils.load_distributed', load_distributed_error)
    with pytest.raises(err.TrestleError):
        ReplicateCmd.replicate_object('catalog', args)

    monkeypatch.setattr(
        'trestle.core.commands.replicate.ModelUtils.load_distributed', lambda *_a, **_kw: (Catalog, 'catalog', None)
    )
    with pytest.raises(err.TrestleError, match='Failed to load top-level model'):
        ReplicateCmd.replicate_object('catalog', args)

    monkeypatch.setattr('trestle.core.commands.replicate.ModelUtils.load_distributed', load_distributed_return)
    monkeypatch.setattr('trestle.core.commands.replicate.Plan.rollback', mock_return)
    monkeypatch.setattr('trestle.core.commands.replicate.Plan.execute', execute_trestle_error)
    with pytest.raises(err.TrestleError):
        ReplicateCmd.replicate_object('catalog', args)

    # Force TrestleError in simulate:
    monkeypatch.setattr('trestle.core.commands.replicate.ModelUtils.load_distributed', load_distributed_return)
    monkeypatch.setattr('trestle.core.commands.replicate.Plan.execute', execute_trestle_error)
    with pytest.raises(err.TrestleError):
        ReplicateCmd.replicate_object('catalog', args)


def test_replicate_load_file_failure(tmp_trestle_dir: Path, monkeypatch: MonkeyPatch) -> None:
    """Test model load failures."""
    test_utils.ensure_trestle_config_dir(tmp_trestle_dir)

    # Create a file with bad json
    sample_data = '"star": {'
    source_dir = Path('catalogs/bad_catalog')
    source_dir.mkdir(exist_ok=True)
    bad_file_path = source_dir / 'catalog.json'
    bad_file = bad_file_path.open('w+', encoding=const.FILE_ENCODING)
    bad_file.write(sample_data)
    bad_file.close()

    args = ['trestle', 'replicate', 'catalog', '-n', 'bad_catalog', '-o', 'rep_bad_catalog']
    monkeypatch.setattr(sys, 'argv', args)
    rc = Trestle().run()
    assert rc == 1


@pytest.mark.parametrize(
    'output', ['../dist/catalogs/evil', '../.trestle/inject', '../profiles/existing', '../../evil']
)
def test_replicate_output_path_traversal(tmp_trestle_dir: Path, output: str) -> None:
    """Test that path traversal in the output argument is rejected and nothing is written."""
    create_args = argparse.Namespace(
        trestle_root=tmp_trestle_dir, extension='json', output='src', verbose=0, include_optional_fields=False
    )
    assert create.CreateCmd.create_object('catalog', Catalog, create_args) == 0
    expected_path = (tmp_trestle_dir / 'catalogs' / output / 'catalog.json').resolve()
    args = argparse.Namespace(trestle_root=tmp_trestle_dir, name='src', output=output, verbose=0, regenerate=False)
    with pytest.raises(err.TrestleError):
        ReplicateCmd.replicate_object('catalog', args)
    assert not expected_path.exists()


def test_replicate_file_system(tmp_trestle_dir: Path, monkeypatch: MonkeyPatch) -> None:
    """Test model load failures."""
    test_utils.ensure_trestle_config_dir(tmp_trestle_dir)

    args = argparse.Namespace(trestle_root=tmp_trestle_dir, name='foo', output='bar', verbose=0)
    monkeypatch.setattr('trestle.common.file_utils.extract_trestle_project_root', mock_return)
    with pytest.raises(err.TrestleError):
        ReplicateCmd.replicate_object('catalog', args)


@pytest.mark.parametrize('ext', ['yml', 'yaml'])
def test_replicate_preserves_yml_and_yaml_extension(tmp_trestle_dir: Path, monkeypatch: MonkeyPatch, ext: str) -> None:
    """Replicate preserves .yml and .yaml extensions and ModelUtils resolves them accurately."""
    from trestle.common.model_utils import ModelUtils

    src_name = f'src_{ext}'
    dst_name = f'dst_{ext}'
    monkeypatch.setattr(sys, 'argv', ['trestle', 'create', '-t', 'catalog', '-o', src_name, '-x', ext])
    assert Trestle().run() == 0

    monkeypatch.setattr(sys, 'argv', ['trestle', 'replicate', 'catalog', '-n', src_name, '-o', dst_name])
    assert Trestle().run() == 0

    expected_dst = tmp_trestle_dir / 'catalogs' / dst_name / f'catalog.{ext}'
    other_ext = 'yaml' if ext == 'yml' else 'yml'
    assert expected_dst.exists()
    assert not (tmp_trestle_dir / 'catalogs' / dst_name / f'catalog.{other_ext}').exists()

    resolved_path = ModelUtils.get_model_path_for_name_and_class(tmp_trestle_dir, dst_name, Catalog)
    assert resolved_path == expected_dst
    _, loaded_path = ModelUtils.load_model_for_class(tmp_trestle_dir, dst_name, Catalog)
    assert loaded_path == expected_dst
