# -*- mode:python; coding:utf-8 -*-

# Copyright (c) 2020 IBM Corp. All rights reserved.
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
"""Tests for trestle custom jinja functionality."""

import pathlib
from datetime import date

from jinja2 import DictLoader, Environment, FileSystemLoader

import pytest

import trestle.core.jinja.tags as tres_jinja
from trestle.common.err import TrestleError
from trestle.core.markdown import markdown_const

JINJA_MD = 'jinja_markdown_include'


@pytest.mark.parametrize(
    'template, expected, expect_exception',
    [
        ('MDSection_include_top_level.jinja.md', 'MDSection_include_top_level.md', False),
        ('MDSection_include_top_level_adjusted.jinja.md', 'MDSection_include_top_level_adjusted.md', False),
        ('MDSection_include_nested.jinja.md', 'MDSection_include_nested.md', False),
        ('env_include.jinja.md', 'env_include.md', False),
        ('env_include_adjusted.jinja.md', 'env_include_adjusted.md', False),
        # statement tags (nested includes) inside included markdown are rejected
        ('env_nested_c_c.jinja.md', None, True),
        ('env_nested_c_n.jinja.md', None, True),
        ('env_nested_c_c_double.jinja.md', None, True),
    ],
)
def test_jinja_md(testdata_dir: pathlib.Path, template: str, expected: str, expect_exception: bool) -> None:
    """Test jinja markdown codes."""
    jinja_md_dir = testdata_dir / JINJA_MD
    jinja_env = Environment(
        loader=FileSystemLoader(jinja_md_dir), extensions=[tres_jinja.MDSectionInclude, tres_jinja.MDCleanInclude]
    )
    if expect_exception:
        with pytest.raises(Exception):
            jinja_env.get_template(template).render()
        return
    template = jinja_env.get_template(template)
    output_str = template.render()
    expected_f = jinja_md_dir / expected
    expected_content = expected_f.open('r').read()
    assert output_str == expected_content


def test_jinja_datestamp_default(testdata_dir: pathlib.Path) -> None:
    """Test jinja datestamp generation, default case."""
    jinja_md_dir = testdata_dir / JINJA_MD
    jinja_env = Environment(loader=FileSystemLoader(jinja_md_dir), extensions=[tres_jinja.MDDatestamp])
    template = jinja_env.get_template('MDDatestamp_default.jinja.md')
    output_str = template.render()
    expected_content = date.today().strftime(markdown_const.JINJA_DATESTAMP_FORMAT) + '\n\n\n# Heading'
    assert output_str == expected_content


def test_jinja_datestamp_newline(testdata_dir: pathlib.Path) -> None:
    """Test jinja datestamp generation, with newline true and false."""
    jinja_md_dir = testdata_dir / JINJA_MD
    jinja_env = Environment(loader=FileSystemLoader(jinja_md_dir), extensions=[tres_jinja.MDDatestamp])
    template = jinja_env.get_template('MDDatestamp_newline.jinja.md')
    output_str = template.render()
    expected_content = (
        date.today().strftime(markdown_const.JINJA_DATESTAMP_FORMAT)
        + date.today().strftime(markdown_const.JINJA_DATESTAMP_FORMAT)
        + '\n\n\n# Heading'
    )
    assert output_str == expected_content


def test_jinja_datestamp_format(testdata_dir: pathlib.Path) -> None:
    """Test jinja datestamp generation, with format string."""
    jinja_md_dir = testdata_dir / JINJA_MD
    jinja_env = Environment(loader=FileSystemLoader(jinja_md_dir), extensions=[tres_jinja.MDDatestamp])
    template = jinja_env.get_template('MDDatestamp_format.jinja.md')
    output_str = template.render()
    expected_content = date.today().strftime('%B %d, %Y') + '\n\n\n# Heading'
    assert output_str == expected_content


def test_jinja_datestamp_invalid(testdata_dir: pathlib.Path) -> None:
    """Test jinja datestamp generation, with format string."""
    jinja_md_dir = testdata_dir / JINJA_MD
    jinja_env = Environment(loader=FileSystemLoader(jinja_md_dir), extensions=[tres_jinja.MDDatestamp])
    with pytest.raises(Exception):
        _ = jinja_env.get_template('MDDatestamp_invalid.jinja.md')


def test_mdsection_include_without_loader_raises() -> None:
    """Test mdsection_include raises TrestleError when Jinja environment has no template loader."""
    jinja_env = Environment(extensions=[tres_jinja.MDSectionInclude])
    with pytest.raises(TrestleError, match='Cannot include "a.md": the Jinja environment has no template loader.'):
        jinja_env.from_string("{% mdsection_include 'a.md' '# Title' %}")


def test_md_clean_include_without_loader_raises() -> None:
    """Test md_clean_include raises TrestleError when Jinja environment has no template loader."""
    jinja_env = Environment(extensions=[tres_jinja.MDCleanInclude])
    with pytest.raises(TrestleError, match='Cannot include "a.md": the Jinja environment has no template loader.'):
        jinja_env.from_string("{% md_clean_include 'a.md' %}")


def test_mdsection_include_missing_section_with_heading_level() -> None:
    """Test mdsection_include raises TrestleError when requested section is missing and heading_level is set."""
    jinja_env = Environment(
        loader=DictLoader({'a.md': '# Existing Section\nSection body.\n'}), extensions=[tres_jinja.MDSectionInclude]
    )
    with pytest.raises(TrestleError, match='Unable to retrieve section "# Missing Section" from a.md jinja template.'):
        jinja_env.from_string("{% mdsection_include 'a.md' '# Missing Section' heading_level=2 %}")
