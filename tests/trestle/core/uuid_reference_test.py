# Copyright (c) 2026 OSCAL Compass contributors. All rights reserved.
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
"""Regression coverage for supported UUID versions in resource references."""

import pathlib
import time
from uuid import NAMESPACE_URL, uuid4, uuid5

import pytest

from trestle.common.model_utils import ModelUtils
from trestle.core.profile_resolver import ProfileResolver
from trestle.oscal import OSCAL_VERSION
from trestle.oscal.catalog import Catalog
from trestle.oscal.profile import Profile


@pytest.mark.parametrize('reference_kind', ['link', 'prose'])
@pytest.mark.parametrize(
    'references, expected',
    [
        (['abcdef01-2345-1abc-8def-0123456789ab'], set()),
        (['abcdef01-2345-3abc-8def-0123456789ab'], set()),
        (['abcdef01-2345-4abc-8def-0123456789ab'], {'abcdef01-2345-4abc-8def-0123456789ab'}),
        (['abcdef01-2345-5abc-8def-0123456789ab'], {'abcdef01-2345-5abc-8def-0123456789ab'}),
        (['ABCDEF01-2345-5ABC-8DEF-0123456789AB'], {'ABCDEF01-2345-5ABC-8DEF-0123456789AB'}),
        (
            ['abcdef01-2345-4abc-8def-0123456789ab', 'abcdef01-2345-5abc-8def-0123456789ab'],
            {'abcdef01-2345-4abc-8def-0123456789ab', 'abcdef01-2345-5abc-8def-0123456789ab'},
        ),
    ],
    ids=['v1', 'v3', 'v4', 'v5', 'uppercase', 'mixed'],
)
def test_find_uuid_refs_supported_versions(references: list[str], expected: set[str], reference_kind: str) -> None:
    """Find only supported UUID versions through the public link and Markdown paths."""
    control = {'id': 'ac-1', 'title': 'Evidence control'}
    if reference_kind == 'link':
        control['links'] = [{'href': f'#{reference}', 'rel': 'reference'} for reference in references]
    else:
        control['parts'] = [{'name': 'statement', 'prose': ' '.join(f'[evidence](#{ref})' for ref in references)}]
    catalog = Catalog.model_validate(
        {
            'uuid': 'abcdef01-2345-4abc-8def-0123456789ab',
            'metadata': {
                'title': 'UUID reference versions',
                'last-modified': '2026-12-13T00:00:00Z',
                'version': '1',
                'oscal-version': OSCAL_VERSION,
            },
            'controls': [control],
        }
    )

    assert ModelUtils.find_uuid_refs(catalog) == expected


def test_find_uuid_refs_redos() -> None:
    """Test find_uuid_refs regex performance against ReDoS with unclosed brackets."""
    payload = '[' * 32000
    control = {'id': 'ac-1', 'title': 'Evidence control', 'parts': [{'name': 'statement', 'prose': payload}]}
    catalog = Catalog.model_validate(
        {
            'uuid': 'abcdef01-2345-4abc-8def-0123456789ab',
            'metadata': {
                'title': 'UUID reference versions',
                'last-modified': '2026-12-13T00:00:00Z',
                'version': '1',
                'oscal-version': OSCAL_VERSION,
            },
            'controls': [control],
        }
    )
    t0 = time.perf_counter()
    refs = ModelUtils.find_uuid_refs(catalog)
    elapsed = time.perf_counter() - t0
    assert refs == set()
    assert elapsed < 1.0


@pytest.mark.parametrize('version', [4, 5])
@pytest.mark.parametrize('reference_kind', ['link', 'prose'])
def test_profile_resolution_retains_referenced_resource(
    tmp_trestle_dir: pathlib.Path, version: int, reference_kind: str
) -> None:
    """Keep resources referenced through links or Markdown for either supported UUID version."""
    resource_uuid = str(uuid4() if version == 4 else uuid5(NAMESPACE_URL, 'https://example.org/evidence'))
    unused_uuid = str(uuid4())
    metadata = {
        'title': 'Referenced resource',
        'last-modified': '2026-12-10T00:00:00Z',
        'version': '1',
        'oscal-version': OSCAL_VERSION,
    }
    control = {'id': 'ac-1', 'title': 'Evidence control'}
    if reference_kind == 'link':
        control['links'] = [{'href': f'#{resource_uuid}', 'rel': 'reference'}]
    else:
        control['parts'] = [{'name': 'statement', 'prose': f'See [evidence](#{resource_uuid}).'}]
    catalog = Catalog.model_validate(
        {
            'uuid': str(uuid4()),
            'metadata': metadata,
            'controls': [control],
            'back-matter': {
                'resources': [
                    {'uuid': resource_uuid, 'title': 'Referenced evidence'},
                    {'uuid': unused_uuid, 'title': 'Unused evidence'},
                ]
            },
        }
    )
    profile = Profile.model_validate(
        {
            'uuid': str(uuid4()),
            'metadata': metadata,
            'imports': [{'href': 'trestle://catalogs/source/catalog.json', 'include-all': {}}],
        }
    )
    catalog_path = tmp_trestle_dir / 'catalogs/source/catalog.json'
    profile_path = tmp_trestle_dir / 'profiles/example/profile.json'
    catalog_path.parent.mkdir(parents=True)
    profile_path.parent.mkdir(parents=True)
    catalog.oscal_write(catalog_path)
    profile.oscal_write(profile_path)

    resolved = ProfileResolver.get_resolved_profile_catalog(tmp_trestle_dir, profile_path)

    assert resolved.controls[0].id == 'ac-1'
    assert [resource.uuid for resource in (resolved.back_matter.resources or [])] == [resource_uuid]
    assert ModelUtils.find_uuid_refs(catalog) == {resource_uuid}
