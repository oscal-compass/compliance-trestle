# -*- mode:python; coding:utf-8 -*-
# Copyright (c) 2023 IBM Corp. All rights reserved.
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
"""csv-to-oscal-cd task tests."""

import configparser
import csv
import os
import pathlib
from typing import Dict, List
from unittest import mock

from _pytest.monkeypatch import MonkeyPatch

import pytest

from pydantic import AnyUrl

from tests import test_utils
from tests.test_utils import set_cwd_unsafe

import trestle.tasks.csv_to_oscal_cd as csv_to_oscal_cd
from trestle.oscal.component import ComponentDefinition
from trestle.tasks.base_task import TaskOutcome

root_dir = test_utils.TEST_DIR / '../'


def monkey_exception() -> None:
    """Monkey exception."""
    raise RuntimeError('foobar')


def _get_rows(file_: str) -> List[List[str]]:
    """Get rows from csv file."""
    rows = []
    csv_path = pathlib.Path(file_)
    with open(csv_path, 'r', newline='') as f:
        csv_reader = csv.reader(f, delimiter=',', quoting=csv.QUOTE_MINIMAL)
        for row in csv_reader:
            rows.append(row)
    return rows


def _validate_ocp(tmp_path: pathlib.Path) -> None:
    """Validate ocp."""
    # read component-definition
    fp = pathlib.Path(tmp_path) / 'component-definition.json'
    cd = ComponentDefinition.oscal_read(fp)
    # spot check
    assert cd.metadata.title == 'Component definition for CIS Red Hat OpenShift Container Platform 4 Benchmark profiles'
    assert cd.metadata.version == 'V1.1'
    assert len(cd.components) == 1
    component = cd.components[0]
    assert len(component.props) == 429
    # Pydantic v2: component.type is StringDatatype RootModel
    from trestle.oscal.common import StringDatatype

    assert isinstance(component.type, StringDatatype) and component.type.root == 'service'
    assert component.title == 'OSCO'
    assert component.props[0].name == 'Rule_Id'
    # Pydantic v2: Compare AnyUrl objects directly
    assert component.props[0].ns == AnyUrl('http://oscal-compass.github.io/compliance-trestle/schemas/oscal/cd')
    assert component.props[0].value == 'xccdf_org.ssgproject.content_rule_api_server_anonymous_auth'
    assert component.props[0].class_ == 'scc_class'
    assert component.props[0].remarks == 'rule_set_000'
    assert component.props[1].name == 'Rule_Description'
    assert component.props[1].value == 'Ensure that the --anonymous-auth argument is set to false'
    assert component.props[1].remarks == 'rule_set_000'
    assert component.props[2].name == 'Parameter_Id'
    assert component.props[2].value == 'scan_interval_max'
    assert component.props[3].name == 'Parameter_Description'
    assert component.props[3].value == 'Max Scan Interval Days'
    assert component.props[4].name == 'Parameter_Value_Alternatives'
    assert component.props[4].value == '10, 30'
    assert component.props[5].name == 'Private_Reference_Id'
    assert component.props[5].value == '300000100'
    assert component.props[6].name == 'Rule_Id'
    assert component.props[6].value == 'xccdf_org.ssgproject.content_rule_api_server_basic_auth'
    assert component.props[6].remarks == 'rule_set_001'
    assert component.props[428].name == 'Rule_Description'
    assert component.props[428].value == 'Ensure that the --protect-kernel-defaults argument is set to true'
    assert component.props[428].remarks == 'rule_set_200'
    assert component.props[0].name == 'Rule_Id'
    assert len(component.control_implementations) == 2
    assert component.control_implementations[0].description == 'ocp4'
    assert len(component.control_implementations[0].implemented_requirements) == 88
    assert component.control_implementations[0].implemented_requirements[0].control_id == 'CIS-1.2.1'
    assert component.control_implementations[0].implemented_requirements[0].props[0].name == 'Rule_Id'
    assert (
        component.control_implementations[0].implemented_requirements[0].props[0].value
        == 'xccdf_org.ssgproject.content_rule_api_server_anonymous_auth'
    )
    assert component.control_implementations[1].description == 'ocp4-node'
    assert len(component.control_implementations[1].implemented_requirements) == 31
    assert component.control_implementations[1].implemented_requirements[0].control_id == 'CIS-1.1.1'
    assert (
        component.control_implementations[1].implemented_requirements[30].props[0].value
        == 'xccdf_org.ssgproject.content_rule_kubelet_enable_protect_kernel_sysctl'
    )
    assert (
        component.control_implementations[1].implemented_requirements[30].props[1].value
        == 'xccdf_org.ssgproject.content_rule_kubelet_enable_protect_kernel_defaults'
    )


def _validate_bp(tmp_path: pathlib.Path) -> None:
    """Validate bp."""
    # read component-definition
    fp = pathlib.Path(tmp_path) / 'component-definition.json'
    cd = ComponentDefinition.oscal_read(fp)
    # spot check
    assert cd.metadata.title == 'Component definition for Best Practices'
    assert cd.metadata.version == 'V1.1'
    assert len(cd.components) == 1
    component = cd.components[0]
    assert len(component.props) == 62
    # Pydantic v2: component.type is StringDatatype RootModel
    from trestle.oscal.common import StringDatatype

    assert isinstance(component.type, StringDatatype) and component.type.root == 'service'
    assert component.title == 'IAM'
    assert len(component.control_implementations) == 1
    assert (
        component.control_implementations[0].description
        == 'NIST Special Publication 800-53 Revision 5 HIGH IMPACT BASELINE'
    )


def _test_init(tmp_path: pathlib.Path):
    """Test init."""
    test_utils.ensure_trestle_config_dir(tmp_path)


def _get_config_section(tmp_path: pathlib.Path, fname: str) -> tuple:
    """Get config section."""
    config = configparser.ConfigParser()
    config_path = pathlib.Path(f'tests/data/tasks/csv-to-oscal-cd/{fname}')
    config.read(config_path)
    section = config['task.csv-to-oscal-cd']
    section['output-dir'] = str(tmp_path)
    return (config, section)


def _get_config_section_init(tmp_path: pathlib.Path, fname: str) -> tuple:
    """Get config section."""
    _test_init(tmp_path)
    return _get_config_section(tmp_path, fname)


@set_cwd_unsafe(root_dir)
def test_print_info(tmp_path: pathlib.Path) -> None:
    """Test print_info."""
    _, section = _get_config_section_init(tmp_path, 'test-csv-to-oscal-cd.config')
    tgt = csv_to_oscal_cd.CsvToOscalComponentDefinition(section)
    retval = tgt.print_info()
    assert retval is None


@set_cwd_unsafe(root_dir)
def test_simulate(tmp_path: pathlib.Path) -> None:
    """Test simulate."""
    _, section = _get_config_section(tmp_path, 'test-csv-to-oscal-cd.config')
    tgt = csv_to_oscal_cd.CsvToOscalComponentDefinition(section)
    retval = tgt.simulate()
    assert retval == TaskOutcome.SIM_SUCCESS
    assert len(os.listdir(str(tmp_path))) == 0


@set_cwd_unsafe(root_dir)
def test_execute(tmp_path: pathlib.Path) -> None:
    """Test execute."""
    _, section = _get_config_section_init(tmp_path, 'test-csv-to-oscal-cd.config')
    tgt = csv_to_oscal_cd.CsvToOscalComponentDefinition(section)
    retval = tgt.execute()
    assert retval == TaskOutcome.SUCCESS
    _validate_ocp(tmp_path)


@set_cwd_unsafe(root_dir)
def test_config_missing(tmp_path: pathlib.Path, caplog: pytest.LogCaptureFixture) -> None:
    """Test config missing."""
    section = None
    tgt = csv_to_oscal_cd.CsvToOscalComponentDefinition(section)
    retval = tgt.execute()
    assert retval == TaskOutcome.FAILURE
    assert caplog.messages == ['config missing']


@set_cwd_unsafe(root_dir)
def test_config_missing_title(tmp_path: pathlib.Path) -> None:
    """Test config missing title."""
    _, section = _get_config_section_init(tmp_path, 'test-csv-to-oscal-cd.config')
    section.pop('title')
    tgt = csv_to_oscal_cd.CsvToOscalComponentDefinition(section)
    retval = tgt.execute()
    assert retval == TaskOutcome.FAILURE


@set_cwd_unsafe(root_dir)
def test_config_missing_version(tmp_path: pathlib.Path) -> None:
    """Test config missing version."""
    _, section = _get_config_section_init(tmp_path, 'test-csv-to-oscal-cd.config')
    section.pop('version')
    tgt = csv_to_oscal_cd.CsvToOscalComponentDefinition(section)
    retval = tgt.execute()
    assert retval == TaskOutcome.FAILURE


@set_cwd_unsafe(root_dir)
def test_config_missing_csv_file_spec(tmp_path: pathlib.Path) -> None:
    """Test config missing csv file spec."""
    _, section = _get_config_section_init(tmp_path, 'test-csv-to-oscal-cd.config')
    section['output-dir'] = str(tmp_path)
    section.pop('csv-file')
    tgt = csv_to_oscal_cd.CsvToOscalComponentDefinition(section)
    retval = tgt.execute()
    assert retval == TaskOutcome.FAILURE


@set_cwd_unsafe(root_dir)
def test_config_missing_csv_file(tmp_path: pathlib.Path) -> None:
    """Test config missing csv file."""
    _, section = _get_config_section_init(tmp_path, 'test-csv-to-oscal-cd.config')
    section['csv-file'] = 'foobar'
    tgt = csv_to_oscal_cd.CsvToOscalComponentDefinition(section)
    retval = tgt.execute()
    assert retval == TaskOutcome.FAILURE


@set_cwd_unsafe(root_dir)
def test_exception(tmp_path: pathlib.Path, monkeypatch: MonkeyPatch) -> None:
    """Test exception."""
    monkeypatch.setattr(csv_to_oscal_cd._RuleSetIdMgr, 'get_next_rule_set_id', monkey_exception)
    _, section = _get_config_section_init(tmp_path, 'test-csv-to-oscal-cd.config')
    tgt = csv_to_oscal_cd.CsvToOscalComponentDefinition(section)
    retval = tgt.execute()
    assert retval == TaskOutcome.FAILURE


