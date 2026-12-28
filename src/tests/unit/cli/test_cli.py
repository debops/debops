# Copyright (C) 2026 Maciej Delmanowski <drybjed@gmail.com>
# Copyright (C) 2026 DebOps <https://debops.org/>
# SPDX-License-Identifier: GPL-3.0-or-later

"""Command handlers with stub projects and runners."""

from types import SimpleNamespace
from unittest import mock

import json
import logging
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


def test_config_list_lists_the_configuration(monkeypatch, capsys):
    project = mock.Mock()
    monkeypatch.setattr(cli_module, "ProjectDir",
                        mock.Mock(return_value=project))
    interpreter = make_interpreter()
    interpreter.config.config_list.return_value = [
        "# Configuration files:", "example"]

    interpreter.do_config_list(make_args(project_dir="."))

    interpreter.config.config_list.assert_called_once_with()
    assert "example" in capsys.readouterr().out


def test_config_list_works_outside_of_a_project(monkeypatch):
    monkeypatch.setattr(cli_module, "ProjectDir",
                        mock.Mock(side_effect=IsADirectoryError("not a dir")))
    interpreter = make_interpreter()
    interpreter.config.config_list.return_value = []

    interpreter.do_config_list(make_args(project_dir="."))

    interpreter.config.config_list.assert_called_once_with()


def test_config_get_prints_the_requested_keys(monkeypatch):
    project = mock.Mock()
    monkeypatch.setattr(cli_module, "ProjectDir",
                        mock.Mock(return_value=project))
    interpreter = make_interpreter()
    args = make_args(project_dir=".", key=["project.name", "project.type"],
                     format="json", keys=True, root=False,
                     show_origin=False, show_scope=False, raw=False)

    interpreter.do_config_get(args)

    interpreter.config.config_get_tree.assert_called_once_with(
        ["project.name", "project.type"], format="json", keys=True,
        root=False, show_origin=False, show_scope=False, raw=False)


def test_config_get_routes_the_negations_to_the_tree(monkeypatch):
    project = mock.Mock()
    monkeypatch.setattr(cli_module, "ProjectDir",
                        mock.Mock(return_value=project))
    interpreter = make_interpreter()
    args = make_args(project_dir=".", key=["views", "!views.system"],
                     format=None, keys=False, root=False,
                     show_origin=False, show_scope=False, raw=False)

    interpreter.do_config_get(args)

    interpreter.config.config_get_tree.assert_called_once_with(
        ["views", "!views.system"], format=None, keys=False, root=False,
        show_origin=False, show_scope=False, raw=False)


def test_config_get_single_key_does_not_reach_the_tree(monkeypatch):
    project = mock.Mock()
    monkeypatch.setattr(cli_module, "ProjectDir",
                        mock.Mock(return_value=project))
    interpreter = make_interpreter()
    args = make_args(project_dir=".", key=["syslog.level"],
                     format=None, keys=False, root=False,
                     show_origin=False, show_scope=False, raw=False)

    interpreter.do_config_get(args)

    interpreter.config.config_get_tree.assert_not_called()
    interpreter.config.config_get.assert_called_once_with(
        "syslog.level", format=None, keys=False, root=False,
        show_origin=False, show_scope=False, raw=False)


def test_config_get_tree_names_the_undefined_option(monkeypatch, capsys):
    """An undefined option of a multi-key request exits non-zero and
    names the option: a mistyped key must not fail silently."""
    from debops.core.exceptions import OptionNotFoundError
    project = mock.Mock()
    monkeypatch.setattr(cli_module, "ProjectDir",
                        mock.Mock(return_value=project))
    interpreter = make_interpreter()
    interpreter.config.config_get_tree.side_effect = OptionNotFoundError(
        'The "tofu.mistyped" option is not defined in the DebOps '
        'configuration')

    args = make_args(project_dir=".", key=["tofu.mistyped", "ssh"],
                     format=None, keys=False, root=False,
                     show_origin=False, show_scope=False, raw=False)
    with pytest.raises(SystemExit):
        interpreter.do_config_get(args)

    err = capsys.readouterr().err
    assert 'tofu.mistyped' in err


def test_config_get_prints_the_whole_configuration(monkeypatch):
    monkeypatch.setattr(cli_module, "ProjectDir",
                        mock.Mock(side_effect=NotADirectoryError("nope")))
    interpreter = make_interpreter()

    interpreter.do_config_get(make_args(project_dir=".", key=None,
                                        format="unix", keys=False,
                                        root=False, show_origin=False,
                                        show_scope=False, raw=False))

    interpreter.config.config_get.assert_called_once_with(
        ".", format="unix", keys=False, root=False, show_origin=False,
        show_scope=False, raw=False)


