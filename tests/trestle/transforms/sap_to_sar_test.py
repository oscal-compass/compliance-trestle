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
"""Tests for Assessment Plan to Assessment Results transformation."""

from __future__ import annotations

import datetime
import pathlib
from argparse import Namespace
from typing import Any

import pytest
from pydantic import AnyUrl

import trestle.common.const as const
from trestle.common.err import TrestleError
from trestle.core.validator_factory import validator_factory
from trestle.oscal.assessment_plan import AssessmentPlan
from trestle.oscal.assessment_results import AssessmentResults, Model
from trestle.oscal.common import (
    Activity,
    AssessmentSubject,
    AssessmentSubjectAll,
    AssessmentSubjectSpecific,
    AssociatedActivity,
    ControlObjectiveSelections,
    ControlObjectiveSelectionsAll,
    ControlSelections,
    ControlSelectionsAll,
    IncludeAll,
    Methods,
    Observation,
    Origin,
    OriginActor,
    OriginActorValidValues,
    Property,
    SelectControlById,
    SelectObjectiveById,
    SelectSubjectById,
    Status,
    Step,
    SubjectReference,
    SubjectReferenceValidValues,
    SystemComponent,
    SystemComponentOperationalStateValidValues,
    SystemComponentTypeValidValues,
    TokenDatatype,
)
from trestle.transforms.sap_to_sar import (
    ASSESSMENT_CHECK_ID_PROP,
    ASSESSMENT_RULE_ID_PROP,
    WAIVED_RULES_PROP,
    SapToSarTransformer,
    assessment_plan_to_assessment_results,
)
from trestle.transforms.transformer_factory import TransformerBase, TransformerFactory

TRESTLE_NS = AnyUrl(const.TRESTLE_GENERIC_NS)
TRESTLE_CD_NS = AnyUrl(f'{const.TRESTLE_GENERIC_NS}/cd')
VALIDATOR_UUID = '701c70f1-482b-42b0-a419-9870158cd9e2'
VALIDATOR_2_UUID = '811c70f1-482b-42b0-a419-9870158cd9e2'
PLATFORM_UUID = '9b16ad9b-0289-4999-83be-f1dcf5bf16ec'
SUBJECT_COMP_UUID = '4e19131e-b361-4f0e-8262-02bf4456202e'
SUBJECT_COMP_2_UUID = 'c8106bc8-5174-4e86-91a4-52f2fe0ed027'
PARTY_UUID = 'a95533ab-9427-4abe-820f-0b571bacfe6d'
ACT_1_UUID = 'a0d9f3fd-eec7-4cb2-9627-1dbfef82d69a'
ACT_2_UUID = 'eab9e38a-1192-4b52-b0e1-5f21259864ff'
STEP_1_UUID = 'f400ad11-4fe0-44e5-a6a7-072fe504ad6e'
STEP_2_UUID = '3d879f40-7c4d-4d6f-9c2a-7e78a944a72f'
TASK_UUID = '0733aaa9-9743-4971-967c-bbd951bb9026'
PLAN_UUID = '4b3c30b3-bba9-43b1-ab49-73431fd09661'
OBS_1_UUID = '11111111-2222-4333-8444-555555555555'
OBS_2_UUID = '22222222-3333-4444-8555-666666666666'
INV_UUID = '33333333-4444-4555-8666-777777777777'
NOW = datetime.datetime(2026, 3, 15, 10, 30, 0, tzinfo=datetime.UTC)