@set_cwd_unsafe(root_dir)
def test_execute_mock(tmp_path: pathlib.Path) -> None:
    """Test execute mock."""
    _, section = _get_config_section_init(tmp_path, 'test-csv-to-oscal-cd.config')
    # get good data & test that mocking works
    rows = _get_rows('tests/data/csv/ocp4-user.v2.csv')
    with mock.patch('trestle.tasks.csv_to_oscal_cd.csv.reader') as mock_csv_reader:
        mock_csv_reader.return_value = rows
        tgt = csv_to_oscal_cd.CsvToOscalComponentDefinition(section)
        retval = tgt.execute()
        assert retval == TaskOutcome.SUCCESS
        _validate_ocp(tmp_path)


def _setup_workspace(workspace: pathlib.Path, monkeypatch: MonkeyPatch) -> None:
    """Test workspace setup."""
    src = 'tests/data/tasks/csv-to-oscal-cd'
    tgt = workspace / src
    test_utils.copy_tree_with_hidden(src, tgt)
    src = 'tests/data/csv'
    tgt = workspace / src
    test_utils.copy_tree_with_hidden(src, tgt)
    src = 'tests/data/ocp4-cis'
    tgt = workspace / src
    test_utils.copy_tree_with_hidden(src, tgt)
    src = 'nist-content/nist.gov/SP800-53/rev5/json'
    tgt = workspace / src
    test_utils.copy_tree_with_hidden(src, tgt)
    cwd = os.getcwd()
    try:
        os.chdir(workspace)
        command = 'trestle init -v'
        test_utils.execute_command_and_assert(command, 0, monkeypatch)
    finally:
        os.chdir(cwd)


@set_cwd_unsafe(root_dir)
def test_execute_validate_controls(tmp_path: pathlib.Path, monkeypatch: MonkeyPatch) -> None:
    """Test execute validate_controls."""
    workspace = tmp_path / 'trestle.workspace'
    _setup_workspace(workspace, monkeypatch)
    cwd = os.getcwd()
    try:
        os.chdir(workspace)
        _, section = _get_config_section_init(tmp_path, 'test-csv-to-oscal-cd.config')
        tgt = csv_to_oscal_cd.CsvToOscalComponentDefinition(section)
        section['validate-controls'] = 'warn'
        retval = tgt.execute()
    finally:
        os.chdir(cwd)
    assert retval == TaskOutcome.SUCCESS


@set_cwd_unsafe(root_dir)
def test_execute_validate_controls_nist(tmp_path: pathlib.Path, monkeypatch: MonkeyPatch) -> None:
    """Test execute validate_controls nist."""
    workspace = tmp_path / 'trestle.workspace'
    _setup_workspace(workspace, monkeypatch)
    cwd = os.getcwd()
    try:
        os.chdir(workspace)
        _, section = _get_config_section_init(tmp_path, 'test-csv-to-oscal-cd.config')
        # replace resolved profile (catalog)
        rows = _get_rows('tests/data/csv/ocp4-user.v2.csv')
        for i, row in enumerate(rows):
            if i == 0:
                assert row[3] == 'Profile_Source'
                continue
            elif i == 1:
                continue
            assert row[3] == 'tests/data/ocp4-cis/catalog.json'
            row[3] = 'nist-content/nist.gov/SP800-53/rev5/json/NIST_SP-800-53_rev5_catalog.json'
        # test
        with mock.patch('trestle.tasks.csv_to_oscal_cd.csv.reader') as mock_csv_reader:
            mock_csv_reader.return_value = rows
            section['validate-controls'] = 'warn'
            tgt = csv_to_oscal_cd.CsvToOscalComponentDefinition(section)
            retval = tgt.execute()
    finally:
        os.chdir(cwd)
    assert retval == TaskOutcome.SUCCESS


@set_cwd_unsafe(root_dir)
def test_execute_control_invalid(tmp_path: pathlib.Path, monkeypatch: MonkeyPatch) -> None:
    """Test execute control invalid (not in catalog)."""
    workspace = tmp_path / 'trestle.workspace'
    _setup_workspace(workspace, monkeypatch)
    cwd = os.getcwd()
    try:
        os.chdir(workspace)
        _, section = _get_config_section_init(tmp_path, 'test-csv-to-oscal-cd.config')
        # inject error
        rows = _get_rows('tests/data/csv/ocp4-user.v2.csv')
        row = rows[2]
        assert row[6] == 'CIS-1.2.1'
        row[6] = 'CIS-9.9.9'
        # test
        with mock.patch('trestle.tasks.csv_to_oscal_cd.csv.reader') as mock_csv_reader:
            mock_csv_reader.return_value = rows
            section['validate-controls'] = 'warn'
            tgt = csv_to_oscal_cd.CsvToOscalComponentDefinition(section)
            retval = tgt.execute()
    finally:
        os.chdir(cwd)
    assert retval == TaskOutcome.SUCCESS


@set_cwd_unsafe(root_dir)
def test_execute_control_invalid_fail(tmp_path: pathlib.Path, monkeypatch: MonkeyPatch) -> None:
    """Test execute control invalid (not in catalog)."""
    workspace = tmp_path / 'trestle.workspace'
    _setup_workspace(workspace, monkeypatch)
    cwd = os.getcwd()
    try:
        os.chdir(workspace)
        _, section = _get_config_section_init(tmp_path, 'test-csv-to-oscal-cd.config')
        # inject error
        rows = _get_rows('tests/data/csv/ocp4-user.v2.csv')
        row = rows[2]
        assert row[6] == 'CIS-1.2.1'
        row[6] = 'CIS-9.9.9'
        # test
        with mock.patch('trestle.tasks.csv_to_oscal_cd.csv.reader') as mock_csv_reader:
            mock_csv_reader.return_value = rows
            section['validate-controls'] = 'on'
            tgt = csv_to_oscal_cd.CsvToOscalComponentDefinition(section)
            retval = tgt.execute()
    finally:
        os.chdir(cwd)
    assert retval == TaskOutcome.FAILURE


@set_cwd_unsafe(root_dir)
def test_execute_no_overwrite(tmp_path: pathlib.Path) -> None:
    """Test execute no overwrite."""
    _, section = _get_config_section_init(tmp_path, 'test-csv-to-oscal-cd.config')
    tgt = csv_to_oscal_cd.CsvToOscalComponentDefinition(section)
    retval = tgt.execute()
    assert retval == TaskOutcome.SUCCESS
    section['output-overwrite'] = 'false'
    retval = tgt.execute()
    assert retval == TaskOutcome.FAILURE


@set_cwd_unsafe(root_dir)
def test_execute_verbose(tmp_path: pathlib.Path) -> None:
    """Test execute verbose."""
    _, section = _get_config_section_init(tmp_path, 'test-csv-to-oscal-cd.config')
    section['quiet'] = 'False'
    tgt = csv_to_oscal_cd.CsvToOscalComponentDefinition(section)
    retval = tgt.execute()
    assert retval == TaskOutcome.SUCCESS
    assert tgt._verbose is True
    _validate_ocp(tmp_path)


@set_cwd_unsafe(root_dir)
def test_execute_quiet(tmp_path: pathlib.Path) -> None:
    """Test execute quiet."""
    _, section = _get_config_section_init(tmp_path, 'test-csv-to-oscal-cd.config')
    section['quiet'] = 'True'
    tgt = csv_to_oscal_cd.CsvToOscalComponentDefinition(section)
    retval = tgt.execute()
    assert retval == TaskOutcome.SUCCESS
    assert tgt._verbose is False
    _validate_ocp(tmp_path)


@set_cwd_unsafe(root_dir)
def test_execute_missing_heading(tmp_path: pathlib.Path) -> None:
    """Test execute missing heading."""
    _, section = _get_config_section_init(tmp_path, 'test-csv-to-oscal-cd.config')
    # inject error
    rows = _get_rows('tests/data/csv/ocp4-user.v2.csv')
    row = rows[0]
    assert row[2] == 'Rule_Description'
    row[2] = 'foobar'
    with mock.patch('trestle.tasks.csv_to_oscal_cd.csv.reader') as mock_csv_reader:
        mock_csv_reader.return_value = rows
        tgt = csv_to_oscal_cd.CsvToOscalComponentDefinition(section)
        retval = tgt.execute()
        assert retval == TaskOutcome.FAILURE


@set_cwd_unsafe(root_dir)
def test_execute_case_insensitive_heading(tmp_path: pathlib.Path) -> None:
    """Test execute case insensitive heading."""
    _, section = _get_config_section_init(tmp_path, 'test-csv-to-oscal-cd.config')
    # inject headings with different case
    rows = _get_rows('tests/data/csv/ocp4-user.v2.csv')
    row = rows[0]
    assert row[2] == 'Rule_Description'
    assert row[9] == 'Parameter_Id'
    row[2] = 'rUlE_dEsCrIpTiOn'
    row[9] = 'pArAmEtEr_Id'
    with mock.patch('trestle.tasks.csv_to_oscal_cd.csv.reader') as mock_csv_reader:
        mock_csv_reader.return_value = rows
        tgt = csv_to_oscal_cd.CsvToOscalComponentDefinition(section)
        retval = tgt.execute()
        assert retval == TaskOutcome.SUCCESS
        _validate_ocp(tmp_path)


@set_cwd_unsafe(root_dir)
def test_execute_missing_value(tmp_path: pathlib.Path) -> None:
    """Test execute missing value."""
    _, section = _get_config_section_init(tmp_path, 'test-csv-to-oscal-cd.config')
    # inject error
    rows = _get_rows('tests/data/csv/ocp4-user.v2.csv')
    row = rows[2]
    assert row[2] == 'Ensure that the --anonymous-auth argument is set to false'
    row[2] = ''
    with mock.patch('trestle.tasks.csv_to_oscal_cd.csv.reader') as mock_csv_reader:
        mock_csv_reader.return_value = rows
        tgt = csv_to_oscal_cd.CsvToOscalComponentDefinition(section)
        retval = tgt.execute()
        assert retval == TaskOutcome.FAILURE