def test_config_get_show_origin_flags(monkeypatch):
    project = mock.Mock()
    monkeypatch.setattr(cli_module, "ProjectDir",
                        mock.Mock(return_value=project))
    interpreter = make_interpreter()
    args = make_args(project_dir=".", key=["syslog.level"],
                     format="unix", keys=False, root=False,
                     show_origin=True, show_scope=True, raw=False)

    interpreter.do_config_get(args)

    interpreter.config.config_get.assert_called_once_with(
        "syslog.level", format="unix", keys=False, root=False,
        show_origin=True, show_scope=True, raw=False)


def test_config_set_writes_to_the_project_configuration(
        configuration, monkeypatch, tmp_path):
    project = mock.Mock()
    project.path = str(tmp_path)
    monkeypatch.setattr(cli_module, "ProjectDir",
                        mock.Mock(return_value=project))
    interpreter = make_interpreter(config=configuration)

    interpreter.do_config_set(make_args(project_dir=".", user=False,
                                        delete=False, key="syslog.level",
                                        values=["DEBUG"], type=None))

    path = (tmp_path / ".debops" / "conf.d" / "override" /
            "99_config_set.json")
    assert json.loads(path.read_text()) == {"syslog": {"level": "DEBUG"}}


def test_config_set_writes_to_the_user_configuration(
        configuration, monkeypatch, tmp_path):
    monkeypatch.setattr(cli_module, "ProjectDir",
                        mock.Mock(side_effect=NotADirectoryError("nope")))
    monkeypatch.setattr(cli_module, "xdg_config_home", str(tmp_path))
    interpreter = make_interpreter(config=configuration)

    interpreter.do_config_set(make_args(project_dir=".", user=False,
                                        delete=False, key="syslog.level",
                                        values=["DEBUG"], type=None))

    path = (tmp_path / "debops" / "conf.d" / "override" /
            "99_config_set.json")
    assert json.loads(path.read_text()) == {"syslog": {"level": "DEBUG"}}


def test_config_set_user_flag_skips_the_project_resolution(
        configuration, monkeypatch, tmp_path):
    project_dir_mock = mock.Mock(side_effect=AssertionError("called"))
    monkeypatch.setattr(cli_module, "ProjectDir", project_dir_mock)
    monkeypatch.setattr(cli_module, "xdg_config_home", str(tmp_path))
    interpreter = make_interpreter(config=configuration)

    interpreter.do_config_set(make_args(project_dir=".", user=True,
                                        delete=False, key="syslog.level",
                                        values=["DEBUG"], type=None))

    project_dir_mock.assert_not_called()
    path = (tmp_path / "debops" / "conf.d" / "override" /
            "99_config_set.json")
    assert json.loads(path.read_text()) == {"syslog": {"level": "DEBUG"}}


def test_config_set_deletes_from_the_project_configuration(
        configuration, monkeypatch, tmp_path):
    project = mock.Mock()
    project.path = str(tmp_path)
    monkeypatch.setattr(cli_module, "ProjectDir",
                        mock.Mock(return_value=project))
    option_file = (tmp_path / ".debops" / "conf.d" /
                   "override" / "99_config_set.json")
    option_file.parent.mkdir(parents=True)
    option_file.write_text('{"syslog": {"level": "DEBUG", '
                           '"facility": "user"}}\n')
    interpreter = make_interpreter(config=configuration)

    interpreter.do_config_set(make_args(project_dir=".", user=False,
                                        delete=True, key="syslog.level",
                                        values=None, type=None))

    assert json.loads(option_file.read_text()) == {
        "syslog": {"facility": "user"}}


def test_config_set_reports_errors(configuration, monkeypatch, tmp_path,
                                   capsys):
    monkeypatch.setattr(cli_module, "ProjectDir",
                        mock.Mock(side_effect=NotADirectoryError("nope")))
    monkeypatch.setattr(cli_module, "xdg_config_home", str(tmp_path))
    interpreter = make_interpreter(config=configuration)

    with pytest.raises(SystemExit):
        interpreter.do_config_set(make_args(project_dir=".", user=False,
                                            delete=False,
                                            key="myscript.retries",
                                            values=["5"], type=None))

    assert "custom options belong" in capsys.readouterr().err


def test_config_check_passes_a_clean_configuration(configuration, monkeypatch,
                                                   caplog):
    caplog.set_level(logging.NOTICE)
    monkeypatch.setattr(cli_module, "ProjectDir",
                        mock.Mock(side_effect=NotADirectoryError("nope")))
    interpreter = make_interpreter(config=configuration)

    interpreter.do_config_check(make_args(project_dir=".", strict=False))

    assert "The DebOps configuration is valid" in caplog.text


def test_config_check_fails_on_dropped_options(configuration, monkeypatch):
    configuration._violations.append(
        {"kind": "type", "file": "/etc/debops/conf.d/options.yml",
         "option": "syslog.port", "dropped": True,
         "message": "option 'syslog.port' must be of type integer, "
         "not str"})
    monkeypatch.setattr(cli_module, "ProjectDir",
                        mock.Mock(side_effect=NotADirectoryError("nope")))
    interpreter = make_interpreter(config=configuration)

    with pytest.raises(SystemExit) as excinfo:
        interpreter.do_config_check(make_args(project_dir=".",
                                              strict=False))

    assert excinfo.value.code == 1