def _make_plan() -> AssessmentPlan:
    """Build an OSCAL 1.2.1 AssessmentPlan mirroring oscal-sdk-go testdata/test-ap.json."""
    raw: dict[str, Any] = {
        'uuid': PLAN_UUID,
        'metadata': {
            'title': 'REPLACE_ME',
            'last-modified': '2025-03-03T18:45:12-05:00',
            'version': '0.1.0',
            'oscal-version': '1.2.1',
        },
        'import-ssp': {'href': 'trestle://system-security-plans/test-ssp/system-security-plan.json'},
        'reviewed-controls': {
            'control-selections': [{'include-controls': [{'control-id': 'ex-1'}, {'control-id': 'ex-2'}]}]
        },
        'assessment-subjects': [
            {'type': 'component', 'include-subjects': [{'subject-uuid': SUBJECT_COMP_UUID, 'type': 'component'}]}
        ],
        'assessment-assets': {
            'components': [
                {
                    'uuid': VALIDATOR_UUID,
                    'type': 'validation',
                    'title': 'Validator',
                    'description': 'An example validation component',
                    'status': {'state': 'operational'},
                    'props': [
                        {'name': 'Rule_Id', 'ns': str(TRESTLE_CD_NS), 'value': 'rule-1', 'remarks': 'rule_set_00'},
                        {'name': 'Check_Id', 'ns': str(TRESTLE_CD_NS), 'value': 'check-1', 'remarks': 'rule_set_00'},
                    ],
                }
            ],
            'assessment-platforms': [
                {'uuid': PLATFORM_UUID, 'title': 'REPLACE_ME', 'uses-components': [{'component-uuid': VALIDATOR_UUID}]}
            ],
        },
        'local-definitions': {
            'activities': [
                {
                    'uuid': ACT_1_UUID,
                    'title': 'rule-1',
                    'description': 'Rule 1 description',
                    'props': [
                        {'name': 'method', 'value': 'TEST'},
                        {
                            'name': 'param-1',
                            'class': 'test-parameter',
                            'ns': const.TRESTLE_GENERIC_NS,
                            'value': 'default-val',
                        },
                    ],
                    'related-controls': {
                        'control-selections': [{'include-controls': [{'control-id': 'ex-2'}, {'control-id': 'ex-1'}]}]
                    },
                    'steps': [{'uuid': STEP_1_UUID, 'title': 'check-1', 'description': 'Check 1 Description'}],
                },
                {
                    'uuid': ACT_2_UUID,
                    'title': 'rule-2',
                    'description': 'Rule 2 description',
                    'props': [{'name': 'method', 'value': 'TEST'}],
                    'related-controls': {'control-selections': [{'include-controls': [{'control-id': 'ex-1'}]}]},
                },
            ]
        },
        'tasks': [
            {
                'uuid': TASK_UUID,
                'type': 'action',
                'title': 'Automated Assessment',
                'description': 'Evaluation of defined rules for applicable comps.',
                'subjects': [
                    {
                        'type': 'component',
                        'include-subjects': [{'subject-uuid': SUBJECT_COMP_UUID, 'type': 'component'}],
                    }
                ],
                'associated-activities': [
                    {
                        'activity-uuid': ACT_1_UUID,
                        'subjects': [
                            {
                                'type': 'component',
                                'include-subjects': [{'subject-uuid': SUBJECT_COMP_UUID, 'type': 'component'}],
                            }
                        ],
                    },
                    {
                        'activity-uuid': ACT_2_UUID,
                        'subjects': [
                            {
                                'type': 'component',
                                'include-subjects': [{'subject-uuid': SUBJECT_COMP_UUID, 'type': 'component'}],
                            }
                        ],
                    },
                ],
            }
        ],
    }
    return AssessmentPlan.model_validate(raw)


def _comp_subject(comp_uuid: str) -> AssessmentSubject:
    """Build a component AssessmentSubject selector."""
    return AssessmentSubject(
        root=AssessmentSubjectSpecific(
            type='component',
            include_subjects=[SelectSubjectById(subject_uuid=comp_uuid, type=TokenDatatype(root='component'))],
        )
    )


