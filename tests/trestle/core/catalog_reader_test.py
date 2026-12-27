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
"""Tests for the CatalogReader."""

import pathlib

import pytest

from trestle.common.err import TrestleError
from trestle.core.catalog.catalog_interface import CatalogInterface
from trestle.core.catalog.catalog_reader import CatalogReader


def test_read_catalog_from_markdown_without_a_catalog_raises(tmp_path: pathlib.Path) -> None:
    """Reading markdown into an interface that has no catalog raises a TrestleError."""
    reader = CatalogReader(CatalogInterface())
    with pytest.raises(TrestleError, match='no catalog to read the markdown into'):
        reader.read_catalog_from_markdown(tmp_path, False)
