# -*- mode:python; coding:utf-8 -*-

# Copyright (c) 2026 The OSCAL Compass Authors. All rights reserved.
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
"""Unit tests for SSP to AssessmentPlan transformation."""

from __future__ import annotations

import datetime
from pathlib import Path

import pytest
from pydantic import AnyUrl

import trestle.common.const as const
import trestle.oscal.common as common
from trestle.common.err import TrestleError
from trestle.oscal import OSCAL_VERSION
from trestle.oscal.assessment_plan import AssessmentPlan
from trestle.oscal.assessment_plan import Model as AssessmentPlanModel
from trestle.oscal.ssp import (
    AuthorizationBoundary,
    ByComponent,
    ControlImplementation,
    ImplementedRequirement,
    ImportProfile,
    InformationType,
    OperationalStateValidValues,
    Statement,
    Status1,
    SystemCharacteristics,
    SystemImplementation,
    SystemInformation,
    SystemSecurityPlan,
)
from trestle.transforms.ssp_to_sap import SspToSapTransformer, ssp_to_assessment_plan
from trestle.transforms.transformer_factory import TransformerBase, TransformerFactory

_CD_NS = f'{const.TRESTLE_GENERIC_NS}/cd'
_SERVICE_COMP_UUID = '4e19131e-b361-4f0e-8262-02bf4456202e'
_THIS_SYSTEM_UUID = 'ceb0b4b0-8b3c-4e71-8874-57d42c0f36e3'
_VALIDATOR_UUID = '701c70f1-482b-42b0-a419-9870158cd9e2'
_SECOND_COMP_UUID = 'c8106bc8-5174-4e86-91a4-52f2fe0ed027'
_THIRD_COMP_UUID = '99999999-8888-4777-8666-555555555555'
_OP_STATUS = common.Status(state=common.SystemComponentOperationalStateValidValues.operational)


def _prop(name: str, value: str, remarks: str | None = None, ns: str | None = _CD_NS) -> common.Property:
    """Build a Trestle test Property."""
    return common.Property(name=name, value=value, remarks=remarks, ns=AnyUrl(ns) if ns is not None else None)


def _minimal_ssp(components: list[common.SystemComponent], control_imp: ControlImplementation) -> SystemSecurityPlan:
    """Construct a minimal valid OSCAL 1.2.1 SystemSecurityPlan fixture."""
    return SystemSecurityPlan(
        uuid='05bc8eb4-4a8a-4b54-8c10-ee3eba2c401f',
        metadata=common.Metadata(
            title='Test SSP',
            last_modified=datetime.datetime(2026, 4, 27, 15, 44, 8, tzinfo=datetime.UTC),
            version='0.1.0',
            oscal_version=common.OscalVersion(root=common.StringDatatype(root=OSCAL_VERSION)),
        ),
        import_profile=ImportProfile(href='profiles/example/profile.json'),
        system_characteristics=SystemCharacteristics(
            system_ids=[common.SystemId(id='sys-1')],
            system_name='Example System',
            description='System description',
            system_information=SystemInformation(
                information_types=[InformationType(title='System Info', description='Info description')]
            ),
            status=Status1(state=OperationalStateValidValues.operational),
            authorization_boundary=AuthorizationBoundary(description='Boundary description'),
        ),
        system_implementation=SystemImplementation(components=components),
        control_implementation=control_imp,
    )


