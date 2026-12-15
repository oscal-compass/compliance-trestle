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
"""Regression coverage for case-insensitive UUID reference regeneration."""

import sys
from pathlib import Path
from uuid import UUID

import pytest
from _pytest.monkeypatch import MonkeyPatch

from trestle.cli import Trestle
from trestle.common.model_utils import ModelUtils
from trestle.oscal.catalog import Catalog

PARTY_UUID = 'a1234567-1234-4567-8123-123456789abc'
RESOURCE_UUID = 'c1234567-1234-4567-8123-123456789abc'


def catalog_with_party(identifier: str, reference: str) -> Catalog:
    """Create a valid catalog with a party reference and a stable resource link."""
    return Catalog.model_validate(
        {
            'uuid': 'b1234567-1234-4567-8123-123456789abc',
            'metadata': {
                'title': 'UUID reference regression',
                'last-modified': '2026-12-10T00:00:00Z',
                'version': '1',
                'oscal-version': '1.1.3',
                'roles': [{'id': 'owner', 'title': 'Owner'}],
                'parties': [{'uuid': identifier, 'type': 'person', 'name': 'Example'}],
                'responsible-parties': [{'role-id': 'owner', 'party-uuids': [reference]}],
                'links': [{'href': f'#{RESOURCE_UUID}', 'rel': 'reference'}],
            },
            'back-matter': {'resources': [{'uuid': RESOURCE_UUID, 'title': 'Stable resource'}]},
        }
    )


@pytest.mark.parametrize(
    'identifier, reference',
    [
        (PARTY_UUID, PARTY_UUID),
        (PARTY_UUID, PARTY_UUID.upper()),
        (PARTY_UUID.upper(), PARTY_UUID),
        (PARTY_UUID.upper(), PARTY_UUID.upper()),
        (PARTY_UUID.replace('a', 'A'), PARTY_UUID.upper()),
    ],
)
def test_regenerate_uuid_references_ignore_case(identifier: str, reference: str) -> None:
    """A reference must keep pointing to its party after regeneration, regardless of case."""
    assert UUID(identifier) == UUID(reference)
    model = catalog_with_party(identifier, reference)
    updated, mapping, count = ModelUtils.regenerate_uuids(model)

    regenerated = updated.metadata.parties[0].uuid
    assert updated.metadata.responsible_parties[0].party_uuids[0] == regenerated
    assert UUID(regenerated) != UUID(identifier)
    assert mapping[identifier] == regenerated
    assert len(mapping) == 2
    assert count == 1
    assert updated.back_matter.resources[0].uuid == RESOURCE_UUID
    assert updated.metadata.links[0].href == f'#{RESOURCE_UUID}'


def test_regenerate_uuid_references_in_dicts_and_lists() -> None:
    """Dictionary values and list items use the same UUID matching rules as model fields."""
    external = 'd1234567-1234-4567-8123-123456789abc'.upper()
    original = {
        'uuid': PARTY_UUID.upper(),
        'reference': PARTY_UUID,
        'items': [PARTY_UUID.replace('a', 'A'), {'target': PARTY_UUID.upper()}],
        'external': external,
        'prose': f'Keep the text containing {PARTY_UUID} unchanged.',
    }
    updated, mapping, count = ModelUtils.regenerate_uuids(original)

    assert updated['reference'] == updated['uuid']
    assert updated['items'] == [updated['uuid'], {'target': updated['uuid']}]
    assert mapping == {PARTY_UUID.upper(): updated['uuid']}
    assert count == 3
    assert updated['external'] == external
    assert updated['prose'] == original['prose']


def test_regenerate_uuid_dictionary_with_null_uuid() -> None:
    """Preserve existing raw-dictionary handling for an unset optional UUID."""
    updated, mapping, count = ModelUtils.regenerate_uuids({'uuid': None, 'other': None})

    assert mapping[None] == updated['uuid']
    assert UUID(updated['uuid']).version == 4
    assert updated['other'] is None
    assert count == 0


@pytest.mark.parametrize('regenerate', [False, True])
def test_replicate_preserves_uuid_references(tmp_trestle_dir: Path, monkeypatch: MonkeyPatch, regenerate: bool) -> None:
    """The public replicate command must preserve references with and without regeneration."""
    source = tmp_trestle_dir / 'catalogs/original/catalog.json'
    source.parent.mkdir()
    catalog_with_party(PARTY_UUID, PARTY_UUID.upper()).oscal_write(source)
    source_bytes = source.read_bytes()
    args = ['trestle', 'replicate', 'catalog', '-n', 'original', '-o', 'replica']
    if regenerate:
        args.append('--regenerate')
    monkeypatch.setattr(sys, 'argv', args)
    assert Trestle().run() == 0

    replica = Catalog.oscal_read(tmp_trestle_dir / 'catalogs/replica/catalog.json')
    identifier = replica.metadata.parties[0].uuid
    reference = replica.metadata.responsible_parties[0].party_uuids[0]
    assert UUID(identifier) == UUID(reference)
    assert (UUID(identifier) != UUID(PARTY_UUID)) == regenerate
    assert source.read_bytes() == source_bytes
