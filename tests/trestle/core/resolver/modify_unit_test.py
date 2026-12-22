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
"""Unit tests for Modify typing and edge cases."""

import logging

import pytest

import trestle.oscal.catalog as cat
import trestle.oscal.common as com
import trestle.oscal.profile as prof
from trestle.common.err import TrestleError
from trestle.core.resolver.modify import Modify


def _metadata(title: str) -> com.Metadata:
    return com.Metadata.model_validate(
        {'title': title, 'last-modified': '2026-01-01T00:00:00Z', 'version': '1.0', 'oscal-version': '1.2.1'}
    )


def test_modify_import_missing_href_raises() -> None:
    """Raise TrestleError naming the profile when an import has href=None."""
    catalog = cat.Catalog(
        uuid='11111111-1111-4111-8111-111111111111',
        metadata=_metadata('Base Catalog'),
        controls=[cat.Control(id='ac-1', title='Access Control')],
    )
    imp_no_href = prof.Import1(include_all=com.IncludeAll())
    profile = prof.Profile(
        uuid='22222222-2222-4222-8222-222222222222', metadata=_metadata('Broken Import Profile'), imports=[imp_no_href]
    )

    with pytest.raises(TrestleError, match='Profile "Broken Import Profile" has an import without href'):
        next(Modify(profile).process(iter([catalog])))


def test_modify_preserves_top_level_controls_with_no_groups() -> None:
    """Keep top-level controls and groups=None on ungrouped catalogs."""
    catalog = cat.Catalog(
        uuid='11111111-1111-4111-8111-111111111111',
        metadata=_metadata('Flat Catalog'),
        controls=[cat.Control(id='ac-1', title='Access Control')],
    )
    import_ = prof.Import1(href='catalog.json', include_all=com.IncludeAll())
    profile = prof.Profile(
        uuid='22222222-2222-4222-8222-222222222222', metadata=_metadata('Flat Profile'), imports=[import_]
    )

    resolved = next(Modify(profile).process(iter([catalog])))
    assert resolved.controls is not None
    assert [c.id for c in resolved.controls] == ['ac-1']
    assert resolved.groups is None


def test_modify_preserves_group1_and_group2_without_id() -> None:
    """Keep nested Group1 and Group2 instances whose missing IDs are assigned by CatalogInterface."""
    inner = cat.Group2(id=None, title='Inner Group', controls=[cat.Control(id='ac-1', title='Access Control')])
    outer = cat.Group1(id=None, title='Outer Group', groups=[inner])
    catalog = cat.Catalog(
        uuid='11111111-1111-4111-8111-111111111111', metadata=_metadata('Nested Group Catalog'), groups=[outer]
    )
    import_ = prof.Import1(href='catalog.json', include_all=com.IncludeAll())
    profile = prof.Profile(
        uuid='22222222-2222-4222-8222-222222222222', metadata=_metadata('Nested Profile'), imports=[import_]
    )

    resolved = next(Modify(profile).process(iter([catalog])))
    assert resolved.groups is not None
    assert len(resolved.groups) == 1
    assert isinstance(resolved.groups[0], cat.Group1)
    assert resolved.groups[0].id == 'trestle_group_0000'
    assert resolved.groups[0].groups is not None
    assert resolved.groups[0].groups[0].id == 'trestle_group_0001'


def test_modify_set_parameter_none_param_id_logs_warning(caplog: pytest.LogCaptureFixture) -> None:
    """Log a warning and leave catalog parameters unchanged when set_param.param_id is None."""
    param = com.Parameter1(id='ac-1_prm_1', values=['orig'])
    catalog = cat.Catalog(
        uuid='11111111-1111-4111-8111-111111111111',
        metadata=_metadata('Param Catalog'),
        controls=[cat.Control(id='ac-1', title='Access Control', params=[param])],
    )
    import_ = prof.Import1(href='catalog.json', include_all=com.IncludeAll())
    modify = prof.Modify(set_parameters=[prof.SetParameters(param_id=None, values=['updated'])])
    profile = prof.Profile(
        uuid='22222222-2222-4222-8222-222222222222',
        metadata=_metadata('Null Param Profile'),
        imports=[import_],
        modify=modify,
    )

    with caplog.at_level(logging.WARNING):
        resolved = next(Modify(profile).process(iter([catalog])))

    assert any('SetParameter has no param_id in profile Null Param Profile' in rec.message for rec in caplog.records)
    assert resolved.controls is not None
    assert resolved.controls[0].params is not None
    resolved_param = resolved.controls[0].params[0]
    assert isinstance(resolved_param, com.Parameter1)
    assert resolved_param.values == ['orig']


def test_modify_set_parameter_updates_control_and_loose_params() -> None:
    """Update both control-bound and catalog-level loose parameters."""
    ctrl_param = com.Parameter1(id='ac-1_prm_1', values=['ctrl_orig'])
    loose_param = com.Parameter1(id='loose_prm_1', values=['loose_orig'])
    catalog = cat.Catalog(
        uuid='11111111-1111-4111-8111-111111111111',
        metadata=_metadata('Both Params Catalog'),
        params=[loose_param],
        controls=[cat.Control(id='ac-1', title='Access Control', params=[ctrl_param])],
    )
    import_ = prof.Import1(href='catalog.json', include_all=com.IncludeAll())
    modify = prof.Modify(
        set_parameters=[
            prof.SetParameters(param_id='ac-1_prm_1', values=['ctrl_new']),
            prof.SetParameters(param_id='loose_prm_1', values=['loose_new']),
        ]
    )
    profile = prof.Profile(
        uuid='22222222-2222-4222-8222-222222222222',
        metadata=_metadata('Both Params Profile'),
        imports=[import_],
        modify=modify,
    )

    resolved = next(Modify(profile).process(iter([catalog])))
    assert resolved.controls is not None and resolved.controls[0].params is not None
    updated_ctrl_param = resolved.controls[0].params[0]
    assert isinstance(updated_ctrl_param, com.Parameter1)
    assert updated_ctrl_param.values == ['ctrl_new']

    assert resolved.params is not None
    updated_loose_param = resolved.params[0]
    assert isinstance(updated_loose_param, com.Parameter1)
    assert updated_loose_param.values == ['loose_new']
