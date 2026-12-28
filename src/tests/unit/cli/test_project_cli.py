# Copyright (C) 2026 Maciej Delmanowski <drybjed@gmail.com>
# Copyright (C) 2026 DebOps <https://debops.org/>
# SPDX-License-Identifier: GPL-3.0-or-later

"""Command handlers with stub projects and runners."""

from types import SimpleNamespace
from unittest import mock

import logging
import pytest

import debops.cli.project as cli_module
from debops.cli.interpreter import Interpreter
from debops.core.exceptions import InventorySpecError, NoDefaultViewException


def make_interpreter(config=None):
    return Interpreter(config if config is not None else mock.Mock(),
                       cwd="/shell/cwd")


def test_project_init_creates_the_project(monkeypatch):
    project = mock.Mock()
    monkeypatch.setattr(cli_module, "ProjectDir",
                        mock.Mock(return_value=project))
    monkeypatch.setattr(cli_module, "ProjectVenv", mock.Mock())
    interpreter = make_interpreter()
    args = SimpleNamespace(project_dir="/tmp/example", type="legacy",
                           default_view="system", venv=False, requirements=True,
                           git=True, encrypt=None, keys=None, spec_sources=None,
                           allow_io=False, dry_run=False, force=False,
                           graph=False, list=False, host=None, ssh=False,
                           tofu=False, pre_commit=False)

    cli_module.do_project_init(interpreter, args)

    cli_module.ProjectDir.assert_called_once_with(
        path="/tmp/example", config=interpreter.config, cwd="/shell/cwd",
        project_type="legacy", create=True, encrypt=None, keys=None)
    project.create.assert_called_once_with(
        git_repo=True, venv=False, requirements=True,
        default_view="system", spec_sources=None, allow_io=False,
        dry_run=False, force=False, inspect_mode=None, inspect_host=None, ssh=False)
    cli_module.ProjectVenv.assert_not_called()


def test_project_init_installs_the_virtual_environment(monkeypatch):
    project = mock.Mock()
    monkeypatch.setattr(cli_module, "ProjectDir",
                        mock.Mock(return_value=project))
    venv = mock.Mock()
    projectvenv_type = mock.Mock(return_value=venv)
    monkeypatch.setattr(cli_module, "ProjectVenv", projectvenv_type)
    interpreter = make_interpreter()
    args = SimpleNamespace(project_dir="/tmp/example", type="modern",
                           default_view="system", venv=True, requirements=True,
                           git=True, encrypt=None, keys=None, spec_sources=None,
                           allow_io=False, dry_run=False, force=False,
                           graph=False, list=False, host=None, ssh=False,
                           tofu=False, pre_commit=False)

    cli_module.do_project_init(interpreter, args)

    projectvenv_type.assert_called_once_with(project)
    venv.install.assert_called_once_with()


def test_project_init_skips_the_venv_install_without_requirements(monkeypatch):
    project = mock.Mock()
    monkeypatch.setattr(cli_module, "ProjectDir",
                        mock.Mock(return_value=project))
    projectvenv_type = mock.Mock()
    monkeypatch.setattr(cli_module, "ProjectVenv", projectvenv_type)
    interpreter = make_interpreter()
    args = SimpleNamespace(project_dir="/tmp/example", type="modern",
                           default_view="system", venv=True, requirements=False,
                           git=True, encrypt=None, keys=None, spec_sources=None,
                           allow_io=False, dry_run=False, force=False,
                           graph=False, list=False, host=None, ssh=False,
                           tofu=False, pre_commit=False)

    cli_module.do_project_init(interpreter, args)

    project.create.assert_called_once_with(
        git_repo=True, venv=True, requirements=False,
        default_view="system", spec_sources=None, allow_io=False,
        dry_run=False, force=False, inspect_mode=None, inspect_host=None, ssh=False)
    projectvenv_type.assert_not_called()


@pytest.mark.parametrize("action", ["install", "upgrade", "recreate"])
def test_project_venv_runs_the_scoped_actions(monkeypatch, action):
    project = mock.Mock()
    venv = mock.Mock()
    monkeypatch.setattr(cli_module, "ProjectDir",
                        mock.Mock(return_value=project))
    monkeypatch.setattr(cli_module, "ProjectVenv",
                        mock.Mock(return_value=venv))
    interpreter = make_interpreter()
    args = SimpleNamespace(project_dir=".", action=action, scope="python")

    cli_module.do_project_venv(interpreter, args)

    getattr(venv, action).assert_called_once_with(scope="python")