def _build_reference_ssp() -> SystemSecurityPlan:
    """Build an OSCAL 1.2.1 SSP matching oscal-sdk-go test-ssp.json semantics."""
    service_comp = common.SystemComponent(
        uuid=_SERVICE_COMP_UUID,
        type=common.StringDatatype(root='service'),
        title='Example Service',
        description='An example service for SSP testing',
        status=_OP_STATUS,
        props=[
            _prop('Rule_Id', 'rule-1', 'rule_set_00'),
            _prop('Rule_Description', 'Rule 1 description', 'rule_set_00'),
            _prop('Parameter_Id', 'param-1', 'rule_set_00'),
            _prop('Parameter_Description', 'Param 1 description', 'rule_set_00'),
            _prop('Parameter_Value_Alternatives', '1, 2, 3', 'rule_set_00'),
            _prop('Rule_Id', 'rule-2', 'rule_set_01'),
            _prop('Rule_Description', 'Rule 2 description', 'rule_set_01'),
        ],
    )
    this_system_comp = common.SystemComponent(
        uuid=_THIS_SYSTEM_UUID,
        type=common.SystemComponentTypeValidValues.this_system,
        title='Custom Main System Title',
        description='Main system component skipped via type=this-system even with custom title',
        status=_OP_STATUS,
        props=[_prop('Rule_Id', 'ignored-rule', 'rule_set_99')],
    )
    validator_comp = common.SystemComponent(
        uuid=_VALIDATOR_UUID,
        type=common.StringDatatype(root='validation'),
        title='Validator',
        description='An example validation component',
        status=_OP_STATUS,
        props=[
            _prop('Rule_Id', 'rule-1', 'rule_set_00'),
            _prop('Rule_Description', 'Rule 1 description', 'rule_set_00'),
            _prop('Check_Id', 'check-1', 'rule_set_00'),
            _prop('Check_Description', 'Check 1 Description', 'rule_set_00'),
        ],
    )
    no_props_comp = common.SystemComponent(
        uuid='11111111-2222-4333-8444-555555555555',
        type=common.SystemComponentTypeValidValues.software,
        title='No Props Component',
        description='Component without rule properties',
        status=_OP_STATUS,
    )

    req_ex1 = ImplementedRequirement(
        uuid='db7b97db-dadc-4afd-850a-245ca09cb811',
        control_id='ex-1',
        statements=[
            Statement(
                statement_id='ex-1_smt',
                uuid='7ad47329-dc55-4196-a19d-178a8fe7438e',
                by_components=[
                    ByComponent(
                        component_uuid=_SERVICE_COMP_UUID,
                        uuid='a64681b2-fbcb-46eb-90fd-0d55aa74ac7c',
                        description='Example 1 Statement Implementation',
                        props=[_prop('Rule_Id', 'rule-1')],
                    )
                ],
            )
        ],
        by_components=[
            ByComponent(
                component_uuid=_SERVICE_COMP_UUID,
                uuid='126b5dcd-30cc-4521-9aa8-5f9f6781a6c4',
                description='Example 1 implementation',
                props=[_prop('Rule_Id', 'rule-2')],
            ),
            ByComponent(component_uuid=_THIS_SYSTEM_UUID, uuid='04deed1d-87c2-4ec6-8a6c-5973511d8758', description=''),
        ],
    )
    req_ex2 = ImplementedRequirement(
        uuid='08e93a77-16e3-4881-9694-e77f114a164b',
        control_id='ex-2',
        by_components=[
            ByComponent(
                component_uuid=_SERVICE_COMP_UUID,
                uuid='d93f7198-5ea9-4add-a279-7428098e9b48',
                description='Example 2 implementation',
                props=[_prop('Rule_Id', 'rule-1')],
                set_parameters=[common.SetParameter(param_id='param-1', values=['2'])],
            )
        ],
    )
    req_unmapped_ctrl = ImplementedRequirement(uuid='22222222-3333-4444-8555-666666666666', control_id='ex-unmapped')

    control_imp = ControlImplementation(
        description='Example control implementation for the system.',
        set_parameters=[common.SetParameter(param_id='param-1', values=['2'])],
        implemented_requirements=[req_ex1, req_ex2, req_unmapped_ctrl],
    )
    return _minimal_ssp([service_comp, this_system_comp, validator_comp, no_props_comp], control_imp)