@set_cwd_unsafe(root_dir)
def test_execute_missing_rule_id(tmp_path: pathlib.Path) -> None:
    """Test execute missing rule id."""
    _, section = _get_config_section_init(tmp_path, 'test-csv-to-oscal-cd.config')
    # inject error
    rows = _get_rows('tests/data/csv/ocp4-user.v2.csv')
    row = rows[2]
    assert row[1] == 'xccdf_org.ssgproject.content_rule_api_server_anonymous_auth'
    row[1] = ''
    with mock.patch('trestle.tasks.csv_to_oscal_cd.csv.reader') as mock_csv_reader:
        mock_csv_reader.return_value = rows
        tgt = csv_to_oscal_cd.CsvToOscalComponentDefinition(section)
        retval = tgt.execute()
        assert retval == TaskOutcome.FAILURE


@set_cwd_unsafe(root_dir)
def test_execute_missing_control_id_list(tmp_path: pathlib.Path) -> None:
    """Test execute missing control id list."""
    _, section = _get_config_section_init(tmp_path, 'test-csv-to-oscal-cd.config')
    # inject error
    rows = _get_rows('tests/data/csv/ocp4-user.v2.csv')
    row = rows[2]
    assert row[6] == 'CIS-1.2.1'
    row[6] = ''
    with mock.patch('trestle.tasks.csv_to_oscal_cd.csv.reader') as mock_csv_reader:
        mock_csv_reader.return_value = rows
        tgt = csv_to_oscal_cd.CsvToOscalComponentDefinition(section)
        retval = tgt.execute()
        assert retval == TaskOutcome.SUCCESS
    # read component-definition
    fp = pathlib.Path(tmp_path) / 'component-definition.json'
    cd = ComponentDefinition.oscal_read(fp)
    # spot check
    component = cd.components[0]
    assert len(component.props) == 423


@set_cwd_unsafe(root_dir)
def test_execute_bp_sample(tmp_path: pathlib.Path) -> None:
    """Test execute bp sample."""
    _, section = _get_config_section_init(tmp_path, 'test-csv-to-oscal-cd-bp.config')
    tgt = csv_to_oscal_cd.CsvToOscalComponentDefinition(section)
    retval = tgt.execute()
    assert retval == TaskOutcome.SUCCESS
    _validate_bp(tmp_path)


@set_cwd_unsafe(root_dir)
def test_execute_bp3_sample(tmp_path: pathlib.Path) -> None:
    """Test execute bp3 sample."""
    _, section = _get_config_section_init(tmp_path, 'test-csv-to-oscal-cd-bp.config')
    section['csv-file'] = 'tests/data/csv/bp.sample.v3.csv'
    tgt = csv_to_oscal_cd.CsvToOscalComponentDefinition(section)
    retval = tgt.execute()
    assert retval == TaskOutcome.SUCCESS
    # read component-definition
    fp = pathlib.Path(tmp_path) / 'component-definition.json'
    cd = ComponentDefinition.oscal_read(fp)
    # spot check
    component = cd.components[0]
    assert len(component.props) == 59
    assert len(component.control_implementations) == 1
    ci = component.control_implementations[0]
    assert len(ci.set_parameters) == 4
    assert len(ci.set_parameters[0].values) == 1
    assert len(ci.set_parameters[1].values) == 3
    assert ci.set_parameters[1].values[0] == 'x'
    assert ci.set_parameters[1].values[1] == 'y'
    assert ci.set_parameters[1].values[2] == 'z'
    assert len(ci.set_parameters[2].values) == 3
    assert len(ci.set_parameters[3].values) == 3
    assert ci.set_parameters[3].values[0] == '3'
    assert ci.set_parameters[3].values[1] == '4'
    assert ci.set_parameters[3].values[2] == '5'


@set_cwd_unsafe(root_dir)
def test_execute_bp4_sample(tmp_path: pathlib.Path) -> None:
    """Test execute bp4 sample."""
    _, section = _get_config_section_init(tmp_path, 'test-csv-to-oscal-cd-bp.config')
    section['csv-file'] = 'tests/data/csv/bp.sample.v4.csv'
    # perform transformation from csv to OSCAL json
    tgt = csv_to_oscal_cd.CsvToOscalComponentDefinition(section)
    retval = tgt.execute()
    assert retval == TaskOutcome.SUCCESS
    # read component-definition
    fp = pathlib.Path(tmp_path) / 'component-definition.json'
    cd = ComponentDefinition.oscal_read(fp)
    # spot check
    component = cd.components[0]
    assert len(component.props) == 68
    assert len(component.control_implementations) == 1
    # props
    index = 0
    assert component.props[index].name == 'Rule_Id'
    assert component.props[index].value == 'account_owner_authorized_ip_range_configured'
    assert component.props[index].remarks == 'rule_set_00'
    index = 7
    assert component.props[index].name == 'Parameter_Id'
    assert component.props[index].value == 'allowed_admins_per_account'
    assert component.props[index].remarks == 'rule_set_01'
    index = 8
    assert component.props[index].name == 'Parameter_Description'
    assert component.props[index].value == 'Maximum allowed administrators per'
    assert component.props[index].remarks == 'rule_set_01'
    index = 9
    assert component.props[index].name == 'Parameter_Value_Alternatives'
    assert component.props[index].value == '10'
    assert component.props[index].remarks == 'rule_set_01'
    index = 10
    assert component.props[index].name == 'Parameter_Id2'
    assert component.props[index].value == 'allowed_admins_per_account2'
    assert component.props[index].remarks == 'rule_set_01'
    index = 11
    assert component.props[index].name == 'Parameter_Description2'
    assert component.props[index].value == 'Maximum allowed administrators per2'
    assert component.props[index].remarks == 'rule_set_01'
    index = 12
    assert component.props[index].name == 'Parameter_Value_Alternatives2'
    assert component.props[index].value == '20'
    assert component.props[index].remarks == 'rule_set_01'
    index = 13
    assert component.props[index].name == 'Check_Id'
    assert component.props[index].value == 'iam_admin_role_users_per_account_maxcount'
    assert component.props[index].remarks == 'rule_set_01'
    # control implementations
    ci = component.control_implementations[0]
    assert len(ci.set_parameters) == 8
    index = 0
    assert ci.set_parameters[index].param_id == 'allowed_admins_per_account'
    assert len(ci.set_parameters[index].values) == 1
    assert ci.set_parameters[index].values[0] == '10'
    index = 1
    assert ci.set_parameters[index].param_id == 'allowed_admins_per_account2'
    assert len(ci.set_parameters[index].values) == 1
    assert ci.set_parameters[index].values[0] == '20'
    index = 2
    assert ci.set_parameters[index].param_id == 'api_keys_rotated_days'
    assert len(ci.set_parameters[index].values) == 3
    assert ci.set_parameters[index].values[0] == 'x'
    assert ci.set_parameters[index].values[1] == 'y'
    assert ci.set_parameters[index].values[2] == 'z'
    index = 3
    assert ci.set_parameters[index].param_id == 'api_keys_rotated_days2'
    assert len(ci.set_parameters[index].values) == 3
    assert ci.set_parameters[index].values[0] == 'r'
    assert ci.set_parameters[index].values[1] == 's'
    assert ci.set_parameters[index].values[2] == 't'


@set_cwd_unsafe(root_dir)
def test_execute_bp4_modify_additional_param_set(tmp_path: pathlib.Path) -> None:
    """Test execute bp4 modify additional param set."""
    _, section = _get_config_section_init(tmp_path, 'test-csv-to-oscal-cd-bp.config')
    section['csv-file'] = 'tests/data/csv/bp.sample.v4.csv'
    # modify additional param set
    rows = _get_rows('tests/data/csv/bp.sample.v4.csv')
    row = rows[3]
    assert row[17] == 'allowed_admins_per_account2'
    assert row[19] == '20'
    assert row[20] == '20'
    row[19] = '50'
    row[20] = '45 50 55'
    # perform transformation from csv to OSCAL json
    with mock.patch('trestle.tasks.csv_to_oscal_cd.csv.reader') as mock_csv_reader:
        mock_csv_reader.return_value = rows
        tgt = csv_to_oscal_cd.CsvToOscalComponentDefinition(section)
        retval = tgt.execute()
        assert retval == TaskOutcome.SUCCESS
    # read component-definition
    fp = pathlib.Path(tmp_path) / 'component-definition.json'
    cd = ComponentDefinition.oscal_read(fp)
    # spot check
    component = cd.components[0]
    assert len(component.props) == 68
    assert len(component.control_implementations) == 1
    # props
    index = 0
    assert component.props[index].name == 'Rule_Id'
    assert component.props[index].value == 'account_owner_authorized_ip_range_configured'
    assert component.props[index].remarks == 'rule_set_00'
    index = 12
    assert component.props[index].name == 'Parameter_Value_Alternatives2'
    assert component.props[index].value == '45 50 55'
    assert component.props[index].remarks == 'rule_set_01'
    # control implementations
    ci = component.control_implementations[0]
    assert len(ci.set_parameters) == 8
    index = 0
    assert ci.set_parameters[index].param_id == 'allowed_admins_per_account'
    assert len(ci.set_parameters[index].values) == 1
    assert ci.set_parameters[index].values[0] == '10'
    index = 1
    assert ci.set_parameters[index].param_id == 'allowed_admins_per_account2'
    assert len(ci.set_parameters[index].values) == 1
    assert ci.set_parameters[index].values[0] == '50'


