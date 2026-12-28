# Copyright (C) 2026 Maciej Delmanowski <drybjed@gmail.com>
# Copyright (C) 2026 DebOps <https://debops.org/>
# SPDX-License-Identifier: GPL-3.0-or-later

"""Command handlers with stub projects and runners."""

from types import SimpleNamespace
from unittest import mock

import pytest

from debops.cli import print_error
import debops.cli.interpreter as cli_module
from debops.cli.interpreter import Interpreter
from debops.core.exceptions import NoDefaultViewException


def make_args(**kwargs):
    return SimpleNamespace(**kwargs)


def make_interpreter(config=None):
    return Interpreter(config if config is not None else mock.Mock(),
                       cwd="/shell/cwd")


def test_print_error_renders_multiline_reports(capsys):
    print_error("first line\nsecond line")

    err = capsys.readouterr().err
    assert err.startswith("Error: first line\n")
    assert "second line" in err


def test_print_error_strips_control_characters(capsys):
    print_error("bad \x1b]0;pwned\x07 name")

    err = capsys.readouterr().err
    assert "bad ]0;pwned name" in err
    assert "\x1b" not in err
    assert "\x07" not in err


def test_exec_runs_the_runner(monkeypatch):
    project = mock.Mock()
    runner = mock.Mock()
    runner.execute.return_value = 3
    monkeypatch.setattr(cli_module, "ProjectDir",
                        mock.Mock(return_value=project))
    runner_type = mock.Mock(return_value=runner)
    monkeypatch.setattr(cli_module, "AnsibleRunner", runner_type)
    interpreter = make_interpreter()
    args = make_args(project_dir=".", view="system", eval=False, bell=True,
                     accept=False, ansible_args=["all"])

    with pytest.raises(SystemExit) as caught:
        interpreter.do_exec(args)

    assert caught.value.code == 3
    runner_type.assert_called_once_with(project, ansible_args=["all"],
                                        bell=True, accept=False)
    runner.execute.assert_called_once_with()


def test_exec_eval_mode_delegates_to_the_runner(monkeypatch, capsys):
    project = mock.Mock()
    runner = mock.Mock()
    monkeypatch.setattr(cli_module, "ProjectDir",
                        mock.Mock(return_value=project))
    monkeypatch.setattr(cli_module, "AnsibleRunner",
                        mock.Mock(return_value=runner))
    interpreter = make_interpreter()

    with pytest.raises(SystemExit) as caught:
        interpreter.do_exec(make_args(project_dir=".", view="system",
                                      eval=True, bell=False,
                                      accept=False,
                                      ansible_args=["all"]))

    assert caught.value.code == 0
    runner.eval.assert_called_once_with()
    runner.execute.assert_not_called()


@pytest.mark.parametrize("exception", [
    NoDefaultViewException, ValueError, FileNotFoundError])
def test_exec_reports_a_runner_failure(monkeypatch, capsys, exception):
    project = mock.Mock()
    monkeypatch.setattr(cli_module, "ProjectDir",
                        mock.Mock(return_value=project))
    monkeypatch.setattr(cli_module, "AnsibleRunner",
                        mock.Mock(side_effect=exception("boom")))
    interpreter = make_interpreter()

    with pytest.raises(SystemExit) as caught:
        interpreter.do_exec(make_args(project_dir=".", view="system",
                                      eval=False, bell=False,
                                      accept=False,
                                      ansible_args=["all"]))

    assert caught.value.code == 1
    assert "Error: boom" in capsys.readouterr().err


def test_exec_reports_an_aborted_hook(monkeypatch, capsys):
    project = mock.Mock()
    runner = mock.Mock()
    runner.execute.side_effect = ChildProcessError(
            'Hook pre-exec aborted, not executing Ansible command')
    monkeypatch.setattr(cli_module, "ProjectDir",
                        mock.Mock(return_value=project))
    monkeypatch.setattr(cli_module, "AnsibleRunner", mock.Mock(return_value=runner))
    interpreter = make_interpreter()

    with pytest.raises(SystemExit) as caught:
        interpreter.do_exec(make_args(project_dir=".", view="system",
                                      eval=False, bell=False,
                                      accept=False,
                                      ansible_args=["all"]))

    assert caught.value.code == 1
    assert "Hook pre-exec aborted" in capsys.readouterr().err


def test_run_executes_the_playbooks(monkeypatch):
    project = mock.Mock()
    runner = mock.Mock()
    runner.execute.return_value = 0
    monkeypatch.setattr(cli_module, "ProjectDir",
                        mock.Mock(return_value=project))
    monkeypatch.setattr(cli_module, "AnsiblePlaybookRunner",
                        mock.Mock(return_value=runner))
    interpreter = make_interpreter()

    with pytest.raises(SystemExit) as caught:
        interpreter.do_run(make_args(project_dir=".", view="system",
                                     eval=False, bell=False,
                                     accept=False,
                                     ansible_args=["site.yml"],
                                     debug=False))

    assert caught.value.code == 0
    runner.execute.assert_called_once_with()


