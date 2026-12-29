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
"""Unit tests for Prune and Import edge cases."""

import pathlib
from datetime import UTC, datetime

import pytest

import trestle.oscal.catalog as cat
import trestle.oscal.common as com
import trestle.oscal.profile as prof
from trestle.common.err import TrestleError
from trestle.core.resolver._import import Import
from trestle.core.resolver.prune import Prune


def _metadata(title: str) -> com.Metadata:
    now = datetime(2026, 1, 1, tzinfo=UTC)
    return com.Metadata.model_validate(
        {'title': title, 'last-modified': now, 'version': '1.0', 'oscal-version': '1.2.1'}
    )


def test_prune_missing_control_raises() -> None:
    """Raise TrestleError naming both profile and catalog titles when control is absent."""
    catalog = cat.Catalog(
        uuid='11111111-1111-4111-8111-111111111111',
        metadata=_metadata('Base Catalog'),
        controls=[cat.Control(id='ac-1', title='Access Control')],
    )
    import_ = prof.Import2(href='catalog.json', include_controls=[prof.SelectControl(with_ids=['ac-99'])])
    profile = prof.Profile(
        uuid='22222222-2222-4222-8222-222222222222', metadata=_metadata('Tailored Profile'), imports=[import_]
    )

    with pytest.raises(TrestleError, match='Profile titled "Tailored Profile" references control ac-99'):
        next(Prune(import_, profile).process(iter([catalog])))


def test_import_back_matter_missing_resources_or_rlinks(tmp_path: pathlib.Path) -> None:
    """Raise TrestleError cleanly when internal #uuid import lacks back-matter resources or rlinks."""
    res_uuid = '33333333-3333-4333-8333-333333333333'
    imp_no_res = prof.Import1(href=f'#{res_uuid}', include_all=com.IncludeAll())
    with pytest.raises(TrestleError, match='Back matter resource resolution needed'):
        Import(tmp_path, imp_no_res, [], resources=None)

    imp_no_rlinks = prof.Import1(href=f'#{res_uuid}', include_all=com.IncludeAll())
    resource = com.Resource(uuid=res_uuid, rlinks=None)
    with pytest.raises(TrestleError, match='Back matter resource resolution needed'):
        Import(tmp_path, imp_no_rlinks, [], resources=[resource])


def test_prune_interleaved_sorted_groups() -> None:
    """Preserve original group membership when sorted control IDs interleave multiple groups."""
    catalog = cat.Catalog(
        uuid='11111111-1111-4111-8111-111111111111',
        metadata=_metadata('Interleaved Catalog'),
        groups=[
            cat.Group2(
                id='g1',
                title='Group 1',
                controls=[cat.Control(id='ac-1', title='AC1'), cat.Control(id='zz-1', title='ZZ1')],
            ),
            cat.Group2(id='g2', title='Group 2', controls=[cat.Control(id='au-1', title='AU1')]),
        ],
    )
    import_ = prof.Import1(href='catalog.json', include_all=com.IncludeAll())
    profile = prof.Profile(
        uuid='22222222-2222-4222-8222-222222222222', metadata=_metadata('All Controls'), imports=[import_]
    )

    pruned = next(Prune(import_, profile).process(iter([catalog])))
    assert pruned.groups is not None
    assert {g.id: [c.id for c in g.controls or ()] for g in pruned.groups} == {'g1': ['ac-1', 'zz-1'], 'g2': ['au-1']}


def test_prune_preserves_source_catalog_control_and_group_order() -> None:
    """Keep source catalog order for controls, groups, and ungrouped controls."""
    expected_ac = ['ac-1', 'ac-2', 'ac-3', 'ac-7', 'ac-8', 'ac-14', 'ac-17', 'ac-18', 'ac-19', 'ac-20']
    catalog = cat.Catalog(
        uuid='11111111-1111-4111-8111-111111111111',
        metadata=_metadata('Source Order Catalog'),
        controls=[cat.Control(id='u-2', title='U2'), cat.Control(id='u-1', title='U1')],
        groups=[
            cat.Group2(id='sr', title='Supply Chain', controls=[cat.Control(id='sr-1', title='SR-1')]),
            cat.Group2(
                id='ac',
                title='Access Control',
                controls=[cat.Control(id=cid, title=cid.upper()) for cid in expected_ac],
            ),
        ],
    )
    import_ = prof.Import2(
        href='catalog.json',
        include_controls=[
            prof.SelectControl(
                with_ids=[
                    'ac-20',
                    'ac-2',
                    'ac-14',
                    'ac-1',
                    'ac-3',
                    'ac-7',
                    'ac-8',
                    'ac-17',
                    'ac-18',
                    'ac-19',
                    'ac-2',
                    'sr-1',
                    'u-1',
                    'u-2',
                ]
            )
        ],
    )
    profile = prof.Profile(
        uuid='22222222-2222-4222-8222-222222222222',
        metadata=_metadata('Ordered Profile'),
        imports=[import_],
        merge=prof.Merge2(as_is=True),
    )

    pruned = next(Prune(import_, profile).process(iter([catalog])))
    assert pruned.groups is not None
    assert [g.id for g in pruned.groups] == ['sr', 'ac']
    assert [c.id for c in pruned.groups[1].controls or ()] == expected_ac
    assert [c.id for c in pruned.controls or ()] == ['u-2', 'u-1']