def test_defaults_and_go_results_parity(tmp_path: pathlib.Path) -> None:
    """Default and observation-matched transforms mirror oscal-sdk-go results_test.go field-for-field."""
    plan = _make_plan()
    plan_before = plan.model_dump(mode='json')

    sar = assessment_plan_to_assessment_results(plan, 'importPath')

    assert plan.model_dump(mode='json') == plan_before
    assert sar.import_ap.href == 'importPath'
    assert sar.metadata.title == const.REPLACE_ME
    assert len(sar.results) == 1

    result = sar.results[0]
    assert result.title == 'Result For Task "Automated Assessment"'
    assert result.description == 'OSCAL Assessment Result For Task "Automated Assessment"'
    assert len(result.reviewed_controls.control_selections) == 2
    assert result.findings is None
    assert result.local_definitions is None
    assert result.assessment_log is None

    assert result.observations is not None
    assert len(result.observations) == 1
    obs = result.observations[0]
    assert obs.title == 'check-1'
    props_by_name = {p.name: p.value for p in obs.props or ()}
    assert props_by_name[ASSESSMENT_RULE_ID_PROP] == 'rule-1'
    assert props_by_name[ASSESSMENT_CHECK_ID_PROP] == 'check-1'

    assert obs.origins is not None and len(obs.origins) == 1
    origin = obs.origins[0]
    assert len(origin.actors) == 1
    assert origin.actors[0].actor_uuid == VALIDATOR_UUID
    assert origin.actors[0].type == OriginActorValidValues.tool
    assert origin.related_tasks is not None and len(origin.related_tasks) == 1
    assert origin.related_tasks[0].task_uuid == TASK_UUID

    unmatched = Observation(
        uuid=OBS_2_UUID,
        title='check-2',
        description='Unmatched check creates default check-1 observation',
        methods=[Methods.TEST],
        collected=NOW,
        props=[Property(name=ASSESSMENT_RULE_ID_PROP, value='rule-1', ns=TRESTLE_NS)],
    )
    sar_unmatched = assessment_plan_to_assessment_results(plan, 'importPath', observations=[unmatched])
    assert sar_unmatched.results[0].findings is None
    assert sar_unmatched.results[0].assessment_log is None
    assert sar_unmatched.results[0].local_definitions is None
    assert sar_unmatched.results[0].observations is not None
    assert len(sar_unmatched.results[0].observations) == 1
    assert sar_unmatched.results[0].observations[0].title == 'check-1'
    assert sar_unmatched.results[0].observations[0].uuid != OBS_2_UUID

    sar_file = tmp_path / 'assessment-results.json'
    sar.oscal_write(sar_file)
    assert AssessmentResults.oscal_read(sar_file) == sar
    wrapped = Model(assessment_results=sar)
    assert Model.model_validate_json(wrapped.model_dump_json(by_alias=True, exclude_none=True)) == wrapped


