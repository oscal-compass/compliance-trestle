# Copyright (c) 2026 IBM Corp. All rights reserved.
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
"""Unit tests for trestle.core.resolver.merge."""

from datetime import UTC, datetime

import trestle.oscal.common as com
import trestle.oscal.profile as prof
from trestle.core.resolver.merge import ITEM_EXCLUDE_MAP, Merge


def _make_merge_filter() -> Merge:
    profile = prof.Profile(
        uuid='11111111-1111-4111-8111-111111111111',
        metadata=com.Metadata(
            title='test profile',
            last_modified=datetime(2026, 1, 1, tzinfo=UTC),
            version='1.0',
            oscal_version=com.StringDatatype(root='1.1.2'),
        ),
        imports=[prof.Import1(href='#', include_all=com.IncludeAll())],
    )
    return Merge(profile)


def test_item_exclude_map_includes_parameter_variants() -> None:
    """Verify Parameter1 and Parameter2 exclude id during merge."""
    assert 'id' in ITEM_EXCLUDE_MAP['Parameter1']
    assert 'id' in ITEM_EXCLUDE_MAP['Parameter2']


def test_merge_parameter1_with_parameter2_skips_incompatible_select() -> None:
    """Merging Parameter2 into Parameter1 preserves values and merges shared fields."""
    merge_filter = _make_merge_filter()
    dest = com.Parameter1(id='p1', values=['weekly'])
    src = com.Parameter2(id='p1', label='Review cadence', select=com.ParameterSelection(choice=['daily', 'weekly']))

    merge_filter._merge_items(dest, src, prof.CombinationMethodValidValues.merge.value)

    assert dest.values == ['weekly']
    assert dest.label == 'Review cadence'


def test_merge_parameter2_with_parameter1_skips_incompatible_values() -> None:
    """Merging Parameter1 into Parameter2 preserves select and merges shared fields."""
    merge_filter = _make_merge_filter()
    dest = com.Parameter2(id='p1', select=com.ParameterSelection(choice=['daily', 'weekly']))
    src = com.Parameter1(id='p1', label='Review cadence', values=['weekly'])

    merge_filter._merge_items(dest, src, prof.CombinationMethodValidValues.merge.value)

    assert dest.select is not None
    assert dest.select.choice == ['daily', 'weekly']
    assert dest.label == 'Review cadence'