@set_cwd_unsafe(root_dir)
def test_execute_bp4_delete_additional_param_set(tmp_path: pathlib.Path) -> None:
    """Test execute bp4 delete additional param set."""
    _, section = _get_config_section_init(tmp_path, 'test-csv-to-oscal-cd-bp.config')
    section['csv-file'] = 'tests/data/csv/bp.sample.v4.csv'
    # delete additional param set
    rows = _get_rows('tests/data/csv/bp.sample.v4.csv')
    row = rows[3]
    assert row[17] == 'allowed_admins_per_account2'
    assert row[19] == '20'
    assert row[20] == '20'
    row[17] = ''
    row[18] = ''
    row[19] = ''
    row[20] = ''
    # perform transformation from csv to OSCAL json
    with mock.patch('trestle.tasks.csv_to_oscal_cd.csv.reader') as mock_csv_reader:
        mock_csv_reader.return_value = rows
        tgt = csv_to_oscal_cd.CsvToOscalComponentDefinition(section)
        retval = tgt.execute()
        assert retval == TaskOutcome.SUCCESS
    # read component-definition
    fp = pathlib.Path(tmp_path) / 'component-definition.json'
    cd = ComponentDefinition.oscal_read(fp)
    # spot check
    component = cd.components[0]
    assert len(component.props) == 65
    assert len(component.control_implementations) == 1
    # control implementations
    ci = component.control_implementations[0]
    assert len(ci.set_parameters) == 7


@set_cwd_unsafe(root_dir)
def test_execute_bp_cd(tmp_path: pathlib.Path) -> None:
    """Test execute bp cd."""
    _, section = _get_config_section_init(tmp_path, 'test-csv-to-oscal-cd-bp.config')
    section['component-definition'] = 'tests/data/csv/component-definitions/bp/component-definition.json'
    tgt = csv_to_oscal_cd.CsvToOscalComponentDefinition(section)
    retval = tgt.execute()
    assert retval == TaskOutcome.SUCCESS
    _validate_bp(tmp_path)


@set_cwd_unsafe(root_dir)
def test_execute_bp_cd_missing(tmp_path: pathlib.Path) -> None:
    """Test execute bp cd missing."""
    _, section = _get_config_section_init(tmp_path, 'test-csv-to-oscal-cd-bp.config')
    section['component-definition'] = 'tests/data/csv/component-definitions/foobar/component-definition.json'
    tgt = csv_to_oscal_cd.CsvToOscalComponentDefinition(section)
    retval = tgt.execute()
    assert retval == TaskOutcome.FAILURE


@set_cwd_unsafe(root_dir)
def test_execute_duplicate_rule(tmp_path: pathlib.Path) -> None:
    """Test execute duplicate rule."""
    _, section = _get_config_section_init(tmp_path, 'test-csv-to-oscal-cd-bp.config')
    section['component-definition'] = 'tests/data/csv/component-definitions/bp/component-definition.json'
    # duplicate rule
    rows = _get_rows('tests/data/csv/bp.sample.v2.csv')
    rows.append(rows[2])
    with mock.patch('trestle.tasks.csv_to_oscal_cd.csv.reader') as mock_csv_reader:
        mock_csv_reader.return_value = rows
        tgt = csv_to_oscal_cd.CsvToOscalComponentDefinition(section)
        retval = tgt.execute()
        assert retval == TaskOutcome.FAILURE


@set_cwd_unsafe(root_dir)
def test_execute_delete_rule(tmp_path: pathlib.Path) -> None:
    """Test execute delete rule."""
    _, section = _get_config_section_init(tmp_path, 'test-csv-to-oscal-cd-bp.config')
    section['component-definition'] = 'tests/data/csv/component-definitions/bp/component-definition.json'
    # delete rule
    rows = _get_rows('tests/data/csv/bp.sample.v2.csv')
    rows.pop(1)
    with mock.patch('trestle.tasks.csv_to_oscal_cd.csv.reader') as mock_csv_reader:
        mock_csv_reader.return_value = rows
        tgt = csv_to_oscal_cd.CsvToOscalComponentDefinition(section)
        retval = tgt.execute()
        assert retval == TaskOutcome.SUCCESS
    # read component-definition
    fp = pathlib.Path(tmp_path) / 'component-definition.json'
    cd = ComponentDefinition.oscal_read(fp)
    # spot check
    component = cd.components[0]
    assert len(component.props) == 57
    assert component.props[0].name == 'Rule_Id'
    # Pydantic v2: Compare AnyUrl objects directly
    assert component.props[0].ns == AnyUrl('http://abc.github.io/compliance-trestle/schemas/oscal/cd')
    assert component.props[0].value == 'iam_admin_role_users_per_account_maxcount'
    assert component.props[0].class_ == 'scc_class'
    assert component.props[0].remarks == 'rule_set_01'


@set_cwd_unsafe(root_dir)
def test_execute_delete_all_rules_with_params(tmp_path: pathlib.Path) -> None:
    """Test execute delete all rules with params."""
    _, section = _get_config_section_init(tmp_path, 'test-csv-to-oscal-cd-bp.config')
    section['component-definition'] = 'tests/data/csv/component-definitions/bp/component-definition.json'
    # delete all rules with params
    rows = _get_rows('tests/data/csv/bp.sample.v2.csv')
    rows.pop(11)
    rows.pop(8)
    rows.pop(6)
    rows.pop(3)
    with mock.patch('trestle.tasks.csv_to_oscal_cd.csv.reader') as mock_csv_reader:
        mock_csv_reader.return_value = rows
        tgt = csv_to_oscal_cd.CsvToOscalComponentDefinition(section)
        retval = tgt.execute()
        assert retval == TaskOutcome.SUCCESS
    # read component-definition
    fp = pathlib.Path(tmp_path) / 'component-definition.json'
    cd = ComponentDefinition.oscal_read(fp)
    # spot check
    component = cd.components[0]
    assert len(component.props) == 30
    for prop in component.props:
        if prop.name == 'Parameter_Id':
            assert prop.value != 'allowed_admins_per_account'


@set_cwd_unsafe(root_dir)
def test_execute_delete_rule_with_params(tmp_path: pathlib.Path) -> None:
    """Test execute delete rule with params."""
    _, section = _get_config_section_init(tmp_path, 'test-csv-to-oscal-cd-bp.config')
    section['component-definition'] = 'tests/data/csv/component-definitions/bp/component-definition.json'
    # delete rule with params
    rows = _get_rows('tests/data/csv/bp.sample.v2.csv')
    rows.pop(3)
    with mock.patch('trestle.tasks.csv_to_oscal_cd.csv.reader') as mock_csv_reader:
        mock_csv_reader.return_value = rows
        tgt = csv_to_oscal_cd.CsvToOscalComponentDefinition(section)
        retval = tgt.execute()
        assert retval == TaskOutcome.SUCCESS
    # read component-definition
    fp = pathlib.Path(tmp_path) / 'component-definition.json'
    cd = ComponentDefinition.oscal_read(fp)
    # spot check
    component = cd.components[0]
    assert len(component.props) == 54
    for prop in component.props:
        if prop.name == 'Parameter_Id':
            assert prop.value != 'allowed_admins_per_account'


@set_cwd_unsafe(root_dir)
def test_execute_column_bad_data(tmp_path: pathlib.Path) -> None:
    """Test execute column bad data."""
    _, section = _get_config_section_init(tmp_path, 'test-csv-to-oscal-cd-bp.config')
    section['component-definition'] = 'tests/data/csv/component-definitions/bp/component-definition.json'
    # add rule
    rows = _get_rows('tests/data/csv/soc2.sample.v1.csv')
    rows[3][2] = '```'
    with mock.patch('trestle.tasks.csv_to_oscal_cd.csv.reader') as mock_csv_reader:
        mock_csv_reader.return_value = rows
        tgt = csv_to_oscal_cd.CsvToOscalComponentDefinition(section)
        retval = tgt.execute()
        assert retval == TaskOutcome.FAILURE


@set_cwd_unsafe(root_dir)
def test_execute_column_ignore(tmp_path: pathlib.Path) -> None:
    """Test execute column ignore."""
    _, section = _get_config_section_init(tmp_path, 'test-csv-to-oscal-cd-bp.config')
    section['component-definition'] = 'tests/data/csv/component-definitions/bp/component-definition.json'
    # add rule
    rows = _get_rows('tests/data/csv/soc2.sample.v2.csv')
    rows[3][2] = '```'
    with mock.patch('trestle.tasks.csv_to_oscal_cd.csv.reader') as mock_csv_reader:
        mock_csv_reader.return_value = rows
        tgt = csv_to_oscal_cd.CsvToOscalComponentDefinition(section)
        retval = tgt.execute()
        assert retval == TaskOutcome.SUCCESS