def test_actor_priority_origin_preservation_and_waived_immutability() -> None:
    """Matches check_id before title for actor lookup, preserves caller origins, and never mutates caller inputs."""
    plan = _make_plan()
    assert plan.assessment_assets is not None and plan.assessment_assets.components is not None
    plan.assessment_assets.components.append(
        SystemComponent(
            uuid=VALIDATOR_2_UUID,
            type=SystemComponentTypeValidValues.validation,
            title='Validator2',
            description='Second validator owning check-2',
            status=Status(state=SystemComponentOperationalStateValidValues.operational),
            props=[Property(name='Check_Id', value='check-2', ns=TRESTLE_CD_NS)],
        )
    )

    caller_obs = Observation(
        uuid=OBS_1_UUID,
        title='check-2',
        description='Matched to check-1 via assessment-check-id despite title=check-2',
        methods=['EXAMINE', 'TEST'],
        collected=NOW,
        props=[
            Property(
                name=ASSESSMENT_CHECK_ID_PROP,
                value='check-2',
                ns=AnyUrl(f'https://evil.example/?ref={const.TRESTLE_GENERIC_NS}'),
            ),
            Property(name=ASSESSMENT_CHECK_ID_PROP, value='check-1', ns=TRESTLE_NS),
        ],
        origins=[
            Origin(actors=[OriginActor(type=OriginActorValidValues.party, actor_uuid=PARTY_UUID)]),
            Origin(actors=[OriginActor(type=OriginActorValidValues.party, actor_uuid=SUBJECT_COMP_2_UUID)]),
        ],
        subjects=[
            SubjectReference(
                subject_uuid=SUBJECT_COMP_UUID,
                type=SubjectReferenceValidValues.component,
                props=[Property(name='result', value='pass', ns=TRESTLE_NS)],
            ),
            SubjectReference(
                subject_uuid=INV_UUID,
                type=SubjectReferenceValidValues.inventory_item,
                props=[Property(name=WAIVED_RULES_PROP, value='true', ns=TRESTLE_NS)],
            ),
        ],
    )
    snapshot = caller_obs.model_dump(mode='json')

    assert plan.local_definitions is not None and plan.local_definitions.activities is not None
    assert plan.local_definitions.activities[0].props is not None
    plan.local_definitions.activities[0].props.extend(
        [Property(name='method', value='INTERVIEW'), Property(name=WAIVED_RULES_PROP, value='true', ns=TRESTLE_NS)]
    )

    sar = assessment_plan_to_assessment_results(plan, 'ap.json', observations=[caller_obs], title='  Custom SAR  ')

    assert caller_obs.model_dump(mode='json') == snapshot
    assert sar.metadata.title == 'Custom SAR'
    assert sar.results[0].findings is None
    assert sar.results[0].observations is not None
    out_obs = sar.results[0].observations[0]
    assert out_obs.uuid == OBS_1_UUID
    assert out_obs.methods == ['EXAMINE', 'TEST', 'INTERVIEW']
    assert out_obs.origins is not None and len(out_obs.origins) == 2
    assert [a.actor_uuid for a in out_obs.origins[0].actors] == [PARTY_UUID, VALIDATOR_UUID]
    assert out_obs.origins[0].related_tasks is not None and len(out_obs.origins[0].related_tasks) == 1
    assert out_obs.origins[1].related_tasks is None
    assert out_obs.subjects is not None
    for subj in out_obs.subjects:
        assert [p.value for p in subj.props or () if p.name == WAIVED_RULES_PROP] == ['true']