def test_project_venv_enable_enables_the_project(monkeypatch):
    project = mock.Mock()
    monkeypatch.setattr(cli_module, "ProjectDir",
                        mock.Mock(return_value=project))
    projectvenv_type = mock.Mock()
    monkeypatch.setattr(cli_module, "ProjectVenv", projectvenv_type)
    interpreter = make_interpreter()

    args = SimpleNamespace(project_dir=".", action="enable",
                           scope="all")
    cli_module.do_project_venv(interpreter, args)

    project.enable_venv.assert_called_once_with(scope="all")
    projectvenv_type.assert_not_called()


def test_project_venv_enable_reports_a_failure(monkeypatch, capsys):
    project = mock.Mock()
    project.enable_venv.side_effect = ValueError("boom")
    monkeypatch.setattr(cli_module, "ProjectDir",
                        mock.Mock(return_value=project))
    interpreter = make_interpreter()

    with pytest.raises(SystemExit) as caught:
        args = SimpleNamespace(project_dir=".",
                               action="enable", scope="all")
        cli_module.do_project_venv(interpreter, args)

    assert caught.value.code == 1
    assert "Error: boom" in capsys.readouterr().err


def test_project_venv_freezes_the_requirements(monkeypatch):
    project = mock.Mock()
    venv = mock.Mock()
    monkeypatch.setattr(cli_module, "ProjectDir",
                        mock.Mock(return_value=project))
    monkeypatch.setattr(cli_module, "ProjectVenv",
                        mock.Mock(return_value=venv))
    interpreter = make_interpreter()

    args = SimpleNamespace(project_dir=".", action="freeze",
                           scope="all")
    cli_module.do_project_venv(interpreter, args)

    venv.freeze.assert_called_once_with(scope="all")


def test_project_venv_reports_a_failure(monkeypatch, capsys):
    monkeypatch.setattr(cli_module, "ProjectDir",
                        mock.Mock(side_effect=ValueError("boom")))
    interpreter = make_interpreter()

    with pytest.raises(SystemExit) as caught:
        args = SimpleNamespace(project_dir=".",
                               action="install", scope="all")
        cli_module.do_project_venv(interpreter, args)

    assert caught.value.code == 1
    assert "Error: boom" in capsys.readouterr().err


@pytest.mark.parametrize("exception", [
    IsADirectoryError, NotADirectoryError, PermissionError,
    InventorySpecError, FileNotFoundError, ChildProcessError, ValueError])
def test_project_init_reports_a_failure(monkeypatch, capsys, exception):
    monkeypatch.setattr(cli_module, "ProjectDir",
                        mock.Mock(side_effect=exception("boom")))
    interpreter = make_interpreter()

    with pytest.raises(SystemExit) as caught:
        args = SimpleNamespace(
            project_dir="/tmp/example", type="legacy", default_view="system",
            encrypt=None, keys=None, ssh=False)
        cli_module.do_project_init(interpreter, args)

    assert caught.value.code == 1
    assert "Error: boom" in capsys.readouterr().err


def test_project_refresh_refreshes_the_project(monkeypatch):
    project = mock.Mock()
    monkeypatch.setattr(cli_module, "ProjectDir",
                        mock.Mock(return_value=project))
    interpreter = make_interpreter()

    args = SimpleNamespace(
        project_dir=".", view="system", spec_sources=None, allow_io=False,
        dry_run=False, force=False, graph=False, list=False, host=None)
    cli_module.do_project_refresh(interpreter, args)

    project.refresh.assert_called_once_with(
        spec_sources=None, allow_io=False, dry_run=False, force=False,
        inspect_mode=None, inspect_host=None)


def test_project_lock_locks_the_project(monkeypatch):
    project = mock.Mock()
    monkeypatch.setattr(cli_module, "ProjectDir",
                        mock.Mock(return_value=project))
    interpreter = make_interpreter()

    args = SimpleNamespace(project_dir=".", view="system")
    cli_module.do_project_lock(interpreter, args)

    project.lock.assert_called_once_with()


def test_project_lock_reports_a_missing_default_view(monkeypatch, capsys):
    project = mock.Mock()
    project.lock.side_effect = NoDefaultViewException("no view")
    monkeypatch.setattr(cli_module, "ProjectDir",
                        mock.Mock(return_value=project))
    interpreter = make_interpreter()

    with pytest.raises(SystemExit) as caught:
        args = SimpleNamespace(project_dir=".", view="system")
        cli_module.do_project_lock(interpreter, args)

    assert caught.value.code == 1
    assert "Error: no view" in capsys.readouterr().err