def test_ssp_to_assessment_plan_reference_immutability_and_roundtrip(tmp_path: Path) -> None:
    """Verify oscal-sdk-go parity, zero input SSP/internal aliasing mutation, and lossless JSON roundtrip."""
    ssp = _build_reference_ssp()
    ssp_before = ssp.model_dump(mode='json')
    plan = ssp_to_assessment_plan(ssp, '  ssp/system-security-plan.json  ', title='  My SAP  ')

    assert plan.metadata.title == 'My SAP'
    assert plan.import_ssp.href == 'ssp/system-security-plan.json'
    assert plan.local_definitions is not None
    assert plan.local_definitions.components is None
    assert plan.local_definitions.activities is not None
    assert len(plan.local_definitions.activities) == 2

    acts_by_title = {act.title: act for act in plan.local_definitions.activities}
    assert set(acts_by_title) == {'rule-1', 'rule-2'}

    act1 = acts_by_title['rule-1']
    assert act1.description == 'Rule 1 description'
    assert act1.steps is not None and len(act1.steps) == 1
    assert act1.steps[0].title == 'check-1'
    assert act1.steps[0].description == 'Check 1 Description'
    assert act1.props is not None
    assert [(p.name, p.value, p.class_) for p in act1.props] == [
        ('method', 'TEST', None),
        ('param-1', '2', 'test-parameter'),
    ]
    assert act1.related_controls is not None
    ctrl_sel_1 = act1.related_controls.control_selections[0]
    assert isinstance(ctrl_sel_1, common.ControlSelections)
    assert [c.control_id for c in ctrl_sel_1.include_controls] == ['ex-1', 'ex-2']
    assert all(c.statement_ids is None for c in ctrl_sel_1.include_controls)

    act2 = acts_by_title['rule-2']
    assert act2.steps is None
    assert act2.props is not None and len(act2.props) == 1

    top_sel = plan.reviewed_controls.control_selections[0]
    assert isinstance(top_sel, common.ControlSelections)
    assert [c.control_id for c in top_sel.include_controls] == ['ex-1', 'ex-2']

    assert plan.assessment_subjects is not None and len(plan.assessment_subjects) == 1
    subj = plan.assessment_subjects[0]
    assert isinstance(subj, common.AssessmentSubjectSpecific)
    assert [s.subject_uuid for s in subj.include_subjects] == [_SERVICE_COMP_UUID]

    assert plan.assessment_assets is not None and plan.assessment_assets.components is not None
    assert [c.uuid for c in plan.assessment_assets.components] == [_VALIDATOR_UUID]
    platform = plan.assessment_assets.assessment_platforms[0]
    assert platform.uses_components is not None
    assert [u.component_uuid for u in platform.uses_components] == [_VALIDATOR_UUID]

    assert plan.tasks is not None and len(plan.tasks) == 1
    assert plan.tasks[0].associated_activities is not None and len(plan.tasks[0].associated_activities) == 2

    serialized = plan.oscal_serialize_json(pretty=True)
    assert AssessmentPlanModel.model_validate_json(serialized).assessment_plan == plan
    out_file = tmp_path / 'assessment-plan.json'
    plan.oscal_write(out_file)
    assert AssessmentPlan.oscal_read(out_file) == plan

    # Mutating returned plan must not mutate input SSP or sibling plan fields.
    assert plan.assessment_assets.components[0].props is not None
    plan.assessment_assets.components[0].props.append(_prop('Check_Id', 'mutated-check', 'rule_set_00'))
    ctrl_sel_1.include_controls[0].statement_ids = ['ex-1_smt.a']
    subj.include_subjects[0].subject_uuid = _SECOND_COMP_UUID
    assert ssp.model_dump(mode='json') == ssp_before
    assert top_sel.include_controls[0].statement_ids is None
    task_subj = plan.tasks[0].subjects
    assert task_subj is not None and isinstance(task_subj[0].root, common.AssessmentSubjectSpecific)
    assert task_subj[0].root.include_subjects[0].subject_uuid == _SERVICE_COMP_UUID