def test_multi_component_shared_rule_no_cartesian_explosion() -> None:
    """Multi-component shared checks filter by subject_uuid, preserve per-activity selections, and reuse global obs."""
    plan = _make_plan()
    assert plan.local_definitions is not None and plan.local_definitions.activities is not None
    assert plan.tasks is not None

    act_comp2 = Activity(
        uuid=ACT_2_UUID,
        title='rule-1',
        description='Rule 1 on second component',
        props=[Property(name='method', value='TEST')],
        related_controls=plan.local_definitions.activities[0].related_controls.model_copy(deep=True)
        if plan.local_definitions.activities[0].related_controls
        else None,
        steps=[Step(uuid=STEP_2_UUID, title='check-1', description='Check 1 Description')],
    )
    plan.local_definitions.activities = [plan.local_definitions.activities[0], act_comp2]
    plan.tasks[0].associated_activities = [
        AssociatedActivity(activity_uuid=ACT_1_UUID, subjects=[_comp_subject(SUBJECT_COMP_UUID)]),
        AssociatedActivity(activity_uuid=ACT_2_UUID, subjects=[_comp_subject(SUBJECT_COMP_2_UUID)]),
    ]

    obs_comp1 = Observation(
        uuid=OBS_1_UUID,
        title='check-1',
        description='Comp 1 pass',
        methods=[Methods.TEST],
        collected=NOW,
        props=[Property(name=ASSESSMENT_CHECK_ID_PROP, value='check-1', ns=TRESTLE_NS)],
        subjects=[SubjectReference(subject_uuid=SUBJECT_COMP_UUID, type=SubjectReferenceValidValues.component)],
    )
    obs_comp2 = Observation(
        uuid=OBS_2_UUID,
        title='check-1',
        description='Comp 2 title fallback match',
        methods=[Methods.TEST],
        collected=NOW,
        subjects=[SubjectReference(subject_uuid=SUBJECT_COMP_2_UUID, type=SubjectReferenceValidValues.component)],
    )

    sar_scoped = assessment_plan_to_assessment_results(plan, 'ap.json', observations=[obs_comp1, obs_comp2])
    scoped_obs = sar_scoped.results[0].observations
    assert scoped_obs is not None and len(scoped_obs) == 2
    assert [o.uuid for o in scoped_obs] == [OBS_1_UUID, OBS_2_UUID]
    for expected_comp, emitted in zip([SUBJECT_COMP_UUID, SUBJECT_COMP_2_UUID], scoped_obs, strict=True):
        assert emitted.origins is not None and emitted.origins[0].related_tasks is not None
        assert len(emitted.origins[0].related_tasks) == 1
        rt_subj = emitted.origins[0].related_tasks[0].subjects
        assert rt_subj is not None and isinstance(rt_subj[0].root, AssessmentSubjectSpecific)
        assert [s.subject_uuid for s in rt_subj[0].root.include_subjects] == [expected_comp]

    global_obs = Observation(
        uuid=OBS_1_UUID,
        title='check-1',
        description='Cluster-wide global observation without subjects',
        methods=[Methods.TEST],
        collected=NOW,
        origins=[
            Origin(actors=[OriginActor(type=OriginActorValidValues.party, actor_uuid=PARTY_UUID)]),
            Origin(actors=[OriginActor(type=OriginActorValidValues.tool, actor_uuid=VALIDATOR_UUID)]),
        ],
    )
    sar_global = assessment_plan_to_assessment_results(plan, 'ap.json', observations=[global_obs])
    g_obs = sar_global.results[0].observations
    assert g_obs is not None and len(g_obs) == 1
    assert g_obs[0].uuid == OBS_1_UUID
    assert g_obs[0].origins is not None and len(g_obs[0].origins) == 2
    assert g_obs[0].origins[0].related_tasks is None
    assert g_obs[0].origins[1].related_tasks is not None
    assert len(g_obs[0].origins[1].related_tasks) == 2
    assert len(sar_global.results[0].reviewed_controls.control_selections) == 2

    sar_default = assessment_plan_to_assessment_results(plan, 'ap.json')
    d_obs = sar_default.results[0].observations
    assert d_obs is not None and len(d_obs) == 1
    assert d_obs[0].origins is not None and d_obs[0].origins[0].related_tasks is not None
    assert len(d_obs[0].origins[0].related_tasks) == 2


def test_unclaimed_check_leaves_origins_none_and_copies_objectives() -> None:
    """Leaves origins None when no validation component claims Check_Id (ignoring dummy platform) and copies objectives."""
    plan = _make_plan()
    assert plan.local_definitions is not None and plan.local_definitions.activities is not None

    act1, act2 = plan.local_definitions.activities[0], plan.local_definitions.activities[1]
    act1.title = '  rule-1  '
    assert act1.steps is not None
    act1.steps[0].title = '  check-1  '
    act1.steps[0].description = ''
    act1.props = None
    assert act1.related_controls is not None
    first_sel = act1.related_controls.control_selections[0]
    assert isinstance(first_sel, ControlSelections)
    first_sel.include_controls = [SelectControlById(control_id='ex-1', statement_ids=['ex-1_smt.a'])]
    act1.related_controls.control_selections.append(ControlSelectionsAll(include_all=IncludeAll()))
    obj_sel = ControlObjectiveSelections(include_objectives=[SelectObjectiveById(objective_id='ex-1_obj')])
    act1.related_controls.control_objective_selections = [
        obj_sel,
        ControlObjectiveSelectionsAll(include_all=IncludeAll()),
    ]

    act2.title = '   '
    act2.steps = [Step(uuid=STEP_2_UUID, title='   ', description='Unclaimed validator step')]

    assert plan.tasks is not None and plan.tasks[0].associated_activities is not None
    plan.tasks[0].associated_activities.append(
        AssociatedActivity(
            activity_uuid='99999999-8888-4777-8666-555555555555',
            subjects=[AssessmentSubject(root=AssessmentSubjectAll(include_all=IncludeAll()))],
        )
    )
    plan.tasks[0].associated_activities[0].subjects = [
        AssessmentSubject(root=AssessmentSubjectAll(include_all=IncludeAll()))
    ]

    sar = assessment_plan_to_assessment_results(plan, '  ap.json  ', title='   ')
    assert sar.metadata.title == const.REPLACE_ME
    assert sar.import_ap.href == 'ap.json'
    result = sar.results[0]
    assert result.reviewed_controls.control_objective_selections is not None
    assert len(result.reviewed_controls.control_objective_selections) == 2
    assert result.local_definitions is None
    assert result.assessment_log is None
    assert result.observations is not None and len(result.observations) == 2

    obs1, obs2 = result.observations[0], result.observations[1]
    assert obs1.title == 'check-1'
    assert obs1.description == 'check-1'
    assert obs1.methods == [Methods.TEST.value]
    assert obs1.origins is not None
    assert obs1.origins[0].actors[0].actor_uuid == VALIDATOR_UUID
    assert obs1.origins[0].actors[0].type == OriginActorValidValues.tool

    assert obs2.title == STEP_2_UUID
    assert obs2.props is not None
    assert {p.name: p.value for p in obs2.props}[ASSESSMENT_RULE_ID_PROP] == ACT_2_UUID
    assert obs2.origins is None


