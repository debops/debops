# Copyright (C) 2026 Maciej Delmanowski <drybjed@gmail.com>
# Copyright (C) 2026 DebOps <https://debops.org/>
# SPDX-License-Identifier: GPL-3.0-or-later

"""Command handlers with stub projects and runners."""

from types import SimpleNamespace
from unittest import mock

import json
import logging
import pytest

import debops.cli.config as cli_module
from debops.cli.interpreter import Interpreter


def make_interpreter(config=None):
    return Interpreter(config if config is not None else mock.Mock(),
                       cwd="/shell/cwd")


def test_config_list_lists_the_configuration(monkeypatch, capsys):
    project = mock.Mock()
    monkeypatch.setattr(cli_module, "ProjectDir",
                        mock.Mock(return_value=project))
    interpreter = make_interpreter()
    interpreter.config.config_list.return_value = [
        "# Configuration files:", "example"]

    args = SimpleNamespace(project_dir=".")
    cli_module.do_config_list(interpreter, args)

    interpreter.config.config_list.assert_called_once_with()
    assert "example" in capsys.readouterr().out


def test_config_list_works_outside_of_a_project(monkeypatch):
    monkeypatch.setattr(cli_module, "ProjectDir",
                        mock.Mock(side_effect=IsADirectoryError("not a dir")))
    interpreter = make_interpreter()
    interpreter.config.config_list.return_value = []

    args = SimpleNamespace(project_dir=".")
    cli_module.do_config_list(interpreter, args)

    interpreter.config.config_list.assert_called_once_with()


def test_config_get_prints_the_requested_keys(monkeypatch):
    project = mock.Mock()
    monkeypatch.setattr(cli_module, "ProjectDir",
                        mock.Mock(return_value=project))
    interpreter = make_interpreter()
    args = SimpleNamespace(project_dir=".", key=["project.name", "project.type"],
                           format="json", keys=True, root=False,
                           show_origin=False, show_scope=False, raw=False)

    cli_module.do_config_get(interpreter, args)

    interpreter.config.config_get_tree.assert_called_once_with(
        ["project.name", "project.type"], format="json", keys=True,
        root=False, show_origin=False, show_scope=False, raw=False)


def test_config_get_routes_the_negations_to_the_tree(monkeypatch):
    project = mock.Mock()
    monkeypatch.setattr(cli_module, "ProjectDir",
                        mock.Mock(return_value=project))
    interpreter = make_interpreter()
    args = SimpleNamespace(project_dir=".", key=["views", "!views.system"],
                           format=None, keys=False, root=False,
                           show_origin=False, show_scope=False, raw=False)

    cli_module.do_config_get(interpreter, args)

    interpreter.config.config_get_tree.assert_called_once_with(
        ["views", "!views.system"], format=None, keys=False, root=False,
        show_origin=False, show_scope=False, raw=False)


def test_config_get_single_key_does_not_reach_the_tree(monkeypatch):
    project = mock.Mock()
    monkeypatch.setattr(cli_module, "ProjectDir",
                        mock.Mock(return_value=project))
    interpreter = make_interpreter()
    args = SimpleNamespace(project_dir=".", key=["syslog.level"],
                           format=None, keys=False, root=False,
                           show_origin=False, show_scope=False, raw=False)

    cli_module.do_config_get(interpreter, args)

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

    args = SimpleNamespace(project_dir=".", key=["tofu.mistyped", "ssh"],
                           format=None, keys=False, root=False,
                           show_origin=False, show_scope=False, raw=False)
    with pytest.raises(SystemExit):
        cli_module.do_config_get(interpreter, args)

    err = capsys.readouterr().err
    assert 'tofu.mistyped' in err


def test_config_get_prints_the_whole_configuration(monkeypatch):
    monkeypatch.setattr(cli_module, "ProjectDir",
                        mock.Mock(side_effect=NotADirectoryError("nope")))
    interpreter = make_interpreter()

    args = SimpleNamespace(project_dir=".", key=None,
                           format="unix", keys=False,
                           root=False, show_origin=False,
                           show_scope=False, raw=False)
    cli_module.do_config_get(interpreter, args)

    interpreter.config.config_get.assert_called_once_with(
        ".", format="unix", keys=False, root=False, show_origin=False,
        show_scope=False, raw=False)


