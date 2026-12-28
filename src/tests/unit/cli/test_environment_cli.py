# Copyright (C) 2026 Maciej Delmanowski <drybjed@gmail.com>
# Copyright (C) 2026 DebOps <https://debops.org/>
# SPDX-License-Identifier: GPL-3.0-or-later

"""Command handlers with stub projects and runners."""

from types import SimpleNamespace
from unittest import mock

import pytest

import debops.cli.environment as cli_module
from debops.cli.interpreter import Interpreter
from debops.core.exceptions import NoDefaultViewException


def make_interpreter(config=None):
    return Interpreter(config if config is not None else mock.Mock(),
                       cwd="/shell/cwd")


def test_env_executes_the_command(monkeypatch):
    project = mock.Mock()
    runner = mock.Mock()
    runner.execute.return_value = 0
    monkeypatch.setattr(cli_module, "ProjectDir",
                        mock.Mock(return_value=project))
    monkeypatch.setattr(cli_module, "EnvRunner",
                        mock.Mock(return_value=runner))
    interpreter = make_interpreter()

    with pytest.raises(SystemExit) as caught:
        args = SimpleNamespace(project_dir=".", view="system",
                               command_args=["ls"], scope="local")
        cli_module.do_env(interpreter, args)

    assert caught.value.code == 0
    runner.execute.assert_called_once_with()
    runner.show_env.assert_not_called()


def test_env_shows_the_environment_without_a_command(monkeypatch, capsys):
    project = mock.Mock()
    runner = mock.Mock()
    runner.show_env.return_value = ["DEBOPS_TEST_VARIABLE=1"]
    monkeypatch.setattr(cli_module, "ProjectDir",
                        mock.Mock(return_value=project))
    monkeypatch.setattr(cli_module, "EnvRunner",
                        mock.Mock(return_value=runner))
    interpreter = make_interpreter()

    with pytest.raises(SystemExit) as caught:
        args = SimpleNamespace(project_dir=".", view="system",
                               command_args=[], scope="full")
        cli_module.do_env(interpreter, args)

    assert caught.value.code == 0
    runner.show_env.assert_called_once_with(scope="full")
    assert "DEBOPS_TEST_VARIABLE=1" in capsys.readouterr().out


def test_env_reports_an_aborted_hook(monkeypatch, capsys):
    project = mock.Mock()
    runner = mock.Mock()
    runner.execute.side_effect = ChildProcessError(
            'Hook pre-env aborted, not running command in environment')
    monkeypatch.setattr(cli_module, "ProjectDir",
                        mock.Mock(return_value=project))
    monkeypatch.setattr(cli_module, "EnvRunner", mock.Mock(return_value=runner))
    interpreter = make_interpreter()

    with pytest.raises(SystemExit) as caught:
        args = SimpleNamespace(project_dir=".", view="system",
                               command_args=["ls"], scope="local")
        cli_module.do_env(interpreter, args)

    assert caught.value.code == 1
    assert "Hook pre-env aborted" in capsys.readouterr().err


@pytest.mark.parametrize("exception", [IsADirectoryError, NotADirectoryError])
def test_env_reports_a_project_failure(monkeypatch, capsys, exception):
    monkeypatch.setattr(cli_module, "ProjectDir",
                        mock.Mock(side_effect=exception("boom")))
    interpreter = make_interpreter()

    with pytest.raises(SystemExit) as caught:
        args = SimpleNamespace(project_dir=".", view="system",
                               command_args=[], scope="local")
        cli_module.do_env(interpreter, args)

    assert caught.value.code == 1
    assert "Error: boom" in capsys.readouterr().err


@pytest.mark.parametrize("exception", [
    NoDefaultViewException, ValueError, FileNotFoundError])
def test_env_reports_a_runner_failure(monkeypatch, capsys, exception):
    project = mock.Mock()
    monkeypatch.setattr(cli_module, "ProjectDir",
                        mock.Mock(return_value=project))
    monkeypatch.setattr(cli_module, "EnvRunner",
                        mock.Mock(side_effect=exception("boom")))
    interpreter = make_interpreter()

    with pytest.raises(SystemExit) as caught:
        args = SimpleNamespace(project_dir=".", view="system",
                               command_args=[], scope="local")
        cli_module.do_env(interpreter, args)

    assert caught.value.code == 1
    assert "Error: boom" in capsys.readouterr().err
