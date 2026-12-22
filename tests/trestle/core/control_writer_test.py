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
"""Tests for the ControlWriter markdown writer guard."""

import pytest

from trestle.common.err import TrestleError
from trestle.core.control_writer import ControlWriter
from trestle.core.markdown.md_writer import MDWriter


def test_control_writer_md_file_not_initialized() -> None:
    """Test that using the md writer before it is created raises a TrestleError."""
    writer = ControlWriter()
    with pytest.raises(TrestleError):
        _ = writer._md_file


def test_control_writer_md_file_set() -> None:
    """Test that the md writer is returned once it has been set."""
    writer = ControlWriter()
    md_writer = MDWriter(None)
    writer._md_file = md_writer
    assert writer._md_file is md_writer