@set_cwd_unsafe(root_dir)
def test_execute_add_rule(tmp_path: pathlib.Path) -> None:
    """Test execute add rule."""
    _, section = _get_config_section_init(tmp_path, 'test-csv-to-oscal-cd-bp.config')
    section['component-definition'] = 'tests/data/csv/component-definitions/bp/component-definition.json'
    # add rule
    rows = _get_rows('tests/data/csv/bp.sample.v2.csv')
    row = [
        'add-reference-id',
        'add-rule-id',
        'add-rule-description',
        'add-check-id',
        'add-check-description',
        'add-fetcher',
        'add-fetcher-description',
        'https://abc.com/add-profile-reference-url',
        'add-profile-description',
        'service',
        'add-control-id-list',
        'IAM',
        'IAM',
        'add-parameter-id',
        'add-parameter-description',
        'add-parameter-value-default',
        'add-parameter-value-alternatives',
        'https://abc.com/add-namespace',
    ]
    rows.append(row)
    with mock.patch('trestle.tasks.csv_to_oscal_cd.csv.reader') as mock_csv_reader:
        mock_csv_reader.return_value = rows
        tgt = csv_to_oscal_cd.CsvToOscalComponentDefinition(section)
        retval = tgt.execute()
        assert retval == TaskOutcome.SUCCESS
    # read component-definition
    fp = pathlib.Path(tmp_path) / 'component-definition.json'
    cd = ComponentDefinition.oscal_read(fp)
    # spot check
    component = cd.components[0]
    pc = 72
    assert len(component.props) == 72
    assert component.props[pc - 1].name == 'Fetcher_Description'
    assert component.props[pc - 1].ns == AnyUrl('https://abc.com/add-namespace')
    assert component.props[pc - 1].value == 'add-fetcher-description'
    assert component.props[pc - 1].remarks == 'rule_set_10'
    assert component.props[pc - 2].name == 'Fetcher'
    assert component.props[pc - 2].ns == AnyUrl('https://abc.com/add-namespace')
    assert component.props[pc - 2].value == 'add-fetcher'
    assert component.props[pc - 2].remarks == 'rule_set_10'
    assert component.props[pc - 3].name == 'Reference_Id'
    assert component.props[pc - 3].ns == AnyUrl('https://abc.com/add-namespace')
    assert component.props[pc - 3].value == 'add-reference-id'
    assert component.props[pc - 3].remarks == 'rule_set_10'
    assert component.props[pc - 4].name == 'Check_Description'
    assert component.props[pc - 4].ns == AnyUrl('https://abc.com/add-namespace')
    assert component.props[pc - 4].value == 'add-check-description'
    assert component.props[pc - 4].remarks == 'rule_set_10'
    assert component.props[pc - 5].name == 'Check_Id'
    assert component.props[pc - 5].ns == AnyUrl('https://abc.com/add-namespace')
    assert component.props[pc - 5].value == 'add-check-id'
    assert component.props[pc - 5].remarks == 'rule_set_10'
    assert component.props[pc - 6].name == 'Parameter_Value_Alternatives'
    assert component.props[pc - 6].ns == AnyUrl('https://abc.com/add-namespace')
    assert component.props[pc - 6].value == 'add-parameter-value-alternatives'
    assert component.props[pc - 6].remarks == 'rule_set_10'
    assert component.props[pc - 7].name == 'Parameter_Description'
    assert component.props[pc - 7].ns == AnyUrl('https://abc.com/add-namespace')
    assert component.props[pc - 7].value == 'add-parameter-description'
    assert component.props[pc - 7].remarks == 'rule_set_10'
    assert component.props[pc - 8].name == 'Parameter_Id'
    assert component.props[pc - 8].ns == AnyUrl('https://abc.com/add-namespace')
    assert component.props[pc - 8].value == 'add-parameter-id'
    assert component.props[pc - 8].remarks == 'rule_set_10'
    assert component.props[pc - 9].name == 'Rule_Description'
    assert component.props[pc - 9].ns == AnyUrl('https://abc.com/add-namespace')
    assert component.props[pc - 9].value == 'add-rule-description'
    assert component.props[pc - 9].remarks == 'rule_set_10'
    assert component.props[pc - 10].name == 'Rule_Id'
    assert component.props[pc - 10].ns == AnyUrl('https://abc.com/add-namespace')
    assert component.props[pc - 10].value == 'add-rule-id'
    assert component.props[pc - 10].remarks == 'rule_set_10'
    assert len(component.control_implementations) == 2
    assert len(component.control_implementations[0].set_parameters) == 4
    assert len(component.control_implementations[1].set_parameters) == 1


@set_cwd_unsafe(root_dir)
def test_execute_param_duplicate_value(tmp_path: pathlib.Path) -> None:
    """Test execute param duplicate default value."""
    _, section = _get_config_section_init(tmp_path, 'test-csv-to-oscal-cd-bp.config')
    # duplicate default param default value
    rows = _get_rows('tests/data/csv/bp.sample.v2.csv')
    row = rows[3]
    assert row[13] == 'allowed_admins_per_account'
    assert row[15] == '10'
    row = rows[2]
    row[13] = 'allowed_admins_per_account'
    row[15] = '10'
    rows[2] = row
    with mock.patch('trestle.tasks.csv_to_oscal_cd.csv.reader') as mock_csv_reader:
        mock_csv_reader.return_value = rows
        tgt = csv_to_oscal_cd.CsvToOscalComponentDefinition(section)
        retval = tgt.execute()
        assert retval == TaskOutcome.SUCCESS
    row[15] = '11'
    rows[2] = row
    with mock.patch('trestle.tasks.csv_to_oscal_cd.csv.reader') as mock_csv_reader:
        mock_csv_reader.return_value = rows
        tgt = csv_to_oscal_cd.CsvToOscalComponentDefinition(section)
        retval = tgt.execute()
        assert retval == TaskOutcome.FAILURE


@set_cwd_unsafe(root_dir)
def test_execute_correct_rule_key(tmp_path: pathlib.Path) -> None:
    """Test execute missing value."""
    _, section = _get_config_section_init(tmp_path, 'test-csv-to-oscal-cd.config')
    rows = _get_rows('tests/data/csv/ocp4-user.v2.csv')
    row = rows[2]
    # ensure component_title and component_description are different
    assert row[7] == 'OSCO'
    assert row[8] == 'OSCO'
    row[8] = 'IAM'
    assert row[8] == 'IAM'
    component_title = row[7]
    component_description = row[8]
    component_type = row[5]
    rule_id = row[1]
    with mock.patch('trestle.tasks.csv_to_oscal_cd.csv.reader') as mock_csv_reader:
        mock_csv_reader.return_value = rows
        # perform transformation
        tgt = csv_to_oscal_cd.CsvToOscalComponentDefinition(section)
        retval = tgt.execute()
        assert retval == TaskOutcome.SUCCESS
        # insure expected key exists
        expected_key = (component_title, component_type, rule_id, None, None)
        assert expected_key in tgt._csv_mgr.get_rule_keys()
        # insure unexpected key does not exist
        unexpected_key = (component_description, component_type, rule_id, None, None)
        assert unexpected_key not in tgt._csv_mgr.get_rule_keys()


@set_cwd_unsafe(root_dir)
def test_execute_missing_param_default_value(tmp_path: pathlib.Path) -> None:
    """Test execute missing param default_value."""
    _, section = _get_config_section_init(tmp_path, 'test-csv-to-oscal-cd-bp.config')
    # delete default param default value
    rows = _get_rows('tests/data/csv/bp.sample.v2.csv')
    row = rows[3]
    assert row[13] == 'allowed_admins_per_account'
    assert row[15] == '10'
    row[15] = ''
    with mock.patch('trestle.tasks.csv_to_oscal_cd.csv.reader') as mock_csv_reader:
        mock_csv_reader.return_value = rows
        tgt = csv_to_oscal_cd.CsvToOscalComponentDefinition(section)
        retval = tgt.execute()
        assert retval == TaskOutcome.SUCCESS


@set_cwd_unsafe(root_dir)
def test_execute_change_param_default_value(tmp_path: pathlib.Path) -> None:
    """Test execute change param default_value."""
    _, section = _get_config_section_init(tmp_path, 'test-csv-to-oscal-cd-bp.config')
    section['component-definition'] = 'tests/data/csv/component-definitions/bp/component-definition.json'
    # change default param default value
    rows = _get_rows('tests/data/csv/bp.sample.v2.csv')
    row = rows[3]
    assert row[13] == 'allowed_admins_per_account'
    assert row[15] == '10'
    assert row[16] == '10'
    row[15] = '20'
    row[16] = '10 20'
    with mock.patch('trestle.tasks.csv_to_oscal_cd.csv.reader') as mock_csv_reader:
        mock_csv_reader.return_value = rows
        tgt = csv_to_oscal_cd.CsvToOscalComponentDefinition(section)
        retval = tgt.execute()
        assert retval == TaskOutcome.SUCCESS
    # read component-definition
    fp = pathlib.Path(tmp_path) / 'component-definition.json'
    cd = ComponentDefinition.oscal_read(fp)
    # spot check
    component = cd.components[0]
    assert len(component.props) == 62
    assert len(component.control_implementations) == 1
    set_parameters = component.control_implementations[0].set_parameters
    assert len(set_parameters) == 4
    assert len(set_parameters[0].values) == 1
    assert set_parameters[0].values[0] == '20'


@set_cwd_unsafe(root_dir)
def test_execute_delete_param(tmp_path: pathlib.Path) -> None:
    """Test execute delete param."""
    _, section = _get_config_section_init(tmp_path, 'test-csv-to-oscal-cd-bp.config')
    section['component-definition'] = 'tests/data/csv/component-definitions/bp/component-definition.json'
    # delete param
    rows = _get_rows('tests/data/csv/bp.sample.v2.csv')
    row = rows[3]
    assert row[13] == 'allowed_admins_per_account'
    row[13] = ''
    row[14] = ''
    row[15] = ''
    row[16] = ''
    with mock.patch('trestle.tasks.csv_to_oscal_cd.csv.reader') as mock_csv_reader:
        mock_csv_reader.return_value = rows
        tgt = csv_to_oscal_cd.CsvToOscalComponentDefinition(section)
        retval = tgt.execute()
        assert retval == TaskOutcome.SUCCESS
    # read component-definition
    fp = pathlib.Path(tmp_path) / 'component-definition.json'
    cd = ComponentDefinition.oscal_read(fp)
    # spot check
    component = cd.components[0]
    assert len(component.props) == 59
    assert component.props[22].name == 'Parameter_Id'
    # Pydantic v2: Compare AnyUrl objects directly
    assert component.props[22].ns == AnyUrl('http://abc.github.io/compliance-trestle/schemas/oscal/cd')
    assert component.props[22].value == 'api_keys_rotated_days'
    assert component.props[22].class_ == 'scc_class'
    assert component.props[22].remarks == 'rule_set_04'


@set_cwd_unsafe(root_dir)
def test_execute_delete_params(tmp_path: pathlib.Path) -> None:
    """Test execute delete params."""
    _, section = _get_config_section_init(tmp_path, 'test-csv-to-oscal-cd-bp.config')
    section['component-definition'] = 'tests/data/csv/component-definitions/bp/component-definition.json'
    # delete params
    rows = _get_rows('tests/data/csv/bp.sample.v2.csv')
    for i in [3, 6, 8, 11]:
        for j in [13, 14, 15, 16]:
            rows[i][j] = ''
    with mock.patch('trestle.tasks.csv_to_oscal_cd.csv.reader') as mock_csv_reader:
        mock_csv_reader.return_value = rows
        tgt = csv_to_oscal_cd.CsvToOscalComponentDefinition(section)
        retval = tgt.execute()
        assert retval == TaskOutcome.SUCCESS
    # read component-definition
    fp = pathlib.Path(tmp_path) / 'component-definition.json'
    cd = ComponentDefinition.oscal_read(fp)
    # spot check
    component = cd.components[0]
    assert len(component.props) == 50
    for prop in component.props:
        assert prop.name != 'Parameter_Id'


