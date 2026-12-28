# Copyright (C) 2026 Maciej Delmanowski <drybjed@gmail.com>
# Copyright (C) 2026 DebOps <https://debops.org/>
# SPDX-License-Identifier: GPL-3.0-or-later

"""The command line entry point, driven as a subprocess.

These tests exercise the real ``python -m debops`` path, so the exit codes
and the argument handling are the ones a user sees.
"""

import json

import pytest


pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def isolate_project(monkeypatch):
    monkeypatch.delenv("ANSIBLE_CONFIG", raising=False)


def test_version_is_reported(run_debops):
    result = run_debops("--version")

    assert result.returncode == 0
    assert result.stdout.strip()


@pytest.mark.parametrize("argv, code, output, error", [
    (["--help"], 0, "debops <section>", ""),
    (["checklist", "--help"], 0, "debops checklist <command>", ""),
    (["project", "unknown"], 1, "debops project <command>", "unrecognized command"),
    (["checklist", "open"], 2, "", "usage: debops checklist open"),
    (["run", "--eval", "site.yml"], 1, "", "project directory not found"),
])
def test_cli_output_channels(run_debops, tmp_path, debops_env, argv, code,
                             output, error):
    result = run_debops(*argv, cwd=str(tmp_path), env=debops_env)

    assert result.returncode == code
    if output:
        assert output in result.stdout
    else:
        assert result.stdout == ""
    if error:
        assert error in result.stderr
    else:
        assert result.stderr == ""


def test_config_json_outside_project(run_debops, tmp_path, debops_env):
    result = run_debops("config", "get", "-vv", "--format", "json", "binaries",
                        cwd=str(tmp_path), env=debops_env)

    assert result.returncode == 0
    assert "ansible" in json.loads(result.stdout)
