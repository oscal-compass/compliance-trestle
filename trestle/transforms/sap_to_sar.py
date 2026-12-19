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
"""Transform an OSCAL Assessment Plan into OSCAL Assessment Results."""

from __future__ import annotations

import datetime
import uuid
from collections.abc import Sequence
from enum import Enum

from pydantic import AnyUrl

import trestle.common.const as const
import trestle.oscal.assessment_results as ar
import trestle.oscal.common as common
from trestle.common.err import TrestleError
from trestle.common.list_utils import as_list, none_if_empty
from trestle.oscal import OSCAL_VERSION
from trestle.oscal.assessment_plan import AssessmentPlan
from trestle.transforms.transformer_factory import TransformerBase

__all__ = ['SapToSarTransformer', 'assessment_plan_to_assessment_results']

ASSESSMENT_RULE_ID_PROP = 'assessment-rule-id'
ASSESSMENT_CHECK_ID_PROP = 'assessment-check-id'
WAIVED_RULES_PROP = 'waived'
_TRESTLE_NS = AnyUrl(const.TRESTLE_GENERIC_NS)


def _resolve_title(title: str | None) -> str:
    """Validate and normalize assessment results metadata title."""
    if title is not None and ('\n' in title or '\r' in title):
        raise TrestleError('Metadata title cannot contain newline characters.')
    return title.strip() if title and title.strip() else const.REPLACE_ME


def _find_props(
    props: Sequence[common.Property] | None, name: str, namespace: str = const.TRESTLE_GENERIC_NS
) -> list[common.Property]:
    """Filter properties by name and optional namespace URI prefix."""
    return [
        prop
        for prop in props or ()
        if prop.name == name and (not namespace or (prop.ns is not None and str(prop.ns).startswith(namespace)))
    ]


def _extract_actors_by_check(plan: AssessmentPlan) -> dict[str, str]:
    """Map Check_Id values on validation components in assessment assets to component UUIDs."""
    actors: dict[str, str] = {}
    asset_comps = plan.assessment_assets.components if plan.assessment_assets else None
    for comp in as_list(asset_comps):
        for check_prop in _find_props(comp.props, 'Check_Id'):
            actors[check_prop.value.strip()] = comp.uuid
    return actors


def _match_observations(
    loaded: Sequence[common.Observation], check_id: str, activity_subjects: set[str]
) -> list[common.Observation]:
    """Match pre-collected observations by subject scope and check identifier."""
    candidates = [
        obs
        for obs in loaded
        if not obs.subjects or not activity_subjects or any(s.subject_uuid in activity_subjects for s in obs.subjects)
    ]
    by_prop = [
        obs
        for obs in candidates
        if any(p.value.strip() == check_id for p in _find_props(obs.props, ASSESSMENT_CHECK_ID_PROP))
    ]
    return by_prop or [obs for obs in candidates if (obs.title or '').strip() == check_id]


def _attach_origin(obs: common.Observation, actor_uuid: str | None, related_task: common.RelatedTask) -> None:
    """Attach validation tool actor and related task linkage while preserving existing origins."""
    if obs.origins:
        target = next(
            (o for o in obs.origins if actor_uuid and any(a.actor_uuid == actor_uuid for a in o.actors)), None
        )
        if target is None:
            if actor_uuid:
                actor = common.OriginActor(type=common.OriginActorValidValues.tool, actor_uuid=actor_uuid)
                obs.origins[0].actors = [*obs.origins[0].actors, actor]
            target = obs.origins[0]
        rel_tasks = as_list(target.related_tasks)
        if related_task not in rel_tasks:
            target.related_tasks = [*rel_tasks, related_task]
        return

    if not actor_uuid:
        return
    actor = common.OriginActor(type=common.OriginActorValidValues.tool, actor_uuid=actor_uuid)
    obs.origins = [common.Origin(actors=[actor], related_tasks=[related_task])]