@set_cwd_unsafe(root_dir)
def test_execute_add_param(tmp_path: pathlib.Path) -> None:
    """Test execute add param."""
    _, section = _get_config_section_init(tmp_path, 'test-csv-to-oscal-cd-bp.config')
    section['component-definition'] = 'tests/data/csv/component-definitions/bp/component-definition.json'
    # add param
    rows = _get_rows('tests/data/csv/bp.sample.v2.csv')
    row = rows[2]
    assert row[13] == ''
    row[13] = 'add-parameter-id'
    row[14] = 'add-parameter-description'
    row[15] = 'add-parameter-default-value'
    row[16] = 'add-parameter-value-alternatives'
    with mock.patch('trestle.tasks.csv_to_oscal_cd.csv.reader') as mock_csv_reader:
        mock_csv_reader.return_value = rows
        tgt = csv_to_oscal_cd.CsvToOscalComponentDefinition(section)
        retval = tgt.execute()
        assert retval == TaskOutcome.SUCCESS
    # read component-definition
    fp = pathlib.Path(tmp_path) / 'component-definition.json'
    cd = ComponentDefinition.oscal_read(fp)
    # spot check
    component = cd.components[0]
    assert component.props[2].name == 'Parameter_Id'
    assert component.props[2].value == 'add-parameter-id'
    assert component.props[2].remarks == 'rule_set_00'
    assert component.props[3].name == 'Parameter_Description'
    assert component.props[3].value == 'add-parameter-description'
    assert component.props[3].remarks == 'rule_set_00'
    assert component.props[4].name == 'Parameter_Value_Alternatives'
    assert component.props[4].value == 'add-parameter-value-alternatives'
    assert component.props[4].remarks == 'rule_set_00'
    assert component.props[4].remarks == 'rule_set_00'
    set_parameters = component.control_implementations[0].set_parameters
    assert len(set_parameters) == 5
    assert set_parameters[4].param_id == 'add-parameter-id'
    assert len(set_parameters[4].values) == 1
    assert set_parameters[4].values[0] == 'add-parameter-default-value'


@set_cwd_unsafe(root_dir)
def test_execute_delete_all_control_id_list(tmp_path: pathlib.Path) -> None:
    """Test execute delete all control id list."""
    _, section = _get_config_section_init(tmp_path, 'test-csv-to-oscal-cd-bp.config')
    section['component-definition'] = 'tests/data/csv/component-definitions/bp/component-definition.json'
    # delete all control lists
    rows = _get_rows('tests/data/csv/bp.sample.v2.csv')
    for i in range(1, len(rows)):
        rows[i][10] = ''
    with mock.patch('trestle.tasks.csv_to_oscal_cd.csv.reader') as mock_csv_reader:
        mock_csv_reader.return_value = rows
        tgt = csv_to_oscal_cd.CsvToOscalComponentDefinition(section)
        retval = tgt.execute()
        assert retval == TaskOutcome.SUCCESS
    # read component-definition
    fp = pathlib.Path(tmp_path) / 'component-definition.json'
    cd = ComponentDefinition.oscal_read(fp)
    # spot check
    if cd.components is not None:
        assert len(cd.components) == 0


@set_cwd_unsafe(root_dir)
def test_execute_delete_control_id(tmp_path: pathlib.Path) -> None:
    """Test execute delete control id."""
    _, section = _get_config_section_init(tmp_path, 'test-csv-to-oscal-cd-bp.config')
    section['component-definition'] = 'tests/data/csv/component-definitions/bp/component-definition.json'
    # delete control id
    rows = _get_rows('tests/data/csv/bp.sample.v2.csv')
    assert rows[2][10] == 'sc-7_smt.a sc-7_smt.b sc-7.3 sc-7.4_smt.a sc-7.5 ia-3'
    rows[2][10] = rows[2][10].replace(' ia-3', '')
    with mock.patch('trestle.tasks.csv_to_oscal_cd.csv.reader') as mock_csv_reader:
        mock_csv_reader.return_value = rows
        tgt = csv_to_oscal_cd.CsvToOscalComponentDefinition(section)
        retval = tgt.execute()
        assert retval == TaskOutcome.SUCCESS
    # read component-definition
    fp = pathlib.Path(tmp_path) / 'component-definition.json'
    cd = ComponentDefinition.oscal_read(fp)
    # spot check
    component = cd.components[0]
    control_implementation = component.control_implementations[0]
    implemented_requirements = control_implementation.implemented_requirements
    assert len(implemented_requirements) == 20
    assert implemented_requirements[3].control_id == 'sc-7.5'
    assert implemented_requirements[4].control_id == 'ac-6'


@set_cwd_unsafe(root_dir)
def test_execute_delete_control_id_multi(tmp_path: pathlib.Path) -> None:
    """Test execute delete control id multi."""
    _, section = _get_config_section_init(tmp_path, 'test-csv-to-oscal-cd-bp.config')
    section['component-definition'] = 'tests/data/csv/component-definitions/bp/component-definition.json'
    # delete control id multi
    rows = _get_rows('tests/data/csv/bp.sample.v2.csv')
    for i in range(1, len(rows)):
        rows[i][10] = rows[i][10].replace('ac-6', '')
    with mock.patch('trestle.tasks.csv_to_oscal_cd.csv.reader') as mock_csv_reader:
        mock_csv_reader.return_value = rows
        tgt = csv_to_oscal_cd.CsvToOscalComponentDefinition(section)
        retval = tgt.execute()
        assert retval == TaskOutcome.SUCCESS
    # read component-definition
    fp = pathlib.Path(tmp_path) / 'component-definition.json'
    cd = ComponentDefinition.oscal_read(fp)
    # spot check
    component = cd.components[0]
    control_implementation = component.control_implementations[0]
    implemented_requirements = control_implementation.implemented_requirements
    assert len(implemented_requirements) == 20
    for implemented_requirement in implemented_requirements:
        assert implemented_requirement.control_id != 'ac-6'


@set_cwd_unsafe(root_dir)
def test_execute_delete_control_id_smt(tmp_path: pathlib.Path) -> None:
    """Test execute delete control id smt."""
    _, section = _get_config_section_init(tmp_path, 'test-csv-to-oscal-cd-bp.config')
    section['component-definition'] = 'tests/data/csv/component-definitions/bp/component-definition.json'
    # delete control id smt
    rows = _get_rows('tests/data/csv/bp.sample.v2.csv')
    assert rows[4][10] == 'ac-3 ac-4 ac-6 sc-7_smt.a sc-7_smt.b sc-7.4_smt.a ac-14_smt.a cm-7_smt.a cm-7_smt.b'
    rows[4][10] = rows[4][10].replace(' cm-7_smt.b', '')
    with mock.patch('trestle.tasks.csv_to_oscal_cd.csv.reader') as mock_csv_reader:
        mock_csv_reader.return_value = rows
        tgt = csv_to_oscal_cd.CsvToOscalComponentDefinition(section)
        retval = tgt.execute()
        assert retval == TaskOutcome.SUCCESS
    # read component-definition
    fp = pathlib.Path(tmp_path) / 'component-definition.json'
    cd = ComponentDefinition.oscal_read(fp)
    # spot check
    component = cd.components[0]
    control_implementation = component.control_implementations[0]
    implemented_requirements = control_implementation.implemented_requirements
    assert len(implemented_requirements) == 21
    assert implemented_requirements[10].control_id == 'cm-7'
    statements = implemented_requirements[10].statements
    assert len(statements) == 1
    assert statements[0].statement_id == 'cm-7_smt.a'


@set_cwd_unsafe(root_dir)
def test_execute_add_control_id(tmp_path: pathlib.Path) -> None:
    """Test execute add control id."""
    _, section = _get_config_section_init(tmp_path, 'test-csv-to-oscal-cd-bp.config')
    section['component-definition'] = 'tests/data/csv/component-definitions/bp/component-definition.json'
    # add control id
    rows = _get_rows('tests/data/csv/bp.sample.v2.csv')
    assert rows[2][10] == 'sc-7_smt.a sc-7_smt.b sc-7.3 sc-7.4_smt.a sc-7.5 ia-3'
    rows[2][10] = rows[2][10] + ' ld-0'
    with mock.patch('trestle.tasks.csv_to_oscal_cd.csv.reader') as mock_csv_reader:
        mock_csv_reader.return_value = rows
        tgt = csv_to_oscal_cd.CsvToOscalComponentDefinition(section)
        retval = tgt.execute()
        assert retval == TaskOutcome.SUCCESS
    # read component-definition
    fp = pathlib.Path(tmp_path) / 'component-definition.json'
    cd = ComponentDefinition.oscal_read(fp)
    # spot check
    component = cd.components[0]
    control_implementation = component.control_implementations[0]
    implemented_requirements = control_implementation.implemented_requirements
    assert len(implemented_requirements) == 22
    assert implemented_requirements[21].control_id == 'ld-0'


@set_cwd_unsafe(root_dir)
def test_execute_add_control_id_smt(tmp_path: pathlib.Path) -> None:
    """Test execute add control mapping smt."""
    _, section = _get_config_section_init(tmp_path, 'test-csv-to-oscal-cd-bp.config')
    section['component-definition'] = 'tests/data/csv/component-definitions/bp/component-definition.json'
    # add control mapping smt
    rows = _get_rows('tests/data/csv/bp.sample.v2.csv')
    assert rows[2][10] == 'sc-7_smt.a sc-7_smt.b sc-7.3 sc-7.4_smt.a sc-7.5 ia-3'
    rows[2][10] = rows[2][10] + ' ld-0_smt.a'
    with mock.patch('trestle.tasks.csv_to_oscal_cd.csv.reader') as mock_csv_reader:
        mock_csv_reader.return_value = rows
        tgt = csv_to_oscal_cd.CsvToOscalComponentDefinition(section)
        retval = tgt.execute()
        assert retval == TaskOutcome.SUCCESS
    # read component-definition
    fp = pathlib.Path(tmp_path) / 'component-definition.json'
    cd = ComponentDefinition.oscal_read(fp)
    # spot check
    component = cd.components[0]
    control_implementation = component.control_implementations[0]
    implemented_requirements = control_implementation.implemented_requirements
    assert len(implemented_requirements) == 22
    assert implemented_requirements[21].control_id == 'ld-0'
    assert len(implemented_requirements[21].statements) == 1
    statement = implemented_requirements[21].statements[0]
    assert statement.statement_id == 'ld-0_smt.a'
    assert len(statement.props) == 1
    assert statement.props[0].name == 'Rule_Id'
    assert statement.props[0].value == 'account_owner_authorized_ip_range_configured'


