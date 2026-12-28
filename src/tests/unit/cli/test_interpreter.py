# Copyright (C) 2026 Maciej Delmanowski <drybjed@gmail.com>
# Copyright (C) 2026 DebOps <https://debops.org/>
# SPDX-License-Identifier: GPL-3.0-or-later

"""Parse real command lines and stop at the handler boundary."""

from unittest import mock

import pytest

from debops.cli import checklist
from debops.cli import project
from debops.cli import config
from debops.cli import environment
from debops.cli import ansible
from debops.cli.interpreter import Interpreter
from debops.cli.subcommands import Subcommands


@pytest.mark.parametrize("argv, target, handler", [
    ("project init", project, "do_project_init"),
    ("project refresh", project, "do_project_refresh"),
    ("project lock", project, "do_project_lock"),
    ("project unlock", project, "do_project_unlock"),
    ("project mkview web", project, "do_project_mkview"),
    ("project commit", project, "do_project_commit"),
    ("project venv install", project, "do_project_venv"),
    ("checklist list", checklist, "do_checklist_list"),
    ("checklist open audit", checklist, "do_checklist_open"),
    ("checklist edit", checklist, "do_checklist_edit"),
    ("checklist commit", checklist, "do_checklist_commit"),
    ("checklist close", checklist, "do_checklist_close"),
    ("config list", config, "do_config_list"),
    ("config get", config, "do_config_get"),
    ("config set key value", config, "do_config_set"),
    ("config check", config, "do_config_check"),
    ("exec all", ansible, "do_exec"),
    ("run site", ansible, "do_run"),
    ("check site", ansible, "do_run"),
    ("env", environment, "do_env"),
    ("tofu plan", Interpreter, "do_tofu"),
    ("ssh web", Interpreter, "do_ssh_connect"),
    ("ssh config", Interpreter, "do_ssh_config"),
    ("ssh rescan web", Interpreter, "do_ssh_rescan"),
    ("scp src web:dst", Interpreter, "do_scp"),
    ("sftp web", Interpreter, "do_sftp"),
])
def test_dispatch(argv, target, handler):
    with mock.patch.object(target, handler, autospec=True, return_value=17) as run:
        parsed = Subcommands(["debops", *argv.split()])
        interpreter = Interpreter(mock.Mock(), cwd="/shell/cwd")
        run.assert_not_called()
        assert interpreter.dispatch(parsed) == 17
        run.assert_called_once_with(interpreter, parsed.args)