def test_boundary_errors_no_actor_origins_and_transformer_timestamp_restore() -> None:
    """Validates href/title/tasks errors, no-actor origins, duplicate related_task guard, and TransformerBase restore."""
    base_plan = _make_plan()

    with pytest.raises(TrestleError, match='href cannot be empty'):
        assessment_plan_to_assessment_results(base_plan, '   ')

    with pytest.raises(TrestleError, match='newline'):
        assessment_plan_to_assessment_results(base_plan, 'ap.json', title='Bad\nTitle')

    empty_plan = _make_plan()
    empty_plan.tasks = None
    with pytest.raises(TrestleError, match='assessment plan tasks cannot be empty'):
        assessment_plan_to_assessment_results(empty_plan, 'importPath')

    no_ld_plan = _make_plan()
    no_ld_plan.local_definitions = None
    no_ld_plan.assessment_assets = None
    sar_no_ld = assessment_plan_to_assessment_results(no_ld_plan, 'importPath')
    assert sar_no_ld.results[0].observations is None
    assert sar_no_ld.results[0].local_definitions is None
    assert sar_no_ld.results[0].assessment_log is None
    assert sar_no_ld.results[0].reviewed_controls == no_ld_plan.reviewed_controls

    plan = _make_plan()
    plan.assessment_assets = None
    assert plan.local_definitions is not None and plan.local_definitions.activities is not None
    plan.local_definitions.activities[0].related_controls = None
    assert plan.tasks is not None and plan.tasks[0].associated_activities is not None
    plan.tasks[0].associated_activities = [
        plan.tasks[0].associated_activities[0],
        plan.tasks[0].associated_activities[0].model_copy(deep=True),
    ]

    caller_with_origins = Observation(
        uuid=OBS_1_UUID,
        title='check-1',
        description='Caller observation with two origins when no actors exist in plan',
        methods=[Methods.TEST],
        collected=NOW,
        origins=[
            Origin(actors=[OriginActor(type=OriginActorValidValues.party, actor_uuid=PARTY_UUID)]),
            Origin(actors=[OriginActor(type=OriginActorValidValues.party, actor_uuid=SUBJECT_COMP_2_UUID)]),
        ],
    )
    sar_existing_origins = assessment_plan_to_assessment_results(plan, 'ap.json', observations=[caller_with_origins])
    assert sar_existing_origins.results[0].observations is not None
    assert len(sar_existing_origins.results[0].observations) == 1
    existing_orig = sar_existing_origins.results[0].observations[0].origins
    assert existing_orig is not None and len(existing_orig) == 2
    assert existing_orig[0].related_tasks is not None and len(existing_orig[0].related_tasks) == 1

    fixed_ts = '2026-04-01T08:00:00+00:00'
    prev_base_ts = TransformerBase._timestamp
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(TransformerBase, '_timestamp', None)
        factory = TransformerFactory()
        factory.register_transformer('sap_to_sar', SapToSarTransformer)
        assert isinstance(factory.get('sap_to_sar'), SapToSarTransformer)

        mp.setattr(TransformerBase, '_timestamp', None)
        SapToSarTransformer.set_timestamp(fixed_ts)
        transformer = SapToSarTransformer(ap_import_href='ap.json', title='Factory SAR')
        sar = transformer.transform(plan)

    assert '_timestamp' not in SapToSarTransformer.__dict__
    assert TransformerBase._timestamp == prev_base_ts
    assert sar.import_ap.href == 'ap.json'
    assert sar.metadata.title == 'Factory SAR'
    assert sar.metadata.last_modified == datetime.datetime.fromisoformat(fixed_ts)
    assert sar.results[0].observations is not None and len(sar.results[0].observations) == 1
    assert sar.results[0].observations[0].origins is None
    assert sar.results[0].local_definitions is None
    assert sar.results[0].assessment_log is None


