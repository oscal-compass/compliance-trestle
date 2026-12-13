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
"""Tests for CommandBase and CommandPlusDocs argument validation."""

import argparse
import pathlib
from typing import List, Optional

import pytest

from trestle.core.commands.command_docs import CommandBase, CommandPlusDocs
from trestle.core.commands.common.return_codes import CmdReturnCodes


class _ProbePlusDocsCmd(CommandPlusDocs):
    """Minimal CommandPlusDocs subclass recording runtime args passed by ilcli."""

    name = 'probe'

    def __init__(self) -> None:
        super().__init__()
        self.seen_args: List[argparse.Namespace] = []

    def _init_arguments(self) -> None:
        self.add_argument('-tr', '--trestle-root', type=pathlib.Path, required=True)

    def _validate_arguments(self, args: argparse.Namespace) -> int:
        self.seen_args.append(args)
        return super()._validate_arguments(args)

    def _run(self, args: argparse.Namespace) -> int:
        return CmdReturnCodes.SUCCESS.value


def test_command_plus_docs_validate_arguments_runtime_namespace(
    tmp_trestle_dir: pathlib.Path, tmp_path_factory: pytest.TempPathFactory
) -> None:
    """Verify ilcli passes argparse.Namespace to CommandPlusDocs._validate_arguments and normalizes trestle_root."""
    nested_dir = tmp_trestle_dir / 'catalogs'
    cmd = _ProbePlusDocsCmd()

    rc = cmd.run(['-tr', str(nested_dir)])
    assert rc == CmdReturnCodes.SUCCESS.value
    assert len(cmd.seen_args) == 1
    assert isinstance(cmd.seen_args[0], argparse.Namespace)
    assert cmd.seen_args[0].trestle_root == tmp_trestle_dir

    outside_dir = tmp_path_factory.mktemp('outside_workspace')
    assert cmd.run(['-tr', str(outside_dir)]) == CmdReturnCodes.TRESTLE_ROOT_ERROR.value


def test_command_plus_docs_propagates_super_validation_code(
    tmp_trestle_dir: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify non-None status from CommandBase._validate_arguments short-circuits CommandPlusDocs."""

    def _reject(_self: CommandBase, _args: argparse.Namespace) -> Optional[int]:
        return CmdReturnCodes.INCORRECT_ARGS.value

    monkeypatch.setattr(CommandBase, '_validate_beta_argument', _reject)
    cmd = _ProbePlusDocsCmd()
    assert (
        cmd._validate_arguments(argparse.Namespace(trestle_root=tmp_trestle_dir)) == CmdReturnCodes.INCORRECT_ARGS.value
    )