def test_prune_keeps_child_nested_when_child_id_sorts_before_parent() -> None:
    """Prevent child control promotion when child ID sorts lexicographically before parent ID."""
    catalog = cat.Catalog(
        uuid='11111111-1111-4111-8111-111111111111',
        metadata=_metadata('Nested ID Order Catalog'),
        groups=[
            cat.Group2(
                id='g1',
                title='Group 1',
                controls=[
                    cat.Control(
                        id='parent-b',
                        title='Parent',
                        controls=[
                            cat.Control(id='child-c', title='Child C'),
                            cat.Control(id='child-a', title='Child A'),
                        ],
                    )
                ],
            )
        ],
    )
    import_ = prof.Import2(
        href='catalog.json',
        include_controls=[prof.SelectControl(with_ids=['child-a', 'parent-b'], with_child_controls='yes')],
        exclude_controls=[prof.SelectControl(with_ids=['child-c'])],
    )
    profile = prof.Profile(
        uuid='22222222-2222-4222-8222-222222222222', metadata=_metadata('Nested Profile'), imports=[import_]
    )

    pruned = next(Prune(import_, profile).process(iter([catalog])))
    assert pruned.groups is not None
    top_controls = pruned.groups[0].controls or []
    assert [c.id for c in top_controls] == ['parent-b']
    assert [c.id for c in top_controls[0].controls or ()] == ['child-a']


def test_prune_missing_control_alongside_valid_control_raises() -> None:
    """Still raise TrestleError when a profile mixes existing and nonexistent control IDs."""
    catalog = cat.Catalog(
        uuid='11111111-1111-4111-8111-111111111111',
        metadata=_metadata('Base Catalog'),
        controls=[cat.Control(id='ac-1', title='AC1'), cat.Control(id='ac-2', title='AC2')],
    )
    import_ = prof.Import2(href='catalog.json', include_controls=[prof.SelectControl(with_ids=['ac-99', 'ac-2'])])
    profile = prof.Profile(
        uuid='22222222-2222-4222-8222-222222222222', metadata=_metadata('Mixed Profile'), imports=[import_]
    )

    with pytest.raises(TrestleError, match='Profile titled "Mixed Profile" references control ac-99'):
        next(Prune(import_, profile).process(iter([catalog])))


def test_prune_preserves_enhancement_order_with_exclude() -> None:
    """Preserve source enhancement ordering when child controls are excluded."""
    catalog = cat.Catalog(
        uuid='11111111-1111-4111-8111-111111111111',
        metadata=_metadata('Exclusion Order Catalog'),
        groups=[
            cat.Group2(
                id='ac',
                title='Access Control',
                controls=[
                    cat.Control(
                        id='ac-2',
                        title='AC-2',
                        controls=[
                            cat.Control(id='ac-2.10', title='AC-2.10'),
                            cat.Control(id='ac-2.2', title='AC-2.2'),
                            cat.Control(id='ac-2.3', title='AC-2.3'),
                        ],
                    )
                ],
            )
        ],
    )
    import_ = prof.Import2(
        href='catalog.json',
        include_controls=[prof.SelectControl(with_ids=['ac-2'], with_child_controls='yes')],
        exclude_controls=[prof.SelectControl(with_ids=['ac-2.2'])],
    )
    profile = prof.Profile(
        uuid='22222222-2222-4222-8222-222222222222', metadata=_metadata('Exclude Profile'), imports=[import_]
    )

    pruned = next(Prune(import_, profile).process(iter([catalog])))
    assert pruned.groups is not None
    ac_2 = (pruned.groups[0].controls or [])[0]
    assert [c.id for c in ac_2.controls or ()] == ['ac-2.10', 'ac-2.3']