def test_run_reports_a_child_process_failure(monkeypatch, capsys):
    project = mock.Mock()
    runner = mock.Mock()
    runner.execute.side_effect = ChildProcessError("dirty working tree")
    monkeypatch.setattr(cli_module, "ProjectDir",
                        mock.Mock(return_value=project))
    monkeypatch.setattr(cli_module, "AnsiblePlaybookRunner",
                        mock.Mock(return_value=runner))
    interpreter = make_interpreter()

    with pytest.raises(SystemExit) as caught:
        interpreter.do_run(make_args(project_dir=".", view="system",
                                     eval=False, bell=False,
                                     accept=False,
                                     ansible_args=["site.yml"],
                                     debug=False))

    assert caught.value.code == 1
    assert "Error: dirty working tree" in capsys.readouterr().err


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
        interpreter.do_env(make_args(project_dir=".", view="system",
                                     command_args=["ls"], scope="local"))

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
        interpreter.do_env(make_args(project_dir=".", view="system",
                                     command_args=[], scope="full"))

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
        interpreter.do_env(make_args(project_dir=".", view="system",
                                     command_args=["ls"], scope="local"))

    assert caught.value.code == 1
    assert "Hook pre-env aborted" in capsys.readouterr().err


@pytest.mark.parametrize("exception", [IsADirectoryError, NotADirectoryError])
def test_exec_reports_a_project_failure(monkeypatch, capsys, exception):
    monkeypatch.setattr(cli_module, "ProjectDir",
                        mock.Mock(side_effect=exception("boom")))
    interpreter = make_interpreter()

    with pytest.raises(SystemExit) as caught:
        interpreter.do_exec(make_args(project_dir=".", view="system",
                                      eval=False, bell=False,
                                      accept=False))

    assert caught.value.code == 1
    assert "Error: boom" in capsys.readouterr().err


@pytest.mark.parametrize("exception", [
    IsADirectoryError, NotADirectoryError, ChildProcessError])
def test_run_reports_a_project_failure(monkeypatch, capsys, exception):
    monkeypatch.setattr(cli_module, "ProjectDir",
                        mock.Mock(side_effect=exception("boom")))
    interpreter = make_interpreter()

    with pytest.raises(SystemExit) as caught:
        interpreter.do_run(make_args(project_dir=".", view="system",
                                     eval=False, bell=False,
                                     accept=False))

    assert caught.value.code == 1
    assert "Error: boom" in capsys.readouterr().err


@pytest.mark.parametrize("exception", [
    NoDefaultViewException, ValueError, FileNotFoundError,
    ChildProcessError])
def test_run_reports_a_runner_failure(monkeypatch, capsys, exception):
    project = mock.Mock()
    monkeypatch.setattr(cli_module, "ProjectDir",
                        mock.Mock(return_value=project))
    monkeypatch.setattr(cli_module, "AnsiblePlaybookRunner",
                        mock.Mock(side_effect=exception("boom")))
    interpreter = make_interpreter()

    with pytest.raises(SystemExit) as caught:
        interpreter.do_run(make_args(project_dir=".", view="system",
                                     eval=False, bell=False,
                                     accept=False,
                                     ansible_args=["site.yml"],
                                     debug=False))

    assert caught.value.code == 1
    assert "Error: boom" in capsys.readouterr().err


def test_run_eval_mode_delegates_to_the_runner(monkeypatch):
    project = mock.Mock()
    runner = mock.Mock()
    monkeypatch.setattr(cli_module, "ProjectDir",
                        mock.Mock(return_value=project))
    monkeypatch.setattr(cli_module, "AnsiblePlaybookRunner",
                        mock.Mock(return_value=runner))
    interpreter = make_interpreter()

    with pytest.raises(SystemExit) as caught:
        interpreter.do_run(make_args(project_dir=".", view="system",
                                     eval=True, bell=False,
                                     accept=False,
                                     ansible_args=["site.yml"], debug=False))

    assert caught.value.code == 0
    runner.eval.assert_called_once_with()
    runner.execute.assert_not_called()


@pytest.mark.parametrize("exception", [IsADirectoryError, NotADirectoryError])
def test_env_reports_a_project_failure(monkeypatch, capsys, exception):
    monkeypatch.setattr(cli_module, "ProjectDir",
                        mock.Mock(side_effect=exception("boom")))
    interpreter = make_interpreter()

    with pytest.raises(SystemExit) as caught:
        interpreter.do_env(make_args(project_dir=".", view="system",
                                     command_args=[], scope="local"))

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
        interpreter.do_env(make_args(project_dir=".", view="system",
                                     command_args=[], scope="local"))

    assert caught.value.code == 1
    assert "Error: boom" in capsys.readouterr().err