def test_project_unlock_unlocks_the_project(monkeypatch):
    project = mock.Mock()
    monkeypatch.setattr(cli_module, "ProjectDir",
                        mock.Mock(return_value=project))
    interpreter = make_interpreter()

    args = SimpleNamespace(project_dir=".", view="system")
    cli_module.do_project_unlock(interpreter, args)

    project.unlock.assert_called_once_with()


def test_project_mkview_creates_the_view(monkeypatch):
    project = mock.Mock()
    monkeypatch.setattr(cli_module, "ProjectDir",
                        mock.Mock(return_value=project))
    interpreter = make_interpreter()

    args = SimpleNamespace(
        project_dir=".", new_view="webservers", encrypt=None, keys=None,
        ssh=False)
    cli_module.do_project_mkview(interpreter, args)

    project.mkview.assert_called_once_with(view="webservers", ssh=False)


def test_project_commit_commits_interactively(monkeypatch):
    project = mock.Mock()
    monkeypatch.setattr(cli_module, "ProjectDir",
                        mock.Mock(return_value=project))
    interpreter = make_interpreter()

    args = SimpleNamespace(project_dir=".")
    cli_module.do_project_commit(interpreter, args)

    project.commit.assert_called_once_with(interactive=True)


def test_project_refresh_reports_a_failure(monkeypatch, capsys):
    monkeypatch.setattr(cli_module, "ProjectDir",
                        mock.Mock(side_effect=ValueError("boom")))
    interpreter = make_interpreter()

    with pytest.raises(SystemExit) as caught:
        args = SimpleNamespace(project_dir=".",
                               view="system")
        cli_module.do_project_refresh(interpreter, args)

    assert caught.value.code == 1
    assert "Error: boom" in capsys.readouterr().err


@pytest.mark.parametrize("exception", [
    IsADirectoryError, NotADirectoryError, PermissionError,
    ChildProcessError])
def test_project_lock_reports_a_project_failure(monkeypatch, capsys,
                                                exception):
    monkeypatch.setattr(cli_module, "ProjectDir",
                        mock.Mock(side_effect=exception("boom")))
    interpreter = make_interpreter()

    with pytest.raises(SystemExit) as caught:
        args = SimpleNamespace(project_dir=".", view="system")
        cli_module.do_project_lock(interpreter, args)

    assert caught.value.code == 1
    assert "Error: boom" in capsys.readouterr().err


def test_project_unlock_reports_a_missing_default_view(monkeypatch, capsys):
    project = mock.Mock()
    project.unlock.side_effect = NoDefaultViewException("no view")
    monkeypatch.setattr(cli_module, "ProjectDir",
                        mock.Mock(return_value=project))
    interpreter = make_interpreter()

    with pytest.raises(SystemExit) as caught:
        args = SimpleNamespace(project_dir=".",
                               view="system")
        cli_module.do_project_unlock(interpreter, args)

    assert caught.value.code == 1
    assert "Error: no view" in capsys.readouterr().err


@pytest.mark.parametrize("exception", [
    IsADirectoryError, NotADirectoryError, PermissionError,
    ChildProcessError])
def test_project_unlock_reports_a_project_failure(monkeypatch, capsys,
                                                  exception):
    monkeypatch.setattr(cli_module, "ProjectDir",
                        mock.Mock(side_effect=exception("boom")))
    interpreter = make_interpreter()

    with pytest.raises(SystemExit) as caught:
        args = SimpleNamespace(project_dir=".",
                               view="system")
        cli_module.do_project_unlock(interpreter, args)

    assert caught.value.code == 1
    assert "Error: boom" in capsys.readouterr().err


def test_project_mkview_reports_a_failure(monkeypatch, capsys):
    monkeypatch.setattr(cli_module, "ProjectDir",
                        mock.Mock(side_effect=ValueError("boom")))
    interpreter = make_interpreter()

    with pytest.raises(SystemExit) as caught:
        args = SimpleNamespace(
            project_dir=".", new_view="webservers", encrypt=None, keys=None)
        cli_module.do_project_mkview(interpreter, args)

    assert caught.value.code == 1
    assert "Error: boom" in capsys.readouterr().err


