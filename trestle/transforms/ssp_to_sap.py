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
"""Transform an OSCAL System Security Plan (SSP) into an OSCAL Assessment Plan (SAP)."""

from __future__ import annotations

import datetime
import re
import uuid
from dataclasses import dataclass, field

from pydantic import AnyUrl, ValidationError

import trestle.common.const as const
import trestle.oscal.common as common
from trestle.common.err import TrestleError
from trestle.common.list_utils import as_list, none_if_empty
from trestle.oscal import OSCAL_VERSION
from trestle.oscal.assessment_plan import AssessmentPlan, LocalDefinitions
from trestle.oscal.ssp import ControlImplementation, SystemSecurityPlan
from trestle.transforms.transformer_factory import TransformerBase

__all__ = ['SspToSapTransformer', 'ssp_to_assessment_plan']

_VALIDATION_COMPONENT_TYPE = 'validation'
_TRESTLE_NS = AnyUrl(const.TRESTLE_GENERIC_NS)
_PARAM_SUFFIX_RE = re.compile(r'^(Parameter_(?:Id|Description|Value_Default))(_?)(\d+)$')


@dataclass
class _RuleSet:
    """Indexed rule metadata, parameter defaults, and validator checks."""

    id: str
    description: str = ''
    parameters: dict[str, str] = field(default_factory=dict)
    checks: dict[str, str] = field(default_factory=dict)


@dataclass
class _ImplementationSettings:
    """Selected rules, controls, and scoped parameter overrides from an SSP."""

    mapped_rules: set[str] = field(default_factory=set)
    global_params: dict[str, str] = field(default_factory=dict)
    req_params: dict[str, dict[str, str]] = field(default_factory=dict)
    comp_params: dict[tuple[str, str], dict[str, str]] = field(default_factory=dict)
    control_ids: dict[str, None] = field(default_factory=dict)
    controls_by_rule: dict[str, dict[str, None]] = field(default_factory=dict)


def _resolve_title(title: str | None) -> str:
    """Validate and normalize plan metadata title."""
    if title is not None and ('\n' in title or '\r' in title):
        raise TrestleError('Metadata title cannot contain newline characters.')
    return title.strip() if title and title.strip() else const.REPLACE_ME


def _is_trestle_prop(prop: common.Property) -> bool:
    """Return True when property belongs to the Trestle OSCAL namespace."""
    return prop.ns is not None and str(prop.ns).startswith(const.TRESTLE_GENERIC_NS)


def _component_type(component: common.SystemComponent) -> str:
    """Extract normalized string type from a SystemComponent."""
    if isinstance(component.type, common.SystemComponentTypeValidValues):
        return component.type.value
    return str(component.type.root)


def _collect_set_params(params: list[common.SetParameter] | None, dest: dict[str, str]) -> None:
    """Record single-value SetParameter entries into destination mapping."""
    for prm in as_list(params):
        if len(prm.values) == 1:
            dest[prm.param_id] = prm.values[0]


def _index_components(
    components: list[common.SystemComponent],
) -> tuple[dict[str, _RuleSet], dict[str, dict[str, None]], dict[tuple[str, str], dict[str, str]]]:
    """Index rules, parameters, and local or validator checks by component UUID."""
    if not components:
        raise TrestleError('No eligible components with rule properties found in SSP.')

    nodes: dict[str, _RuleSet] = {}
    rules_by_comp: dict[str, dict[str, None]] = {}
    local_checks: dict[tuple[str, str], dict[str, str]] = {}

    for comp in components:
        is_validator = _component_type(comp) == _VALIDATION_COMPONENT_TYPE
        grouped: dict[str, list[common.Property]] = {}
        for prop in as_list(comp.props):
            if prop.remarks:
                grouped.setdefault(prop.remarks, []).append(prop)

        for prop_group in grouped.values():
            rule_id_prop = next((p for p in prop_group if p.name == const.RULE_ID and _is_trestle_prop(p)), None)
            if rule_id_prop is None:
                continue

            rule_id = rule_id_prop.value.strip()
            rule_set = nodes.setdefault(rule_id, _RuleSet(id=rule_id))
            check_id, check_desc = '', ''
            param_ids: dict[tuple[int, int, str, str], str] = {}
            param_defaults: dict[tuple[int, int, str, str], str] = {}

            for prop in prop_group:
                if not _is_trestle_prop(prop):
                    continue
                match = _PARAM_SUFFIX_RE.match(prop.name)
                prop_name, param_key = (
                    (match.group(1), (1, int(match.group(3)), match.group(2), match.group(3)))
                    if match
                    else (prop.name, (0, 0, '', ''))
                )

                if prop_name == const.RULE_DESCRIPTION and prop.value:
                    rule_set.description = prop.value
                elif prop_name == 'Check_Id':
                    check_id = prop.value.strip()
                elif prop_name == 'Check_Description':
                    check_desc = prop.value
                elif prop_name == const.PARAMETER_ID:
                    param_ids[param_key] = prop.value.strip()
                elif prop_name == 'Parameter_Value_Default':
                    param_defaults[param_key] = prop.value

            for key, pid in sorted(param_ids.items()):
                default_val = param_defaults.get(key, '')
                if pid not in rule_set.parameters or default_val:
                    rule_set.parameters[pid] = default_val

            if check_id:
                target_checks = rule_set.checks if is_validator else local_checks.setdefault((comp.uuid, rule_id), {})
                if check_id not in target_checks or check_desc:
                    target_checks[check_id] = check_desc

            if not is_validator:
                rules_by_comp.setdefault(comp.uuid, {})[rule_id] = None

    return nodes, rules_by_comp, local_checks