@set_cwd_unsafe(root_dir)
def test_execute_delete_property(tmp_path: pathlib.Path) -> None:
    """Test execute delete property."""
    _, section = _get_config_section_init(tmp_path, 'test-csv-to-oscal-cd-bp.config')
    section['component-definition'] = 'tests/data/csv/component-definitions/bp/component-definition.json'
    # delete property
    rows = _get_rows('tests/data/csv/bp.sample.v2.csv')
    assert rows[2][3] == 'account_owner_authorized_ip_range_configured'
    assert rows[2][4] == 'Check whether authorized IP ranges are configured by the account owner'
    rows[2][3] = ''
    rows[2][4] = ''
    with mock.patch('trestle.tasks.csv_to_oscal_cd.csv.reader') as mock_csv_reader:
        mock_csv_reader.return_value = rows
        tgt = csv_to_oscal_cd.CsvToOscalComponentDefinition(section)
        retval = tgt.execute()
        assert retval == TaskOutcome.SUCCESS
    # read component-definition
    fp = pathlib.Path(tmp_path) / 'component-definition.json'
    cd = ComponentDefinition.oscal_read(fp)
    # spot check
    component = cd.components[0]
    assert len(component.props) == 60
    assert component.props[0].name == 'Rule_Id'
    assert component.props[1].name == 'Rule_Description'
    assert component.props[2].name == 'Reference_Id'


@set_cwd_unsafe(root_dir)
def test_execute_add_property(tmp_path: pathlib.Path) -> None:
    """Test execute add property."""
    _, section = _get_config_section_init(tmp_path, 'test-csv-to-oscal-cd-bp.config')
    section['component-definition'] = 'tests/data/csv/component-definitions/bp/component-definition.json'
    # add property
    rows = _get_rows('tests/data/csv/bp.sample.v2.csv')
    assert rows[2][5] == ''
    assert rows[2][6] == ''
    rows[2][5] = 'add-fetcher'
    rows[2][6] = 'add-fetcher-description'
    with mock.patch('trestle.tasks.csv_to_oscal_cd.csv.reader') as mock_csv_reader:
        mock_csv_reader.return_value = rows
        tgt = csv_to_oscal_cd.CsvToOscalComponentDefinition(section)
        retval = tgt.execute()
        assert retval == TaskOutcome.SUCCESS
    # read component-definition
    fp = pathlib.Path(tmp_path) / 'component-definition.json'
    cd = ComponentDefinition.oscal_read(fp)
    # spot check
    component = cd.components[0]
    assert len(component.props) == 64
    assert component.props[0].name == 'Rule_Id'
    assert component.props[1].name == 'Rule_Description'
    assert component.props[2].name == 'Check_Id'
    assert component.props[3].name == 'Check_Description'
    assert component.props[4].name == 'Reference_Id'
    assert component.props[5].name == 'Fetcher'
    assert component.props[5].value == 'add-fetcher'
    assert component.props[6].name == 'Fetcher_Description'
    assert component.props[6].value == 'add-fetcher-description'


@set_cwd_unsafe(root_dir)
def test_execute_with_risk_properties(tmp_path: pathlib.Path) -> None:
    """Test execute with risk properties."""
    _, section = _get_config_section_init(tmp_path, 'test-csv-to-oscal-cd-bp.config')
    # add risk properties
    rows = _get_rows('tests/data/csv/bp.sample.v2.csv')
    rows[0].append('Original_Risk_Rating')
    rows[0].append('Adjusted_Risk_Rating')
    rows[0].append('Risk_Adjustment')
    # row 3 will be tested
    rows[2].append('add-original-risk-rating')
    rows[2].append('add-adjusted-risk-rating')
    rows[2].append('add-risk-adjustment')
    # ensure all rows have a value for the risk columns to execute task successfully
    for row in rows[3:]:
        row.append('')
        row.append('')
        row.append('')
    with mock.patch('trestle.tasks.csv_to_oscal_cd.csv.reader') as mock_csv_reader:
        mock_csv_reader.return_value = rows
        tgt = csv_to_oscal_cd.CsvToOscalComponentDefinition(section)
        retval = tgt.execute()
        assert retval == TaskOutcome.SUCCESS
    # read component-definition
    fp = pathlib.Path(tmp_path) / 'component-definition.json'
    cd = ComponentDefinition.oscal_read(fp)
    # spot check
    component = cd.components[0]
    # the bp.sample.v2.csv before mock has 62 properties
    assert len(component.props) == 65
    assert component.props[0].name == 'Rule_Id'
    assert component.props[1].name == 'Rule_Description'
    assert component.props[2].name == 'Check_Id'
    assert component.props[3].name == 'Check_Description'
    assert component.props[4].name == 'Original_Risk_Rating'
    assert component.props[4].value == 'add-original-risk-rating'
    assert component.props[5].name == 'Adjusted_Risk_Rating'
    assert component.props[5].value == 'add-adjusted-risk-rating'
    assert component.props[6].name == 'Risk_Adjustment'
    assert component.props[6].value == 'add-risk-adjustment'


@set_cwd_unsafe(root_dir)
def test_execute_with_ignored_risk_properties(tmp_path: pathlib.Path) -> None:
    """Test execute with ignored risk properties when component type is validation."""
    _, section = _get_config_section_init(tmp_path, 'test-csv-to-oscal-cd-bp.config')
    # add risk properties
    rows = _get_rows('tests/data/csv/bp.sample.v2.csv')
    rows[0].append('Original_Risk_Rating')
    rows[0].append('Adjusted_Risk_Rating')
    rows[0].append('Risk_Adjustment')
    # row 3 will be tested
    rows[2].append('add-original-risk-rating')
    rows[2].append('add-adjusted-risk-rating')
    rows[2].append('add-risk-adjustment')
    # ensure all rows have a value for the risk columns to execute task successfully
    for row in rows[3:]:
        row.append('')
        row.append('')
        row.append('')
    # set validation component type
    assert rows[0][9] == 'Component_Type'
    assert rows[2][9] == 'service'
    rows[2][9] = 'validation'
    with mock.patch('trestle.tasks.csv_to_oscal_cd.csv.reader') as mock_csv_reader:
        mock_csv_reader.return_value = rows
        tgt = csv_to_oscal_cd.CsvToOscalComponentDefinition(section)
        retval = tgt.execute()
        assert retval == TaskOutcome.SUCCESS
    # read component-definition
    fp = pathlib.Path(tmp_path) / 'component-definition.json'
    cd = ComponentDefinition.oscal_read(fp)
    # spot check
    component = cd.components[0]
    # Pydantic v2: component.type is StringDatatype RootModel
    from trestle.oscal.common import StringDatatype

    assert isinstance(component.type, StringDatatype) and component.type.root == 'validation'
    # there are 4 component validation props: Rule_Id, Check_Id, Check_Description, Reference_Id
    assert len(component.props) == 4
    for prop in component.props:
        assert prop.name != 'Original_Risk_Rating'
        assert prop.name != 'Adjusted_Risk_Rating'
        assert prop.name != 'Risk_Adjustment'


@set_cwd_unsafe(root_dir)
def test_execute_rule_name_overlap(tmp_path: pathlib.Path) -> None:
    """Test execute rule name overlap."""
    _, section = _get_config_section_init(tmp_path, 'test-csv-to-oscal-cd-rule-name-overlap.config')
    rows = _get_rows(section['csv-file'])
    with mock.patch('trestle.tasks.csv_to_oscal_cd.csv.reader') as mock_csv_reader:
        mock_csv_reader.return_value = rows
        tgt = csv_to_oscal_cd.CsvToOscalComponentDefinition(section)
        retval = tgt.execute()
        assert retval == TaskOutcome.SUCCESS
    # read component-definition
    fp = pathlib.Path(tmp_path) / 'component-definition.json'
    cd = ComponentDefinition.oscal_read(fp)
    # spot check
    component = cd.components[0]
    # In Pydantic v2, component.type is a StringDatatype RootModel, need .root to get string
    assert component.type.root.lower() == 'validation'
    assert len(component.props) == 20
    assert component.props[0].name == 'Rule_Id'
    assert component.props[0].value == 'RULE-1.1'
    assert component.props[3].name == 'Target_Component'
    assert component.props[3].value == 'Target-A'
    assert component.props[12].name == 'Rule_Id'
    assert component.props[12].value == 'RULE-1.1'
    assert component.props[15].name == 'Target_Component'
    assert component.props[15].value == 'Target-B'


@set_cwd_unsafe(root_dir)
def test_execute_add_user_property(tmp_path: pathlib.Path) -> None:
    """Test execute add user property."""
    _, section = _get_config_section_init(tmp_path, 'test-csv-to-oscal-cd-bp.config')
    section['component-definition'] = 'tests/data/csv/component-definitions/bp/component-definition.json'
    # add user property
    rows = _get_rows('tests/data/csv/bp.sample.v2.csv')
    rows[0].append('New_Column_Name')
    rows[1].append('New_Column_Name column description')
    for i in range(2, len(rows)):
        rows[i].append(f'new-column-value-{i}')
    with mock.patch('trestle.tasks.csv_to_oscal_cd.csv.reader') as mock_csv_reader:
        mock_csv_reader.return_value = rows
        tgt = csv_to_oscal_cd.CsvToOscalComponentDefinition(section)
        retval = tgt.execute()
        assert retval == TaskOutcome.SUCCESS
    # read component-definition
    fp = pathlib.Path(tmp_path) / 'component-definition.json'
    cd = ComponentDefinition.oscal_read(fp)
    # spot check
    component = cd.components[0]
    assert len(component.props) == 71
    assert component.props[5].name == 'New_Column_Name'
    assert component.props[5].value == 'new-column-value-2'