def test_uuid_indexing_hybrid_checks_param_precedence_and_non_rule_skip() -> None:
    """Covers same-title UUID isolation, hybrid checks, Parameter_Id2, param precedence, and non-rule comp skipping."""
    envoy_a = common.SystemComponent(
        uuid=_SERVICE_COMP_UUID,
        type=common.SystemComponentTypeValidValues.service,
        title='Envoy',
        description='First Envoy instance with hybrid local+external checks and Parameter_Id2',
        status=_OP_STATUS,
        props=[
            _prop('Unremarked_Prop', 'ignored'),
            _prop('Non_Rule_Prop', 'ignored', 'misc_group'),
            _prop('Rule_Id', 'foreign-ns', 'foreign_group', ns=f'https://evil.example/?ref={const.TRESTLE_GENERIC_NS}'),
            _prop('Rule_Id', 'r_local', 'rs_0'),
            _prop('Rule_Description', 'Local rule', 'rs_0'),
            _prop('Foreign_In_Group', 'ignored', 'rs_0', ns='https://example.com/ns'),
            _prop('Check_Id', 'c_local', 'rs_0'),
            _prop('Check_Description', 'Local check desc', 'rs_0'),
            _prop('Parameter_Id_1', 'timeout', 'rs_0'),
            _prop('Parameter_Description_1', 'Timeout seconds', 'rs_0'),
            _prop('Parameter_Value_Default_1', '5', 'rs_0'),
            _prop('Parameter_Id_2', 'retry_limit', 'rs_0'),
            _prop('Parameter_Value_Default_2', '3', 'rs_0'),
            _prop('Parameter_Id2', 'mode_octal', 'rs_0'),
            _prop('Parameter_Value_Default2', '0600', 'rs_0'),
            _prop('Parameter_Id4', 'no_default_n4', 'rs_0'),
            _prop('Parameter_Id_4', 'with_default_u4', 'rs_0'),
            _prop('Parameter_Value_Default_4', '9', 'rs_0'),
            _prop('Parameter_Id10', 'max_conn', 'rs_0'),
            _prop('Parameter_Value_Default10', '100', 'rs_0'),
            _prop('Parameter_Id_3', 'unset_param', 'rs_0'),
            _prop('Parameter_Description_9', 'Orphan description without Parameter_Id', 'rs_0'),
            _prop('Rule_Id', 'r_local', 'rs_0_dup'),
            _prop('Check_Id', 'c_local', 'rs_0_dup'),
            _prop('Rule_Id', 'r_ext', 'rs_1'),
            _prop('Rule_Id', 'unmapped_rule', 'rs_unmapped'),
        ],
    )
    envoy_b = common.SystemComponent(
        uuid=_SECOND_COMP_UUID,
        type=common.SystemComponentTypeValidValues.service,
        title='Envoy',
        description='Second Envoy instance sharing title=Envoy but distinct UUID',
        status=_OP_STATUS,
        props=[_prop('Rule_Id', 'r_local', 'rs_0'), _prop('Parameter_Id_1', 'timeout', 'rs_0')],
    )
    non_rule_comp = common.SystemComponent(
        uuid=_THIRD_COMP_UUID,
        type=common.SystemComponentTypeValidValues.software,
        title='MetadataOnlyApp',
        description='Normal Trestle component with non-rule metadata properties',
        status=_OP_STATUS,
        props=[_prop('implementation-point', 'system', 'meta_0')],
    )
    disjoint_comp = common.SystemComponent(
        uuid='aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee',
        type=common.SystemComponentTypeValidValues.software,
        title='DisjointRuleApp',
        description='Component whose rule is not selected in control_implementation',
        status=_OP_STATUS,
        props=[_prop('Rule_Id', 'unselected_rule', 'rs_x')],
    )
    ext_validator = common.SystemComponent(
        uuid=_VALIDATOR_UUID,
        type=common.SystemComponentTypeValidValues.validation,
        title='ExtValidator',
        description='External validator providing r_ext and fallback r_local check',
        status=_OP_STATUS,
        props=[
            _prop('Rule_Id', 'r_ext', 'v_0'),
            _prop('Rule_Description', 'External rule', 'v_0'),
            _prop('Check_Id', 'c_ext', 'v_0'),
            _prop('Rule_Id', 'r_ext', 'v_0_dup'),
            _prop('Check_Id', 'c_ext', 'v_0_dup'),
            _prop('Check_Description', 'External check desc', 'v_0_dup'),
            _prop('Rule_Id', 'r_local', 'v_1'),
            _prop('Check_Id', 'c_val_fallback', 'v_1'),
            _prop('Check_Description', 'Validator check for components without local check', 'v_1'),
        ],
    )

    control_imp = ControlImplementation(
        description='Scoped parameter overrides',
        set_parameters=[
            common.SetParameter(param_id='timeout', values=['30']),
            common.SetParameter(param_id='max_conn', values=['200']),
            common.SetParameter(param_id='multi_val_ignored', values=['a', 'b']),
        ],
        implemented_requirements=[
            ImplementedRequirement(
                uuid='a1b5b713-52c7-46fb-ab57-ebac7f576b23',
                control_id='CIS-2.1',
                props=[_prop('Rule_Id', 'r_local')],
                set_parameters=[common.SetParameter(param_id='max_conn', values=['500'])],
                by_components=[
                    ByComponent(
                        component_uuid=_SERVICE_COMP_UUID,
                        uuid='126b5dcd-30cc-4521-9aa8-5f9f6781a6c4',
                        description='Envoy A override',
                        set_parameters=[common.SetParameter(param_id='timeout', values=['10'])],
                    )
                ],
                statements=[
                    Statement(
                        statement_id='CIS-2.1_smt',
                        uuid='7ad47329-dc55-4196-a19d-178a8fe7438e',
                        props=[_prop('Rule_Id', 'r_ext')],
                        by_components=[
                            ByComponent(
                                component_uuid=_SECOND_COMP_UUID,
                                uuid='a64681b2-fbcb-46eb-90fd-0d55aa74ac7c',
                                description='Envoy B statement override',
                                set_parameters=[common.SetParameter(param_id='timeout', values=['60'])],
                            )
                        ],
                    )
                ],
            )
        ],
    )

    plan = ssp_to_assessment_plan(
        _minimal_ssp([envoy_a, envoy_b, non_rule_comp, disjoint_comp, ext_validator], control_imp),
        'ssp.json',
        title='   ',
    )
    assert plan.metadata.title == const.REPLACE_ME
    assert plan.assessment_subjects is not None
    subj = plan.assessment_subjects[0]
    assert isinstance(subj, common.AssessmentSubjectSpecific)
    assert [s.subject_uuid for s in subj.include_subjects] == [_SERVICE_COMP_UUID, _SECOND_COMP_UUID]

    assert plan.local_definitions is not None and plan.local_definitions.activities is not None
    assert plan.tasks is not None and plan.tasks[0].associated_activities is not None
    acts_by_uuid = {a.uuid: a for a in plan.local_definitions.activities}
    assert len(acts_by_uuid) == 3

    comp_acts: dict[str, dict[str, common.Activity]] = {}
    for assoc in plan.tasks[0].associated_activities:
        assoc_root = assoc.subjects[0].root
        assert isinstance(assoc_root, common.AssessmentSubjectSpecific)
        comp_uid = assoc_root.include_subjects[0].subject_uuid
        act = acts_by_uuid[assoc.activity_uuid]
        comp_acts.setdefault(comp_uid, {})[act.title or ''] = act

    # Envoy A: r_local uses deduplicated local check c_local, r_ext retains external validator check c_ext!
    act_a_local = comp_acts[_SERVICE_COMP_UUID]['r_local']
    assert act_a_local.steps is not None and [s.title for s in act_a_local.steps] == ['c_local']
    assert [(p.name, p.value) for p in act_a_local.props or ()] == [
        ('method', 'TEST'),
        ('timeout', '10'),
        ('mode_octal', '0600'),
        ('retry_limit', '3'),
        ('with_default_u4', '9'),
        ('max_conn', '500'),
    ]
    act_a_ext = comp_acts[_SERVICE_COMP_UUID]['r_ext']
    assert act_a_ext.steps is not None and [(s.title, s.description) for s in act_a_ext.steps] == [
        ('c_ext', 'External check desc')
    ]

    # Envoy B: did not map r_ext on its component props, gets r_local with validator fallback check & timeout=60!
    assert set(comp_acts[_SECOND_COMP_UUID]) == {'r_local'}
    act_b_local = comp_acts[_SECOND_COMP_UUID]['r_local']
    assert act_b_local.steps is not None and [s.title for s in act_b_local.steps] == ['c_val_fallback']
    assert [(p.name, p.value) for p in act_b_local.props or ()] == [
        ('method', 'TEST'),
        ('timeout', '60'),
        ('mode_octal', '0600'),
        ('retry_limit', '3'),
        ('with_default_u4', '9'),
        ('max_conn', '500'),
    ]