def test_project_commit_reports_a_failure(monkeypatch, capsys):
    monkeypatch.setattr(cli_module, "ProjectDir",
                        mock.Mock(side_effect=PermissionError("boom")))
    interpreter = make_interpreter()

    with pytest.raises(SystemExit) as caught:
        args = SimpleNamespace(project_dir=".")
        cli_module.do_project_commit(interpreter, args)

    assert caught.value.code == 1
    assert "Error: boom" in capsys.readouterr().err


def test_project_init_creates_the_tofu_view(monkeypatch):
    """The '--tofu' option creates the OpenTofu view of the default
    view after the project is created: a fresh project open, the
    seeded dependency sets and the plain store when no encryption
    decision was made -- silently, the refusals belong to the
    existing projects and 'debops tofu mkview'."""
    project = mock.Mock()
    fresh = mock.Mock()
    monkeypatch.setattr(cli_module, "ProjectDir",
                        mock.Mock(side_effect=[project, fresh]))
    create_view = mock.Mock()
    monkeypatch.setattr(cli_module, "create_view", create_view)
    monkeypatch.setattr(cli_module, "resolve_providers",
                        mock.Mock(return_value=["lxc/incus"]))
    monkeypatch.setattr(cli_module, "resolve_modules",
                        mock.Mock(return_value={}))
    interpreter = make_interpreter()
    args = SimpleNamespace(project_dir="/tmp/example", type="modern",
                           default_view="system", venv=False, requirements=True,
                           git=True, encrypt=None, keys=None, spec_sources=None,
                           allow_io=False, dry_run=False, force=False,
                           graph=False, list=False, host=None, ssh=False,
                           tofu=True, pre_commit=False)

    cli_module.do_project_init(interpreter, args)

    assert cli_module.ProjectDir.call_args_list[1] == mock.call(
        path="/tmp/example", config=interpreter.config,
        cwd="/shell/cwd", view="system")
    create_view.assert_called_once_with(
        fresh, "system", providers=["lxc/incus"], modules={},
        encrypt="plain", keys=None)


def test_project_init_carries_the_encryption_decision(monkeypatch):
    """The '--encrypt' decision of the initialization carries over to
    the view's store: 'git-crypt' joins the repository-wide store
    with the '--keys' recipients, the '--tofu' option adds no
    encryption decision of its own."""
    project = mock.Mock()
    fresh = mock.Mock()
    monkeypatch.setattr(cli_module, "ProjectDir",
                        mock.Mock(side_effect=[project, fresh]))
    create_view = mock.Mock()
    monkeypatch.setattr(cli_module, "create_view", create_view)
    monkeypatch.setattr(cli_module, "resolve_providers", mock.Mock())
    monkeypatch.setattr(cli_module, "resolve_modules", mock.Mock())
    interpreter = make_interpreter()
    args = SimpleNamespace(project_dir="/tmp/example", type="modern",
                           default_view="system", venv=False, requirements=True,
                           git=True, encrypt="git-crypt", keys="a@example.com",
                           spec_sources=None, allow_io=False, dry_run=False,
                           force=False, graph=False, list=False, host=None,
                           ssh=False, tofu=True, pre_commit=False)

    cli_module.do_project_init(interpreter, args)

    create_view.assert_called_once_with(
        fresh, "system", providers=mock.ANY, modules=mock.ANY,
        encrypt="git-crypt", keys="a@example.com")


def test_project_init_refuses_the_failed_view_creation(
        monkeypatch, capsys):
    """A failed view creation fails the initialization: the operator
    explicitly asked for the view."""
    project = mock.Mock()
    fresh = mock.Mock()
    monkeypatch.setattr(cli_module, "ProjectDir",
                        mock.Mock(side_effect=[project, fresh]))
    monkeypatch.setattr(cli_module, "create_view",
                        mock.Mock(side_effect=ValueError(
                            "the view 'system' already exists")))
    monkeypatch.setattr(cli_module, "resolve_providers", mock.Mock())
    monkeypatch.setattr(cli_module, "resolve_modules", mock.Mock())
    interpreter = make_interpreter()
    args = SimpleNamespace(project_dir="/tmp/example", type="modern",
                           default_view="system", venv=False, requirements=True,
                           git=True, encrypt="git-crypt", keys=None,
                           spec_sources=None, allow_io=False, dry_run=False,
                           force=False, graph=False, list=False, host=None,
                           ssh=False, tofu=True, pre_commit=False)

    with pytest.raises(SystemExit) as exc:
        cli_module.do_project_init(interpreter, args)

    assert exc.value.code == 1
    assert 'already exists' in capsys.readouterr().err