@set_cwd_unsafe(root_dir)
def test_execute_validation(tmp_path: pathlib.Path) -> None:
    """Test execute validation."""
    _, section = _get_config_section_init(tmp_path, 'test-csv-to-oscal-cd-bp.config')
    section['component-definition'] = 'tests/data/csv/component-definitions/bp/component-definition.json'
    # set validation component type
    rows = _get_rows('tests/data/csv/bp.sample.v2.csv')
    row = [
        'validation-reference-id',
        'validation-rule-id',
        'validation-rule-description',
        'validation-check-id',
        'validation-check-description',
        'validation-fetcher',
        'validation-fetcher-description',
        'https://abc.com/validation-profile-reference-url',
        'validation-profile-description',
        'validation',
        'validation-control-id-list',
        'IAM',
        'IAM',
        'validation-parameter-id',
        'validation-parameter-description',
        'validation-parameter-value-default',
        'validation-parameter-value-alternatives',
        'https://abc.com/validation-namespace',
    ]
    rows.append(row)
    with mock.patch('trestle.tasks.csv_to_oscal_cd.csv.reader') as mock_csv_reader:
        mock_csv_reader.return_value = rows
        tgt = csv_to_oscal_cd.CsvToOscalComponentDefinition(section)
        retval = tgt.execute()
        assert retval == TaskOutcome.SUCCESS
    # read component-definition
    fp = pathlib.Path(tmp_path) / 'component-definition.json'
    cd = ComponentDefinition.oscal_read(fp)
    # spot check
    component = cd.components[1]
    # Pydantic v2: component.type is StringDatatype RootModel
    from trestle.oscal.common import StringDatatype

    assert isinstance(component.type, StringDatatype) and component.type.root == 'validation'
    assert component.title == 'IAM'
    assert component.description == 'IAM'
    assert len(component.props) == 6
    assert component.props[0].name == 'Rule_Id'
    assert component.props[0].value == 'validation-rule-id'
    assert component.props[0].class_ == 'scc_class'
    assert component.props[1].name == 'Check_Id'
    assert component.props[1].value == 'validation-check-id'
    assert component.props[2].name == 'Check_Description'
    assert component.props[2].value == 'validation-check-description'
    assert component.control_implementations is None


@set_cwd_unsafe(root_dir)
def test_execute_invalid_set_parameter_values(tmp_path: pathlib.Path) -> None:
    """Test execute invalid set parameter (PARAMETER_ID, Parameter_Value_Default) values."""
    _, section = _get_config_section_init(tmp_path, 'test-csv-to-oscal-cd-bp.config')
    # inject invalid set parameter values
    rows = _get_rows('tests/data/csv/bp.sample.v2.csv')
    assert rows[3][13] == 'allowed_admins_per_account'
    assert rows[3][15] == '10'
    rows[3][13] = 'allowed admins per account'
    rows[3][15] = '10 '
    with mock.patch('trestle.tasks.csv_to_oscal_cd.csv.reader') as mock_csv_reader:
        mock_csv_reader.return_value = rows
        tgt = csv_to_oscal_cd.CsvToOscalComponentDefinition(section)
        with pytest.raises(RuntimeError) as exc_info:
            tgt._execute()

        exeception_value = str(exc_info.value)
        assert exeception_value == (
            'row 4: "allowed admins per account" is invalid for column Parameter_Id '
            'and/or "10 " is invalid for column Parameter_Value_Default'
        )


@set_cwd_unsafe(root_dir)
def test_row_property_builder(tmp_path):
    """Test row property builder."""
    # valid
    prop = csv_to_oscal_cd.row_property_builder(
        row=0, name='name', value='value', ns='https://www.ibm.com', class_='class', remarks='remarks'
    )
    assert prop
    # missing name
    try:
        prop = csv_to_oscal_cd.row_property_builder(
            row=0, name=None, value='value', ns='https://www.ibm.com', class_='class', remarks='remarks'
        )
        raise AssertionError('missing name OK?')
    except Exception:
        assert prop
    # missing value
    try:
        prop = csv_to_oscal_cd.row_property_builder(
            row=0, name='name', value=None, ns='https://www.ibm.com', class_='class', remarks='remarks'
        )
        raise AssertionError('missing value OK?')
    except Exception:
        assert prop
    # invalid ns
    try:
        prop = csv_to_oscal_cd.row_property_builder(
            row=0, name='name', value='value', ns='foobar', class_='class', remarks='remarks'
        )
        raise AssertionError('invalid ns OK?')
    except Exception:
        assert prop
    # invalid class
    try:
        prop = csv_to_oscal_cd.row_property_builder(
            row=0, name='name', value='value', ns='https://www.ibm.com', class_='\n', remarks='remarks'
        )
        raise AssertionError('invalid class OK?')
    except Exception:
        assert prop


@set_cwd_unsafe(root_dir)
def test_execute_merge_preserves_ir_rule_id_when_title_ne_description(tmp_path: pathlib.Path) -> None:
    """Merge keeps IR Rule_Id props when Component_Title != Component_Description (#2379)."""
    _, section = _get_config_section_init(tmp_path, 'test-csv-to-oscal-cd-bp.config')
    section['csv-file'] = 'tests/data/csv/title-ne-desc.csv'
    section['component-definition'] = 'tests/data/csv/component-definitions/title-ne-desc/component-definition.json'
    section['validate-controls'] = 'off'
    tgt = csv_to_oscal_cd.CsvToOscalComponentDefinition(section)
    retval = tgt.execute()
    assert retval == TaskOutcome.SUCCESS
    fp = pathlib.Path(tmp_path) / 'component-definition.json'
    cd = ComponentDefinition.oscal_read(fp)
    ir = cd.components[0].control_implementations[0].implemented_requirements[0]
    assert ir.props[0].name == 'Rule_Id'
    assert ir.props[0].value == 'rule_one'


def _execute_rows(section: configparser.SectionProxy, rows: List[List[str]]) -> Dict[str, List[str]]:
    """Execute task for rows, get param values, and make the output the existing component-definition for next time."""
    with mock.patch('trestle.tasks.csv_to_oscal_cd.csv.reader') as mock_csv_reader:
        mock_csv_reader.return_value = [list(row) for row in rows]
        tgt = csv_to_oscal_cd.CsvToOscalComponentDefinition(section)
        assert tgt.execute() == TaskOutcome.SUCCESS
    fp = pathlib.Path(section['output-dir']) / 'component-definition.json'
    section['component-definition'] = str(fp)
    cd = ComponentDefinition.oscal_read(fp)
    set_parameters = cd.components[0].control_implementations[0].set_parameters
    return {set_parameter.param_id: set_parameter.values for set_parameter in set_parameters}


@set_cwd_unsafe(root_dir)
def test_execute_update_same_csv_keeps_param_list_values(tmp_path: pathlib.Path) -> None:
    """Test execute twice with the same csv keeps param list values separate."""
    _, section = _get_config_section_init(tmp_path, 'test-csv-to-oscal-cd-bp.config')
    rows = _get_rows('tests/data/csv/bp.sample.v3.csv')
    first = _execute_rows(section, rows)
    assert first['api_keys_rotated_days'] == ['x', 'y', 'z']
    assert _execute_rows(section, rows) == first


@set_cwd_unsafe(root_dir)
def test_execute_update_change_param_list_values(tmp_path: pathlib.Path) -> None:
    """Test execute update with changed param list values."""
    _, section = _get_config_section_init(tmp_path, 'test-csv-to-oscal-cd-bp.config')
    rows = _get_rows('tests/data/csv/bp.sample.v3.csv')
    _execute_rows(section, rows)
    row = next(row for row in rows if row[13] == 'api_keys_rotated_days')
    row[15] = 'x, w'
    assert _execute_rows(section, rows)['api_keys_rotated_days'] == ['x', 'w']
    # empty entries are ignored
    row[15] = 'x, v,'
    assert _execute_rows(section, rows)['api_keys_rotated_days'] == ['x', 'v']


@set_cwd_unsafe(root_dir)
def test_execute_update_add_param_list_values(tmp_path: pathlib.Path) -> None:
    """Test execute update with added param, shared by two rules, having list values."""
    _, section = _get_config_section_init(tmp_path, 'test-csv-to-oscal-cd-bp.config')
    section['component-definition'] = 'tests/data/csv/component-definitions/bp/component-definition.json'
    rows = _get_rows('tests/data/csv/bp.sample.v2.csv')
    rows_without_param = [row for row in rows[2:] if row[13] == '']
    assert len(rows_without_param) >= 2
    for row in rows_without_param[:2]:
        row[13] = 'add-parameter-id'
        row[14] = 'add-parameter-description'
        row[15] = 'a, b'
    assert _execute_rows(section, rows)['add-parameter-id'] == ['a', 'b']
    # same csv again
    assert _execute_rows(section, rows)['add-parameter-id'] == ['a', 'b']


@pytest.mark.parametrize('shared', [False, True])
@set_cwd_unsafe(root_dir)
def test_execute_update_repairs_unseparated_param_list_values(tmp_path: pathlib.Path, shared: bool) -> None:
    """Test execute update separates list values that the existing component-definition holds as one value."""
    _, section = _get_config_section_init(tmp_path, 'test-csv-to-oscal-cd-bp.config')
    rows = _get_rows('tests/data/csv/bp.sample.v3.csv')
    row = next(row for row in rows if row[13] == 'api_keys_rotated_days')
    if shared:
        other = next(row for row in rows[2:] if row[13] == '')
        other[13:17] = row[13:17]
    _execute_rows(section, rows)
    # existing component-definition with unseparated values
    fp = pathlib.Path(section['component-definition'])
    cd = ComponentDefinition.oscal_read(fp)
    for set_parameter in cd.components[0].control_implementations[0].set_parameters:
        if set_parameter.param_id == 'api_keys_rotated_days':
            set_parameter.values = [row[15]]
    cd.oscal_write(fp)
    assert _execute_rows(section, rows)['api_keys_rotated_days'] == ['x', 'y', 'z']