def test_ssp_to_sap_transformer_factory_and_timestamp_restore() -> None:
    """Verify SspToSapTransformer registration and clean TransformerBase._timestamp restoration."""
    fixed_ts = '2026-05-01T12:00:00+00:00'
    prev_base_ts = TransformerBase._timestamp
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(TransformerBase, '_timestamp', None)
        factory = TransformerFactory()
        factory.register_transformer('ssp_to_sap', SspToSapTransformer)
        assert isinstance(factory.get('ssp_to_sap'), SspToSapTransformer)

        mp.setattr(TransformerBase, '_timestamp', None)
        SspToSapTransformer.set_timestamp(fixed_ts)
        transformer = SspToSapTransformer(ssp_import_href='custom-ssp.json', title='Custom Plan')
        plan = transformer.transform(_build_reference_ssp())

    assert '_timestamp' not in SspToSapTransformer.__dict__
    assert TransformerBase._timestamp == prev_base_ts
    assert plan.import_ssp.href == 'custom-ssp.json'
    assert plan.metadata.title == 'Custom Plan'
    assert plan.metadata.last_modified == datetime.datetime.fromisoformat(fixed_ts)


def test_ssp_to_assessment_plan_error_boundaries() -> None:
    """Verify TrestleError on invalid href, newline title, bad NCName param, unmapped controls, or zero activities."""
    base_ssp = _build_reference_ssp()

    with pytest.raises(TrestleError, match='href cannot be empty'):
        ssp_to_assessment_plan(base_ssp, '   ')

    with pytest.raises(TrestleError, match='newline'):
        ssp_to_assessment_plan(base_ssp, 'ssp.json', title='Bad\nPlan')

    only_this_system = _build_reference_ssp()
    only_this_system.system_implementation.components = [
        common.SystemComponent(
            uuid=_THIS_SYSTEM_UUID,
            type=common.SystemComponentTypeValidValues.software,
            title=const.SSP_MAIN_COMP_NAME,
            description='Skipped by main comp title',
            status=_OP_STATUS,
            props=[_prop('Rule_Id', 'ignored', 'rs_0')],
        )
    ]
    with pytest.raises(TrestleError, match='No eligible components'):
        ssp_to_assessment_plan(only_this_system, 'ssp.json')

    no_mapped_controls = _build_reference_ssp()
    no_mapped_controls.control_implementation.implemented_requirements = [
        ImplementedRequirement(uuid='22222222-3333-4444-8555-666666666666', control_id='ex-none')
    ]
    with pytest.raises(TrestleError, match='No applicable controls'):
        ssp_to_assessment_plan(no_mapped_controls, 'ssp.json')

    non_rule_only_ssp = _build_reference_ssp()
    non_rule_only_ssp.system_implementation.components = [
        common.SystemComponent(
            uuid=_SERVICE_COMP_UUID,
            type=common.SystemComponentTypeValidValues.service,
            title='PropOnlyComp',
            description='Has non-rule props only',
            status=_OP_STATUS,
            props=[_prop('env', 'prod', 'group_1')],
        )
    ]
    with pytest.raises(TrestleError, match='No target component assessment activities'):
        ssp_to_assessment_plan(non_rule_only_ssp, 'ssp.json')

    bad_ncname_ssp = _build_reference_ssp()
    bad_ncname_ssp.system_implementation.components = [
        common.SystemComponent(
            uuid=_SERVICE_COMP_UUID,
            type=common.SystemComponentTypeValidValues.service,
            title='BadParamComp',
            description='Component with non-NCName Parameter_Id',
            status=_OP_STATUS,
            props=[
                _prop('Rule_Id', 'rule-1', 'rs_0'),
                _prop('Parameter_Id', '123:invalid-ncname', 'rs_0'),
                _prop('Parameter_Value_Default', 'val', 'rs_0'),
            ],
        )
    ]
    with pytest.raises(TrestleError, match='Invalid parameter property'):
        ssp_to_assessment_plan(bad_ncname_ssp, 'ssp.json')