def _rule_ids_from_props(props: list[common.Property] | None) -> list[str]:
    """Extract stripped Trestle Rule_Id values from an OSCAL property list."""
    return [p.value.strip() for p in as_list(props) if p.name == const.RULE_ID and _is_trestle_prop(p)]


def _extract_settings(control_imp: ControlImplementation) -> _ImplementationSettings:
    """Extract mapped rules, control IDs, and rule-scoped parameter overrides."""
    settings = _ImplementationSettings()
    _collect_set_params(control_imp.set_parameters, settings.global_params)

    for req in control_imp.implemented_requirements:
        all_by_comps = [
            *as_list(req.by_components),
            *(bc for stm in as_list(req.statements) for bc in as_list(stm.by_components)),
        ]
        req_props = [
            *as_list(req.props),
            *(p for stm in as_list(req.statements) for p in as_list(stm.props)),
            *(p for bc in all_by_comps for p in as_list(bc.props)),
        ]
        req_rule_ids = _rule_ids_from_props(req_props)
        if not req_rule_ids:
            continue

        settings.control_ids[req.control_id] = None
        for rid in req_rule_ids:
            settings.mapped_rules.add(rid)
            settings.controls_by_rule.setdefault(rid, {})[req.control_id] = None
            _collect_set_params(req.set_parameters, settings.req_params.setdefault(rid, {}))

        for bc in all_by_comps:
            for rid in _rule_ids_from_props(bc.props) or req_rule_ids:
                _collect_set_params(bc.set_parameters, settings.comp_params.setdefault((bc.component_uuid, rid), {}))

    return settings


def _reviewed_controls(control_ids: list[str]) -> common.ReviewedControls:
    """Build a ReviewedControls selection from control IDs."""
    selected = [common.SelectControlById(control_id=cid) for cid in control_ids]
    return common.ReviewedControls(control_selections=[common.ControlSelections(include_controls=selected)])


def _subject_specific(comp_uuids: list[str]) -> common.AssessmentSubjectSpecific:
    """Build a component-type AssessmentSubjectSpecific selector list."""
    comp_tok = common.TokenDatatype(root='component')
    selectors = [common.SelectSubjectById(subject_uuid=uid, type=comp_tok.model_copy()) for uid in comp_uuids]
    return common.AssessmentSubjectSpecific(type='component', include_subjects=selectors)


def _activities_for_component(
    comp_uuid: str,
    nodes: dict[str, _RuleSet],
    rules_by_comp: dict[str, dict[str, None]],
    local_checks: dict[tuple[str, str], dict[str, str]],
    settings: _ImplementationSettings,
) -> list[common.Activity]:
    """Generate OSCAL assessment activities for a single target component."""
    activities: list[common.Activity] = []

    for rule_id in rules_by_comp.get(comp_uuid, ()):
        if rule_id not in settings.mapped_rules:
            continue

        rule_set = nodes[rule_id]
        check_map = local_checks.get((comp_uuid, rule_id), rule_set.checks)
        steps = [
            common.Step(uuid=str(uuid.uuid4()), title=cid, description=desc or rule_set.checks.get(cid, ''))
            for cid, desc in check_map.items()
        ]

        comp_overrides = settings.comp_params.get((comp_uuid, rule_id), {})
        req_overrides = settings.req_params.get(rule_id, {})
        tiers = (comp_overrides, req_overrides, settings.global_params)
        props = [common.Property(name='method', value='TEST')]
        for param_id, default_val in rule_set.parameters.items():
            val = next((tier[param_id] for tier in tiers if param_id in tier), default_val).strip()
            if val:
                try:
                    props.append(common.Property(name=param_id, value=val, ns=_TRESTLE_NS, class_='test-parameter'))
                except ValidationError as err:
                    raise TrestleError(f'Invalid parameter property "{param_id}": {err}') from err

        related = _reviewed_controls(list(settings.controls_by_rule[rule_id]))
        activities.append(
            common.Activity(
                uuid=str(uuid.uuid4()),
                title=rule_set.id,
                description=rule_set.description,
                props=props,
                steps=none_if_empty(steps),
                related_controls=related,
            )
        )

    return activities