def assessment_plan_to_assessment_results(
    plan: AssessmentPlan,
    ap_import_href: str,
    observations: Sequence[common.Observation] | None = None,
    title: str | None = None,
    timestamp: datetime.datetime | None = None,
) -> ar.AssessmentResults:
    """Transform an OSCAL AssessmentPlan into an OSCAL AssessmentResults model."""
    if not ap_import_href or not ap_import_href.strip():
        raise TrestleError('Assessment plan import href cannot be empty.')
    if not plan.tasks:
        raise TrestleError('assessment plan tasks cannot be empty')

    now = timestamp if timestamp is not None else datetime.datetime.now(datetime.UTC).replace(microsecond=0)
    resolved_title = _resolve_title(title)
    actors_by_check = _extract_actors_by_check(plan)
    loaded_obs = list(observations or ())
    activities_by_uuid = (
        {a.uuid: a for a in as_list(plan.local_definitions.activities)} if plan.local_definitions else {}
    )
    results: list[ar.Result] = []
    emitted_obs_uuids: set[str] = set()

    for task in plan.tasks:
        control_sels: list[common.ControlSelectionsAll | common.ControlSelections] = []
        objective_sels: list[common.ControlObjectiveSelectionsAll | common.ControlObjectiveSelections] = []
        assoc_observations: list[common.Observation] = []
        obs_by_uuid: dict[str, common.Observation] = {}
        defaults_by_key: dict[tuple[str, str], common.Observation] = {}

        for assoc_act in as_list(task.associated_activities):
            activity = activities_by_uuid.get(assoc_act.activity_uuid)
            if activity is None:
                continue

            if activity.related_controls:
                control_sels.extend(cs.model_copy(deep=True) for cs in activity.related_controls.control_selections)
                objective_sels.extend(
                    cos.model_copy(deep=True) for cos in as_list(activity.related_controls.control_objective_selections)
                )

            if not activity.steps:
                continue

            rule_id = (activity.title or '').strip() or activity.uuid
            act_methods = list(
                dict.fromkeys(p.value.strip() for p in _find_props(activity.props, 'method', namespace=''))
            )
            act_waived = any(p.value == 'true' for p in _find_props(activity.props, WAIVED_RULES_PROP))
            act_subjects = {
                sel.subject_uuid
                for subj in assoc_act.subjects
                if isinstance(subj.root, common.AssessmentSubjectSpecific)
                for sel in subj.root.include_subjects
            }

            for step in activity.steps:
                check_id = (step.title or '').strip() or step.uuid
                matched = _match_observations(loaded_obs, check_id, act_subjects)
                if matched:
                    candidates, is_caller = matched, True
                else:
                    cache_key = (rule_id, check_id)
                    if cache_key not in defaults_by_key:
                        methods: list[str | common.Methods] = (
                            [*act_methods] if act_methods else [common.Methods.TEST.value]
                        )
                        default_props = [
                            common.Property(name=ASSESSMENT_RULE_ID_PROP, value=rule_id, ns=_TRESTLE_NS),
                            common.Property(name=ASSESSMENT_CHECK_ID_PROP, value=check_id, ns=_TRESTLE_NS),
                        ]
                        defaults_by_key[cache_key] = common.Observation(
                            uuid=str(uuid.uuid4()),
                            title=check_id,
                            description=step.description or check_id,
                            methods=methods,
                            collected=now,
                            props=default_props,
                        )
                    candidates, is_caller = [defaults_by_key[cache_key]], False

                for src_obs in candidates:
                    obs = obs_by_uuid.get(src_obs.uuid)
                    if obs is None:
                        obs = src_obs.model_copy(deep=True) if is_caller else src_obs
                        if obs.uuid in emitted_obs_uuids:
                            obs.uuid = str(uuid.uuid4())
                        emitted_obs_uuids.add(obs.uuid)
                        obs_by_uuid[src_obs.uuid] = obs
                        assoc_observations.append(obs)

                    existing_m = {m.value if isinstance(m, Enum) else str(m) for m in obs.methods}
                    obs.methods = [*obs.methods, *(m for m in act_methods if m not in existing_m)]
                    if act_waived:
                        for subject in as_list(obs.subjects):
                            if not any(p.value == 'true' for p in _find_props(subject.props, WAIVED_RULES_PROP)):
                                w_prop = common.Property(name=WAIVED_RULES_PROP, value='true', ns=_TRESTLE_NS)
                                subject.props = [*as_list(subject.props), w_prop]

                    act_subj_copy = none_if_empty([s.model_copy(deep=True) for s in assoc_act.subjects])
                    rel_task = common.RelatedTask(task_uuid=task.uuid, subjects=act_subj_copy)
                    _attach_origin(obs, actors_by_check.get(check_id), rel_task)

        reviewed = (
            common.ReviewedControls(
                control_selections=control_sels, control_objective_selections=none_if_empty(objective_sels)
            )
            if control_sels
            else plan.reviewed_controls.model_copy(deep=True)
        )
        res_title, res_desc = f'Result For Task "{task.title}"', f'OSCAL Assessment Result For Task "{task.title}"'
        results.append(
            ar.Result(
                uuid=str(uuid.uuid4()),
                title=res_title,
                description=res_desc,
                start=now,
                reviewed_controls=reviewed,
                observations=none_if_empty(assoc_observations),
            )
        )

    oscal_ver = common.OscalVersion(root=common.StringDatatype(root=OSCAL_VERSION))
    metadata = common.Metadata(title=resolved_title, last_modified=now, oscal_version=oscal_ver, version='0.1.0')
    return ar.AssessmentResults(
        uuid=str(uuid.uuid4()), metadata=metadata, import_ap=ar.ImportAp(href=ap_import_href.strip()), results=results
    )


class SapToSarTransformer(TransformerBase):
    """Transformer wrapper converting an AssessmentPlan into AssessmentResults."""

    def __init__(
        self,
        ap_import_href: str = const.REPLACE_ME,
        observations: Sequence[common.Observation] | None = None,
        title: str | None = None,
    ) -> None:
        """Initialize SAP to SAR transformer options."""
        super().__init__()
        self._ap_import_href = ap_import_href
        self._observations = observations
        self._title = title

    def transform(self, blob: AssessmentPlan) -> ar.AssessmentResults:
        """Transform an AssessmentPlan into AssessmentResults."""
        ts = datetime.datetime.fromisoformat(self.get_timestamp())
        return assessment_plan_to_assessment_results(blob, self._ap_import_href, self._observations, self._title, ts)