def test_empty_ssp_full_param_tier_precedence_and_shared_check() -> None:
    """Cover empty SSP collections, same-param 4-tier precedence, and multi-component shared check."""
    empty_comps_ssp = _build_reference_ssp()
    empty_comps_ssp.system_implementation.components.clear()
    with pytest.raises(TrestleError, match='No eligible components'):
        ssp_to_assessment_plan(empty_comps_ssp, 'ssp.json')

    empty_reqs_ssp = _build_reference_ssp()
    empty_reqs_ssp.control_implementation.implemented_requirements.clear()
    with pytest.raises(TrestleError, match='No applicable controls'):
        ssp_to_assessment_plan(empty_reqs_ssp, 'ssp.json')

    validator_only_ssp = _build_reference_ssp()
    validator_only_ssp.system_implementation.components = [
        c for c in validator_only_ssp.system_implementation.components if c.uuid == _VALIDATOR_UUID
    ]
    with pytest.raises(TrestleError, match='No target component assessment activities'):
        ssp_to_assessment_plan(validator_only_ssp, 'ssp.json')

    shared_rule_props = [
        _prop('Rule_Id', 'r_shared', 'rs_0'),
        _prop('Check_Id', 'c_shared', 'rs_0'),
        _prop('Parameter_Id', 'p_tier', 'rs_0'),
        _prop('Parameter_Value_Default', 'default_val', 'rs_0'),
    ]
    comp_stmt = common.SystemComponent(
        uuid=_SERVICE_COMP_UUID,
        type=common.SystemComponentTypeValidValues.service,
        title='CompStmtOverride',
        description='Overrides p_tier at statement by-component level',
        status=_OP_STATUS,
        props=shared_rule_props,
    )
    comp_req_by = common.SystemComponent(
        uuid=_SECOND_COMP_UUID,
        type=common.SystemComponentTypeValidValues.service,
        title='CompReqByOverride',
        description='Overrides p_tier at requirement by-component level',
        status=_OP_STATUS,
        props=shared_rule_props,
    )
    comp_req_inherit = common.SystemComponent(
        uuid=_THIRD_COMP_UUID,
        type=common.SystemComponentTypeValidValues.service,
        title='CompReqInherit',
        description='Inherits p_tier from implemented-requirement over control-implementation',
        status=_OP_STATUS,
        props=shared_rule_props,
    )
    control_imp = ControlImplementation(
        description='Four-tier precedence on p_tier and shared c_shared check across components',
        set_parameters=[common.SetParameter(param_id='p_tier', values=['ctrl_val'])],
        implemented_requirements=[
            ImplementedRequirement(
                uuid='11111111-2222-4333-8444-555555555555',
                control_id='ac-2',
                set_parameters=[common.SetParameter(param_id='p_tier', values=['req_val'])],
                by_components=[
                    ByComponent(
                        component_uuid=_SERVICE_COMP_UUID,
                        uuid='22222222-3333-4444-8555-666666666666',
                        description='Req-level by-component for comp_stmt (overridden by statement)',
                        props=[_prop('Rule_Id', 'r_shared')],
                        set_parameters=[common.SetParameter(param_id='p_tier', values=['req_by_comp_a'])],
                    ),
                    ByComponent(
                        component_uuid=_SECOND_COMP_UUID,
                        uuid='33333333-4444-4555-8666-777777777777',
                        description='Req-level by-component for comp_req_by',
                        props=[_prop('Rule_Id', 'r_shared')],
                        set_parameters=[common.SetParameter(param_id='p_tier', values=['req_by_comp_b'])],
                    ),
                    ByComponent(
                        component_uuid=_THIRD_COMP_UUID,
                        uuid='44444444-5555-4666-8777-888888888888',
                        description='Req-level by-component without set_parameters inherits req_val',
                        props=[_prop('Rule_Id', 'r_shared')],
                    ),
                ],
                statements=[
                    Statement(
                        statement_id='ac-2_smt.a',
                        uuid='55555555-6666-4777-8888-999999999999',
                        by_components=[
                            ByComponent(
                                component_uuid=_SERVICE_COMP_UUID,
                                uuid='66666666-7777-4888-8999-aaaaaaaaaaaa',
                                description='Statement by-component wins over req by-component',
                                set_parameters=[common.SetParameter(param_id='p_tier', values=['stmt_by_comp_a'])],
                            )
                        ],
                    )
                ],
            )
        ],
    )
    plan = ssp_to_assessment_plan(_minimal_ssp([comp_stmt, comp_req_by, comp_req_inherit], control_imp), 'ssp.json')
    assert plan.local_definitions is not None and plan.local_definitions.activities is not None
    assert plan.tasks is not None and plan.tasks[0].associated_activities is not None
    acts_by_uuid = {a.uuid: a for a in plan.local_definitions.activities}
    assert len(acts_by_uuid) == 3

    tier_by_comp: dict[str, str] = {}
    for assoc in plan.tasks[0].associated_activities:
        subj_root = assoc.subjects[0].root
        assert isinstance(subj_root, common.AssessmentSubjectSpecific)
        comp_uid = subj_root.include_subjects[0].subject_uuid
        act = acts_by_uuid[assoc.activity_uuid]
        assert act.steps is not None and [s.title for s in act.steps] == ['c_shared']
        params = {prop.name: prop.value for prop in act.props or () if prop.name == 'p_tier'}
        tier_by_comp[comp_uid] = params['p_tier']

    assert tier_by_comp == {
        _SERVICE_COMP_UUID: 'stmt_by_comp_a',
        _SECOND_COMP_UUID: 'req_by_comp_b',
        _THIRD_COMP_UUID: 'req_val',
    }