def _build_assessment_assets(components: list[common.SystemComponent]) -> common.AssessmentAssets:
    """Clone validation components into AssessmentAssets and platform links."""
    val_comps = [c.model_copy(deep=True) for c in components if _component_type(c) == _VALIDATION_COMPONENT_TYPE]
    used = [common.UsesComponent(component_uuid=c.uuid) for c in val_comps]
    platform = common.AssessmentPlatform(
        uuid=str(uuid.uuid4()), title=const.REPLACE_ME, uses_components=none_if_empty(used)
    )
    return common.AssessmentAssets(components=none_if_empty(val_comps), assessment_platforms=[platform])


def ssp_to_assessment_plan(
    ssp: SystemSecurityPlan, ssp_import_href: str, title: str | None = None, timestamp: datetime.datetime | None = None
) -> AssessmentPlan:
    """Transform an OSCAL SystemSecurityPlan into an OSCAL AssessmentPlan."""
    if not ssp_import_href or not ssp_import_href.strip():
        raise TrestleError('SSP import href cannot be empty.')
    resolved_title = _resolve_title(title)

    components = [
        comp
        for comp in ssp.system_implementation.components
        if comp.props and _component_type(comp) != 'this-system' and comp.title != const.SSP_MAIN_COMP_NAME
    ]
    nodes, rules_by_comp, local_checks = _index_components(components)
    settings = _extract_settings(ssp.control_implementation)
    if not settings.control_ids:
        raise TrestleError('No applicable controls with mapped rules found in SSP control implementation.')

    all_activities: list[common.Activity] = []
    assessed_comp_uuids: list[str] = []
    associated_activities: list[common.AssociatedActivity] = []

    for comp in components:
        if _component_type(comp) == _VALIDATION_COMPONENT_TYPE:
            continue
        comp_activities = _activities_for_component(comp.uuid, nodes, rules_by_comp, local_checks, settings)
        if not comp_activities:
            continue
        all_activities.extend(comp_activities)
        assessed_comp_uuids.append(comp.uuid)
        for act in comp_activities:
            subj = [common.AssessmentSubject(root=_subject_specific([comp.uuid]))]
            associated_activities.append(common.AssociatedActivity(activity_uuid=act.uuid, subjects=subj))

    if not all_activities:
        raise TrestleError('No target component assessment activities generated from SSP.')

    now = timestamp if timestamp is not None else datetime.datetime.now(datetime.UTC).replace(microsecond=0)
    task_subj = [common.AssessmentSubject(root=_subject_specific(assessed_comp_uuids))]
    task = common.Task(
        uuid=str(uuid.uuid4()),
        title='Automated Assessment',
        type=common.TokenDatatype(root='action'),
        description='Evaluation of defined rules for components.',
        subjects=task_subj,
        associated_activities=none_if_empty(associated_activities),
    )
    oscal_ver = common.OscalVersion(root=common.StringDatatype(root=OSCAL_VERSION))
    metadata = common.Metadata(title=resolved_title, last_modified=now, version='0.1.0', oscal_version=oscal_ver)
    return AssessmentPlan(
        uuid=str(uuid.uuid4()),
        metadata=metadata,
        import_ssp=common.ImportSsp(href=ssp_import_href.strip()),
        local_definitions=LocalDefinitions(activities=none_if_empty(all_activities)),
        reviewed_controls=_reviewed_controls(list(settings.control_ids)),
        assessment_subjects=[_subject_specific(assessed_comp_uuids)],
        assessment_assets=_build_assessment_assets(components),
        tasks=[task],
    )


class SspToSapTransformer(TransformerBase):
    """Object-oriented transformer wrapping SSP to AssessmentPlan conversion."""

    def __init__(self, ssp_import_href: str = const.REPLACE_ME, title: str | None = None) -> None:
        """Initialize the SSP to SAP transformer."""
        super().__init__()
        self._ssp_import_href = ssp_import_href
        self._title = title

    def transform(self, blob: SystemSecurityPlan) -> AssessmentPlan:
        """Transform a SystemSecurityPlan into an AssessmentPlan."""
        ts = datetime.datetime.fromisoformat(self.get_timestamp())
        return ssp_to_assessment_plan(blob, self._ssp_import_href, title=self._title, timestamp=ts)