def test_project_init_installs_the_pre_commit_hook(monkeypatch, caplog,
                                                   capsys):
    """The '--pre-commit' option runs 'pre-commit install' in the
    project directory; the tool's own output reports the hook path."""
    project = mock.Mock()
    monkeypatch.setattr(cli_module, "ProjectDir",
                        mock.Mock(return_value=project))
    result = mock.Mock(returncode=0,
                       stdout="pre-commit installed at .git/hooks/pre-commit\n",
                       stderr="")
    run = mock.Mock(return_value=result)
    monkeypatch.setattr(cli_module.subprocess, "run", run)
    interpreter = make_interpreter()
    args = SimpleNamespace(project_dir="/tmp/example", type="modern",
                           default_view="system", venv=False, requirements=True,
                           git=True, encrypt=None, keys=None, spec_sources=None,
                           allow_io=False, dry_run=False, force=False,
                           graph=False, list=False, host=None, ssh=False,
                           tofu=False, pre_commit=True)

    with caplog.at_level(logging.INFO):
        cli_module.do_project_init(interpreter, args)

    run.assert_called_once_with(["pre-commit", "install"],
                                cwd="/tmp/example",
                                capture_output=True, text=True)
    assert '.git/hooks/pre-commit' in capsys.readouterr().out
    assert 'installed' in caplog.text


def test_project_init_skips_the_hook_without_the_tool(monkeypatch, caplog):
    """A missing 'pre-commit' binary notices and skips: the hook
    engages when the operator installs the tool and runs the install
    by hand."""
    project = mock.Mock()
    monkeypatch.setattr(cli_module, "ProjectDir",
                        mock.Mock(return_value=project))
    run = mock.Mock(side_effect=FileNotFoundError("pre-commit"))
    monkeypatch.setattr(cli_module.subprocess, "run", run)
    interpreter = make_interpreter()
    args = SimpleNamespace(project_dir="/tmp/example", type="modern",
                           default_view="system", venv=False, requirements=True,
                           git=True, encrypt=None, keys=None, spec_sources=None,
                           allow_io=False, dry_run=False, force=False,
                           graph=False, list=False, host=None, ssh=False,
                           tofu=False, pre_commit=True)

    with caplog.at_level(logging.INFO):
        cli_module.do_project_init(interpreter, args)

    run.assert_called_once()
    assert 'not on the PATH' in caplog.text


def test_project_init_skips_the_hook_without_the_git_repository(
        monkeypatch, caplog):
    """The '--no-git' option leaves no repository for the hook to
    attach to: the install is skipped with the way out named."""
    project = mock.Mock()
    monkeypatch.setattr(cli_module, "ProjectDir",
                        mock.Mock(return_value=project))
    run = mock.Mock()
    monkeypatch.setattr(cli_module.subprocess, "run", run)
    interpreter = make_interpreter()
    args = SimpleNamespace(project_dir="/tmp/example", type="modern",
                           default_view="system", venv=False, requirements=True,
                           git=False, encrypt=None, keys=None, spec_sources=None,
                           allow_io=False, dry_run=False, force=False,
                           graph=False, list=False, host=None, ssh=False,
                           tofu=False, pre_commit=True)

    with caplog.at_level(logging.INFO):
        cli_module.do_project_init(interpreter, args)

    run.assert_not_called()
    assert 'without a git repository' in caplog.text


def test_project_init_notices_the_failed_hook_install(monkeypatch, caplog):
    """A failed 'pre-commit install' reports the tool's output and
    skips: the initialization does not fail over the optional
    development tool."""
    project = mock.Mock()
    monkeypatch.setattr(cli_module, "ProjectDir",
                        mock.Mock(return_value=project))
    result = mock.Mock(returncode=1, stdout="", stderr="cyclic dependency\n")
    monkeypatch.setattr(cli_module.subprocess, "run",
                        mock.Mock(return_value=result))
    interpreter = make_interpreter()
    args = SimpleNamespace(project_dir="/tmp/example", type="modern",
                           default_view="system", venv=False, requirements=True,
                           git=True, encrypt=None, keys=None, spec_sources=None,
                           allow_io=False, dry_run=False, force=False,
                           graph=False, list=False, host=None, ssh=False,
                           tofu=False, pre_commit=True)

    with caplog.at_level(logging.INFO):
        cli_module.do_project_init(interpreter, args)

    assert 'cyclic dependency' in caplog.text