def test_config_check_tolerates_unknown_options_by_default(
        configuration, monkeypatch, caplog):
    caplog.set_level(logging.NOTICE)
    configuration._violations.append(
        {"kind": "unknown", "file": "/etc/debops/conf.d/custom.yml",
         "option": "myscript", "dropped": False,
         "message": "unknown option 'myscript'"})
    monkeypatch.setattr(cli_module, "ProjectDir",
                        mock.Mock(side_effect=NotADirectoryError("nope")))
    interpreter = make_interpreter(config=configuration)

    interpreter.do_config_check(make_args(project_dir=".", strict=False))

    assert "The DebOps configuration is valid" in caplog.text


def test_config_check_strict_fails_on_unknown_options(configuration,
                                                      monkeypatch):
    configuration._violations.append(
        {"kind": "unknown", "file": "/etc/debops/conf.d/custom.yml",
         "option": "myscript", "dropped": False,
         "message": "unknown option 'myscript'"})
    monkeypatch.setattr(cli_module, "ProjectDir",
                        mock.Mock(side_effect=NotADirectoryError("nope")))
    interpreter = make_interpreter(config=configuration)

    with pytest.raises(SystemExit) as excinfo:
        interpreter.do_config_check(make_args(project_dir=".",
                                              strict=True))

    assert excinfo.value.code == 1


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


def test_config_get_names_the_undefined_option(monkeypatch, capsys):
    """An undefined option exits non-zero and names the option: a
    mistyped key -- or an option consumed as one -- must not fail
    silently."""
    from debops.core.exceptions import OptionNotFoundError
    project = mock.Mock()
    monkeypatch.setattr(cli_module, "ProjectDir",
                        mock.Mock(return_value=project))
    interpreter = make_interpreter()
    interpreter.config.config_get.side_effect = OptionNotFoundError(
        "not defined")

    args = make_args(project_dir=".", key=["tofu.mistyped"],
                     format=None, keys=False, root=False,
                     show_origin=False, show_scope=False, raw=False)
    with pytest.raises(SystemExit):
        interpreter.do_config_get(args)

    err = capsys.readouterr().err
    assert "The option 'tofu.mistyped' is not defined" in err


def test_config_get_undefined_option_prints_empty_json(monkeypatch,
                                                       capsys):
    """The json consumers of the undefined-option path keep their
    contract: the empty object on stdout, no error on stderr, the
    non-zero exit."""
    from debops.core.exceptions import OptionNotFoundError
    project = mock.Mock()
    monkeypatch.setattr(cli_module, "ProjectDir",
                        mock.Mock(return_value=project))
    interpreter = make_interpreter()
    interpreter.config.config_get.side_effect = OptionNotFoundError(
        "not defined")

    args = make_args(project_dir=".", key=["tofu.mistyped"],
                     format="json", keys=False, root=False,
                     show_origin=False, show_scope=False, raw=False)
    with pytest.raises(SystemExit):
        interpreter.do_config_get(args)

    captured = capsys.readouterr()
    assert captured.out.strip() == "{}"
    assert captured.err == ""


def test_config_set_warns_when_the_value_is_shadowed(
        configuration, tmp_path, caplog, monkeypatch):
    """A file of the override directory which sorts after the managed
    one shadows the value 'debops config set' just wrote: the command
    names it, so the set does not fail silently."""
    directory = tmp_path / ".debops" / "conf.d"
    (directory / "override").mkdir(parents=True)
    (directory / "override" / "z-late.toml").write_text(
        "[syslog]\nport = 514\n")
    project = mock.Mock(path=str(tmp_path))
    monkeypatch.setattr(cli_module, "ProjectDir",
                        mock.Mock(return_value=project))
    configuration.merge({"config": {
        "override_filename": "override/99_config_set.json"}})
    interpreter = make_interpreter(config=configuration)

    args = make_args(project_dir=str(tmp_path), key="syslog.port",
                     values=["514"], delete=False, type=None,
                     user=False)
    with caplog.at_level(logging.WARNING):
        interpreter.do_config_set(args)

    assert "shadowed by" in caplog.text
    assert "z-late.toml" in caplog.text


def test_config_set_is_silent_without_a_shadow(
        configuration, tmp_path, caplog, monkeypatch):
    """The set without a shadowing file stays silent: the warning
    fires only when another file actually wins."""
    project = mock.Mock(path=str(tmp_path))
    monkeypatch.setattr(cli_module, "ProjectDir",
                        mock.Mock(return_value=project))
    configuration.merge({"config": {
        "override_filename": "override/99_config_set.json"}})
    interpreter = make_interpreter(config=configuration)

    args = make_args(project_dir=str(tmp_path), key="syslog.port",
                     values=["514"], delete=False, type=None,
                     user=False)
    with caplog.at_level(logging.WARNING):
        interpreter.do_config_set(args)

    assert "shadowed by" not in caplog.text
