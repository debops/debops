# Copyright (C) 2026 Maciej Delmanowski <drybjed@gmail.com>
# Copyright (C) 2026 DebOps <https://debops.org/>
# SPDX-License-Identifier: GPL-3.0-or-later

"""Command handlers with stub projects and runners."""

from types import SimpleNamespace
from unittest import mock

import pytest

import debops.cli.ansible as cli_module
from debops.cli.interpreter import Interpreter
from debops.core.exceptions import NoDefaultViewException


def make_interpreter(config=None):
    return Interpreter(config if config is not None else mock.Mock(),
                       cwd="/shell/cwd")


def test_exec_runs_the_runner(monkeypatch):
    project = mock.Mock()
    runner = mock.Mock()
    runner.execute.return_value = 3
    monkeypatch.setattr(cli_module, "ProjectDir",
                        mock.Mock(return_value=project))
    runner_type = mock.Mock(return_value=runner)
    monkeypatch.setattr(cli_module, "AnsibleRunner", runner_type)
    interpreter = make_interpreter()
    args = SimpleNamespace(project_dir=".", view="system", eval=False, bell=True,
                           accept=False, ansible_args=["all"])

    with pytest.raises(SystemExit) as caught:
        cli_module.do_exec(interpreter, args)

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
        args = SimpleNamespace(project_dir=".", view="system",
                               eval=True, bell=False,
                               accept=False,
                               ansible_args=["all"])
        cli_module.do_exec(interpreter, args)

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
        args = SimpleNamespace(project_dir=".", view="system",
                               eval=False, bell=False,
                               accept=False,
                               ansible_args=["all"])
        cli_module.do_exec(interpreter, args)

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
        args = SimpleNamespace(project_dir=".", view="system",
                               eval=False, bell=False,
                               accept=False,
                               ansible_args=["all"])
        cli_module.do_exec(interpreter, args)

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
        args = SimpleNamespace(project_dir=".", view="system",
                               eval=False, bell=False,
                               accept=False,
                               ansible_args=["site.yml"],
                               debug=False)
        cli_module.do_run(interpreter, args)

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
        args = SimpleNamespace(project_dir=".", view="system",
                               eval=False, bell=False,
                               accept=False,
                               ansible_args=["site.yml"],
                               debug=False)
        cli_module.do_run(interpreter, args)

    assert caught.value.code == 1
    assert "Error: dirty working tree" in capsys.readouterr().err


@pytest.mark.parametrize("exception", [IsADirectoryError, NotADirectoryError])
def test_exec_reports_a_project_failure(monkeypatch, capsys, exception):
    monkeypatch.setattr(cli_module, "ProjectDir",
                        mock.Mock(side_effect=exception("boom")))
    interpreter = make_interpreter()

    with pytest.raises(SystemExit) as caught:
        args = SimpleNamespace(project_dir=".", view="system",
                               eval=False, bell=False,
                               accept=False)
        cli_module.do_exec(interpreter, args)

    assert caught.value.code == 1
    assert "Error: boom" in capsys.readouterr().err


@pytest.mark.parametrize("exception", [
    IsADirectoryError, NotADirectoryError, ChildProcessError])
def test_run_reports_a_project_failure(monkeypatch, capsys, exception):
    monkeypatch.setattr(cli_module, "ProjectDir",
                        mock.Mock(side_effect=exception("boom")))
    interpreter = make_interpreter()

    with pytest.raises(SystemExit) as caught:
        args = SimpleNamespace(project_dir=".", view="system",
                               eval=False, bell=False,
                               accept=False)
        cli_module.do_run(interpreter, args)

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
        args = SimpleNamespace(project_dir=".", view="system",
                               eval=False, bell=False,
                               accept=False,
                               ansible_args=["site.yml"],
                               debug=False)
        cli_module.do_run(interpreter, args)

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
        args = SimpleNamespace(project_dir=".", view="system",
                               eval=True, bell=False,
                               accept=False,
                               ansible_args=["site.yml"], debug=False)
        cli_module.do_run(interpreter, args)

    assert caught.value.code == 0
    runner.eval.assert_called_once_with()
    runner.execute.assert_not_called()