def test_rule_scoped_parameter_isolation_and_explicit_blank_override() -> None:
    """Keep set-parameters isolated per rule and honor explicit empty overrides over lower tiers."""
    comp = common.SystemComponent(
        uuid=_SERVICE_COMP_UUID,
        type=common.SystemComponentTypeValidValues.service,
        title='MultiRuleService',
        description='Implements two rules sharing parameter names across separate requirements',
        status=_OP_STATUS,
        props=[
            _prop('Rule_Id', 'rule_alpha', 'rs_a'),
            _prop('Check_Id', 'chk_alpha', 'rs_a'),
            _prop('Parameter_Id', 'p_req', 'rs_a'),
            _prop('Parameter_Value_Default', 'alpha_req_default', 'rs_a'),
            _prop('Parameter_Id_1', 'p_comp', 'rs_a'),
            _prop('Parameter_Value_Default_1', 'alpha_comp_default', 'rs_a'),
            _prop('Parameter_Id_2', 'p_clear', 'rs_a'),
            _prop('Parameter_Value_Default_2', 'alpha_clear_default', 'rs_a'),
            _prop('Rule_Id', 'rule_beta', 'rs_b'),
            _prop('Check_Id', 'chk_beta', 'rs_b'),
            _prop('Parameter_Id', 'p_req', 'rs_b'),
            _prop('Parameter_Value_Default', 'beta_req_default', 'rs_b'),
            _prop('Parameter_Id_1', 'p_comp', 'rs_b'),
            _prop('Parameter_Value_Default_1', 'beta_comp_default', 'rs_b'),
            _prop('Parameter_Id_2', 'p_clear', 'rs_b'),
            _prop('Parameter_Value_Default_2', 'beta_clear_default', 'rs_b'),
        ],
    )
    control_imp = ControlImplementation(
        description='Separate requirements mapping rule_alpha and rule_beta on the same component',
        set_parameters=[common.SetParameter(param_id='p_clear', values=['global_clear_val'])],
        implemented_requirements=[
            ImplementedRequirement(
                uuid='77777777-8888-4999-8aaa-bbbbbbbbbbbb',
                control_id='ac-2',
                set_parameters=[common.SetParameter(param_id='p_req', values=['ac2_req_override'])],
                by_components=[
                    ByComponent(
                        component_uuid=_SERVICE_COMP_UUID,
                        uuid='88888888-9999-4aaa-8bbb-cccccccccccc',
                        description='Overrides p_comp and explicitly clears p_clear only for rule_alpha',
                        props=[_prop('Rule_Id', 'rule_alpha')],
                        set_parameters=[
                            common.SetParameter(param_id='p_comp', values=['ac2_comp_override']),
                            common.SetParameter.model_construct(param_id='p_clear', values=['   ']),
                        ],
                    )
                ],
            ),
            ImplementedRequirement(
                uuid='99999999-aaaa-4bbb-8ccc-dddddddddddd',
                control_id='au-2',
                by_components=[
                    ByComponent(
                        component_uuid=_SERVICE_COMP_UUID,
                        uuid='aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee',
                        description='Maps rule_beta without overrides so rule_alpha values must not bleed',
                        props=[_prop('Rule_Id', 'rule_beta')],
                    )
                ],
            ),
        ],
    )
    plan = ssp_to_assessment_plan(_minimal_ssp([comp], control_imp), 'ssp.json')
    assert plan.local_definitions is not None and plan.local_definitions.activities is not None
    params_by_rule = {
        act.title: {p.name: p.value for p in act.props or () if p.class_ == 'test-parameter'}
        for act in plan.local_definitions.activities
    }
    assert params_by_rule == {
        'rule_alpha': {'p_req': 'ac2_req_override', 'p_comp': 'ac2_comp_override'},
        'rule_beta': {'p_req': 'beta_req_default', 'p_comp': 'beta_comp_default', 'p_clear': 'global_clear_val'},
    }