def test_config_get_show_origin_flags(monkeypatch):
    project = mock.Mock()
    monkeypatch.setattr(cli_module, "ProjectDir",
                        mock.Mock(return_value=project))
    interpreter = make_interpreter()
    args = SimpleNamespace(project_dir=".", key=["syslog.level"],
                           format="unix", keys=False, root=False,
                           show_origin=True, show_scope=True, raw=False)

    cli_module.do_config_get(interpreter, args)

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

    args = SimpleNamespace(project_dir=".", user=False,
                           delete=False, key="syslog.level",
                           values=["DEBUG"], type=None)
    cli_module.do_config_set(interpreter, args)

    path = (tmp_path / ".debops" / "conf.d" / "override" /
            "99_config_set.json")
    assert json.loads(path.read_text()) == {"syslog": {"level": "DEBUG"}}


def test_config_set_writes_to_the_user_configuration(
        configuration, monkeypatch, tmp_path):
    monkeypatch.setattr(cli_module, "ProjectDir",
                        mock.Mock(side_effect=NotADirectoryError("nope")))
    monkeypatch.setattr(cli_module, "xdg_config_home", str(tmp_path))
    interpreter = make_interpreter(config=configuration)

    args = SimpleNamespace(project_dir=".", user=False,
                           delete=False, key="syslog.level",
                           values=["DEBUG"], type=None)
    cli_module.do_config_set(interpreter, args)

    path = (tmp_path / "debops" / "conf.d" / "override" /
            "99_config_set.json")
    assert json.loads(path.read_text()) == {"syslog": {"level": "DEBUG"}}


def test_config_set_user_flag_skips_the_project_resolution(
        configuration, monkeypatch, tmp_path):
    project_dir_mock = mock.Mock(side_effect=AssertionError("called"))
    monkeypatch.setattr(cli_module, "ProjectDir", project_dir_mock)
    monkeypatch.setattr(cli_module, "xdg_config_home", str(tmp_path))
    interpreter = make_interpreter(config=configuration)

    args = SimpleNamespace(project_dir=".", user=True,
                           delete=False, key="syslog.level",
                           values=["DEBUG"], type=None)
    cli_module.do_config_set(interpreter, args)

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

    args = SimpleNamespace(project_dir=".", user=False,
                           delete=True, key="syslog.level",
                           values=None, type=None)
    cli_module.do_config_set(interpreter, args)

    assert json.loads(option_file.read_text()) == {
        "syslog": {"facility": "user"}}


def test_config_set_reports_errors(configuration, monkeypatch, tmp_path,
                                   capsys):
    monkeypatch.setattr(cli_module, "ProjectDir",
                        mock.Mock(side_effect=NotADirectoryError("nope")))
    monkeypatch.setattr(cli_module, "xdg_config_home", str(tmp_path))
    interpreter = make_interpreter(config=configuration)

    with pytest.raises(SystemExit):
        args = SimpleNamespace(project_dir=".", user=False,
                               delete=False,
                               key="myscript.retries",
                               values=["5"], type=None)
        cli_module.do_config_set(interpreter, args)

    assert "custom options belong" in capsys.readouterr().err


def test_config_check_passes_a_clean_configuration(configuration, monkeypatch,
                                                   caplog):
    caplog.set_level(logging.NOTICE)
    monkeypatch.setattr(cli_module, "ProjectDir",
                        mock.Mock(side_effect=NotADirectoryError("nope")))
    interpreter = make_interpreter(config=configuration)

    args = SimpleNamespace(project_dir=".", strict=False)
    cli_module.do_config_check(interpreter, args)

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
        args = SimpleNamespace(project_dir=".",
                               strict=False)
        cli_module.do_config_check(interpreter, args)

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

    args = SimpleNamespace(project_dir=".", strict=False)
    cli_module.do_config_check(interpreter, args)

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
        args = SimpleNamespace(project_dir=".",
                               strict=True)
        cli_module.do_config_check(interpreter, args)

    assert excinfo.value.code == 1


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

    args = SimpleNamespace(project_dir=".", key=["tofu.mistyped"],
                           format=None, keys=False, root=False,
                           show_origin=False, show_scope=False, raw=False)
    with pytest.raises(SystemExit):
        cli_module.do_config_get(interpreter, args)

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

    args = SimpleNamespace(project_dir=".", key=["tofu.mistyped"],
                           format="json", keys=False, root=False,
                           show_origin=False, show_scope=False, raw=False)
    with pytest.raises(SystemExit):
        cli_module.do_config_get(interpreter, args)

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

    args = SimpleNamespace(project_dir=str(tmp_path), key="syslog.port",
                           values=["514"], delete=False, type=None,
                           user=False)
    with caplog.at_level(logging.WARNING):
        cli_module.do_config_set(interpreter, args)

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

    args = SimpleNamespace(project_dir=str(tmp_path), key="syslog.port",
                           values=["514"], delete=False, type=None,
                           user=False)
    with caplog.at_level(logging.WARNING):
        cli_module.do_config_set(interpreter, args)

    assert "shadowed by" not in caplog.text