def test_multi_task_shared_observation_passes_all_validator() -> None:
    """Two tasks matching the same caller observation mint a unique UUID on task 2 so trestle validate passes."""
    plan = _make_plan()
    assert plan.tasks is not None
    second_task = plan.tasks[0].model_copy(deep=True)
    second_task.uuid = '99999999-7777-4666-8555-444444444444'
    second_task.title = 'Follow-up Assessment'
    plan.tasks.append(second_task)

    shared_obs = Observation(
        uuid=OBS_1_UUID,
        title='check-1',
        description='Shared observation matched by two distinct tasks',
        methods=[Methods.TEST],
        collected=NOW,
        props=[Property(name=ASSESSMENT_CHECK_ID_PROP, value='check-1', ns=TRESTLE_NS)],
    )
    sar = assessment_plan_to_assessment_results(plan, 'ap.json', observations=[shared_obs])
    assert len(sar.results) == 2
    assert sar.results[0].observations is not None and sar.results[1].observations is not None
    assert sar.results[0].observations[0].uuid == OBS_1_UUID
    assert sar.results[1].observations[0].uuid != OBS_1_UUID
    all_validator = validator_factory.get(Namespace(mode='all'))
    assert all_validator.model_is_valid(sar, quiet=True, trestle_root=None)


def test_competing_check_id_prop_vs_title_observation_priority() -> None:
    """When two candidate observations compete, assessment-check-id property beats title fallback."""
    plan = _make_plan()
    assert plan.local_definitions is not None and plan.local_definitions.activities is not None
    plan.local_definitions.activities[0].steps = [
        Step(uuid=STEP_1_UUID, title='check-1', description='Single check-1 step')
    ]
    obs_by_title = Observation(
        uuid=OBS_2_UUID,
        title='check-1',
        description='Fallback candidate matching only by title (placed first in input list)',
        methods=[Methods.EXAMINE],
        collected=NOW,
    )
    obs_by_prop = Observation(
        uuid=OBS_1_UUID,
        title='human-readable-observation-title',
        description='Authoritative candidate matching via assessment-check-id property',
        methods=[Methods.INTERVIEW],
        collected=NOW,
        props=[Property(name=ASSESSMENT_CHECK_ID_PROP, value='check-1', ns=TRESTLE_NS)],
    )
    sar = assessment_plan_to_assessment_results(plan, 'ap.json', observations=[obs_by_title, obs_by_prop])
    assert sar.results[0].observations is not None
    assert [o.uuid for o in sar.results[0].observations] == [OBS_1_UUID]
    assert sar.results[0].observations[0].title == 'human-readable-observation-title'
