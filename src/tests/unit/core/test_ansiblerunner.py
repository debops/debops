# Copyright (C) 2026 Maciej Delmanowski <drybjed@gmail.com>
# Copyright (C) 2026 DebOps <https://debops.org/>
# SPDX-License-Identifier: GPL-3.0-or-later

import configparser
import logging
import os
from unittest import mock

import pytest

import debops.core.runner as runner_base_module
import debops.core.ansible.ansiblerunner as runner_module
from debops.core.ansible.ansiblerunner import AnsibleRunner
from debops.core.secrets import SecretManager


def test_become_password_sets_the_usetty_variable(stub_project):
    runner = AnsibleRunner(stub_project(), ansible_args=["-kK"])

    assert runner._ansible_env["ANSIBLE_SSH_USETTY"] == "true"


@pytest.fixture(autouse=True)
def stub_project_secrets(monkeypatch):
    """A real SecretManager over stub stores.

    The manager's list-shaped unlock and lock results stay live in
    these tests, so a change of the manager's return shape fails here
    instead of hiding behind a mock configured with the shape of an
    older interface; only the store mechanics are stubbed. The store
    mock is handed to the tests which configure or inspect it.
    """
    store = mock.Mock()
    store.unlock.return_value = False
    store.lock.return_value = False

    class StubStores(SecretManager):
        def _factories(self):
            return {"ansible": lambda project, view: store}

    monkeypatch.setattr(runner_base_module, "SecretManager", StubStores)
    return store


def test_command_starts_with_the_ansible_binary(stub_project):
    runner = AnsibleRunner(stub_project(), ansible_args=[])
    assert runner._ansible_command == ["ansible"]


def test_environment_points_at_the_ansible_config(stub_project):
    project = stub_project()
    runner = AnsibleRunner(project, ansible_args=[])
    assert runner._ansible_env == {"ANSIBLE_CONFIG": project.ansible_cfg.path}


def test_flags_without_arguments_are_kept_in_order(stub_project):
    runner = AnsibleRunner(stub_project(), ansible_args=["-v", "--diff", "all"])
    assert runner._ansible_command == ["ansible", "-v", "--diff", "all"]


def test_option_with_an_argument_is_kept_in_order(stub_project):
    runner = AnsibleRunner(stub_project(),
                           ansible_args=["--limit", "web", "all"])
    assert runner._ansible_command == ["ansible", "--limit", "web", "all"]


def test_option_followed_by_an_option_is_kept(stub_project):
    runner = AnsibleRunner(stub_project(),
                           ansible_args=["--limit", "--verbose", "all"])
    assert runner._ansible_command == ["ansible", "--limit", "--verbose", "all"]


def test_option_argument_with_spaces_is_quoted(stub_project):
    runner = AnsibleRunner(stub_project(), ansible_args=["--limit", "web srv"])
    assert runner._ansible_command == ["ansible", "--limit", '"web srv"']


def test_single_dash_option_is_not_taken_as_an_argument(stub_project):
    # '-x y' is an option, not the value of '--limit'
    runner = AnsibleRunner(stub_project(),
                           ansible_args=["--limit", "-x y", "all"])
    assert runner._ansible_command == ["ansible", "--limit", "-x y", "all"]


def test_double_dash_is_dropped(stub_project):
    runner = AnsibleRunner(stub_project(), ansible_args=["--", "all"])
    assert runner._ansible_command == ["ansible", "all"]


def test_quote_spaces_leaves_simple_strings_alone(stub_project):
    runner = AnsibleRunner(stub_project(), ansible_args=[])
    assert runner._quote_spaces("web") == "web"


def test_global_vars_are_added_as_extra_vars(stub_project, tmp_path):
    (tmp_path / "ansible" / "inventory").mkdir(parents=True)
    (tmp_path / "ansible" / "global-vars.yml").write_text("---\n")

    runner = AnsibleRunner(stub_project(), ansible_args=[])

    assert runner._ansible_command[0] == "ansible"
    assert runner._ansible_command[1] == "--extra-vars"
    assert runner._ansible_command[2].startswith("@")


def test_missing_inventory_means_no_extra_vars(stub_project):
    runner = AnsibleRunner(stub_project(), ansible_args=[])
    assert "--extra-vars" not in runner._ansible_command


def test_existing_inventory_without_global_vars(stub_project, tmp_path):
    (tmp_path / "ansible" / "inventory").mkdir(parents=True)

    runner = AnsibleRunner(stub_project(), ansible_args=[])

    assert "--extra-vars" not in runner._ansible_command


def test_missing_ansible_cfg_is_reported(stub_project):
    project = stub_project(cfg_error=configparser.NoSectionError("defaults"))
    with pytest.raises(FileNotFoundError):
        AnsibleRunner(project, ansible_args=[])


def test_missing_defaults_section_in_an_existing_file(stub_project, caplog):
    project = stub_project(cfg_error=configparser.NoSectionError("defaults"))
    with open(project.ansible_cfg.path, "w") as handle:
        handle.write("[other]\n")

    with pytest.raises(ValueError):
        AnsibleRunner(project, ansible_args=[])

    assert project.ansible_cfg.path in caplog.text


def test_missing_inventory_option_aborts(stub_project):
    project = stub_project(cfg_options={})
    with pytest.raises(ValueError, match="No inventory specified"):
        AnsibleRunner(project, ansible_args=[])


def test_eval_returns_the_command(stub_project):
    runner = AnsibleRunner(stub_project(), ansible_args=["-v"])

    output = runner.eval()

    assert "export ANSIBLE_CONFIG=" in output
    assert "ansible -v" in output


def test_execute_returns_the_command_return_code(stub_project, monkeypatch,
                                                 tmp_path,
                                                 stub_project_secrets):
    runner = AnsibleRunner(stub_project(), ansible_args=["all"])
    executor = mock.Mock()
    executor.communicate.return_value = (b"", b"")
    executor.returncode = 7
    popen = mock.Mock(return_value=executor)
    monkeypatch.setattr(runner_module.subprocess, "Popen", popen)
    monkeypatch.setattr(runner_module, "run_hooks", mock.Mock(return_value=True))
    stub_project_secrets.unlock.return_value = False

    assert runner.execute() == 7
    assert popen.call_args.kwargs["shell"] is True
    # The command runs in the project directory, not the caller's
    assert popen.call_args.kwargs["cwd"] == str(tmp_path)


@pytest.fixture(autouse=True)
def _isolated_environment():
    """The runners write the process environment directly as they run, and
    the process environment is shared with every test which runs after
    them in the pytest process: leak instances of 'ANSIBLE_CONFIG' have
    broken integration tests in mysterious ways. The patch snapshots the
    environment before each test and restores it afterwards.
    """
    patcher = mock.patch.dict(os.environ)
    patcher.start()
    yield
    patcher.stop()


def test_execute_sets_the_environment(stub_project, monkeypatch,
                                      stub_project_secrets):
    """The runner exports its environment for the spawned Ansible process.

    The export writes the process environment directly, which would leak
    into every test which runs afterwards through the shared pytest
    environment; the patch isolates the writes and restores the original
    state afterwards.
    """
    project = stub_project()
    runner = AnsibleRunner(project, ansible_args=["all"])
    executor = mock.Mock(returncode=0)
    executor.communicate.return_value = (b"", b"")
    popen = mock.Mock(return_value=executor)
    monkeypatch.setattr(runner_module.subprocess, "Popen", popen)
    monkeypatch.setattr(runner_module, "run_hooks", mock.Mock(return_value=True))
    stub_project_secrets.unlock.return_value = False

    with mock.patch.dict(os.environ, clear=True):
        runner.execute()

        env = popen.call_args.kwargs["env"]
        assert env["ANSIBLE_CONFIG"] == project.ansible_cfg.path


def test_execute_rings_the_bell(stub_project, monkeypatch, capsys,
                                stub_project_secrets):
    runner = AnsibleRunner(stub_project(), ansible_args=["all"], bell=True)
    executor = mock.Mock(returncode=0)
    executor.communicate.return_value = (b"", b"")
    monkeypatch.setattr(runner_module.subprocess, "Popen",
                        mock.Mock(return_value=executor))
    monkeypatch.setattr(runner_module, "run_hooks", mock.Mock(return_value=True))
    stub_project_secrets.unlock.return_value = False

    runner.execute()

    # The bell is a bare BEL on standard error: a log record would
    # append a newline and advance the line the bell leaves alone
    assert capsys.readouterr().err == "\a"


def test_execute_aborts_when_the_pre_hook_fails(stub_project, monkeypatch):
    runner = AnsibleRunner(stub_project(), ansible_args=["all"])
    monkeypatch.setattr(runner_module, "run_hooks", mock.Mock(return_value=False))

    with pytest.raises(ChildProcessError):
        runner.execute()


def test_accept_option_composes_the_environment(stub_project):
    """Without configured ssh_args, the composed value restates the
    default of the connection plugin."""
    runner = AnsibleRunner(stub_project(), ansible_args=["all"], accept=True)

    assert runner._ansible_env["ANSIBLE_SSH_ARGS"] == \
        ("-o StrictHostKeyChecking=accept-new "
         "-C -o ControlMaster=auto -o ControlPersist=60s")


def test_accept_option_reports_the_key_count_in_the_plural(
        stub_project, monkeypatch, stub_project_secrets, tmp_path, caplog):
    """The report of the keys the store gained during the run counts
    them in the plural from two up."""
    store = tmp_path / "store"
    runner = AnsibleRunner(
        stub_project(cfg_options={
            "inventory": "ansible/inventory",
            "collections_path": "",
            "ssh_args": "-o UserKnownHostsFile=" + str(store)}),
        ansible_args=["all"], accept=True)

    executor = mock.Mock(returncode=0)
    executor.communicate.return_value = (b"", b"")

    def accept_two_keys(*args, **kwargs):
        with open(store, 'a') as handle:
            handle.write('web.example.org ssh-ed25519 AAAAnewkey\n')
            handle.write('192.0.2.10 ssh-rsa AAAAoldkey\n')
        return executor

    monkeypatch.setattr(runner_module.subprocess, "Popen", accept_two_keys)
    monkeypatch.setattr(runner_module, "run_hooks",
                        mock.Mock(return_value=True))
    stub_project_secrets.unlock.return_value = False

    with caplog.at_level(logging.NOTICE):
        assert runner.execute() == 0
    messages = [record.getMessage() for record in caplog.records]
    assert any(message == 'Ansible auto-accepted 2 SSH host keys during '
               'the run' for message in messages)


def test_execute_re_raises_a_failed_unlock(stub_project, monkeypatch,
                                           stub_project_secrets):
    runner = AnsibleRunner(stub_project(), ansible_args=["all"])
    stub_project_secrets.unlock.side_effect = ChildProcessError("dirty tree")
    monkeypatch.setattr(runner_module, "run_hooks", mock.Mock(return_value=True))

    with pytest.raises(ChildProcessError, match="dirty tree"):
        runner.execute()


def test_execute_runs_post_hook_with_return_code(stub_project, monkeypatch,
                                                 stub_project_secrets):
    runner = AnsibleRunner(stub_project(), ansible_args=["all"])
    executor = mock.Mock(returncode=2)
    executor.communicate.return_value = (b"", b"")
    monkeypatch.setattr(runner_module.subprocess, "Popen",
                        mock.Mock(return_value=executor))
    hooks = mock.Mock(return_value=True)
    monkeypatch.setattr(runner_module, "run_hooks", hooks)
    stub_project_secrets.unlock.return_value = False

    runner.execute()

    assert [call.args[1] for call in hooks.call_args_list] == ["pre-exec",
                                                               "post-exec"]
    assert hooks.call_args.kwargs["extra_env"] == {"DEBOPS_RETURN_CODE": 2}


def test_execute_locks_the_inventory_when_it_was_unlocked(stub_project,
                                                          monkeypatch,
                                                          stub_project_secrets):
    runner = AnsibleRunner(stub_project(), ansible_args=["all"])
    executor = mock.Mock(returncode=0)
    executor.communicate.return_value = (b"", b"")
    monkeypatch.setattr(runner_module.subprocess, "Popen",
                        mock.Mock(return_value=executor))
    monkeypatch.setattr(runner_module, "run_hooks", mock.Mock(return_value=True))
    stub_project_secrets.unlock.return_value = True

    runner.execute()

    stub_project_secrets.lock.assert_called_once_with()


def test_execute_leaves_already_unlocked_secrets_alone(stub_project,
                                                       monkeypatch,
                                                       stub_project_secrets):
    runner = AnsibleRunner(stub_project(), ansible_args=["all"])
    executor = mock.Mock(returncode=0)
    executor.communicate.return_value = (b"", b"")
    monkeypatch.setattr(runner_module.subprocess, "Popen",
                        mock.Mock(return_value=executor))
    monkeypatch.setattr(runner_module, "run_hooks", mock.Mock(return_value=True))
    stub_project_secrets.unlock.return_value = False

    runner.execute()

    stub_project_secrets.lock.assert_not_called()


def test_execute_handles_keyboard_interrupt(stub_project, monkeypatch,
                                            caplog, stub_project_secrets):
    runner = AnsibleRunner(stub_project(), ansible_args=["all"])
    executor = mock.Mock()
    executor.communicate.side_effect = KeyboardInterrupt
    monkeypatch.setattr(runner_module.subprocess, "Popen",
                        mock.Mock(return_value=executor))
    monkeypatch.setattr(runner_module, "run_hooks", mock.Mock(return_value=True))
    stub_project_secrets.unlock.return_value = True

    with caplog.at_level(logging.NOTICE, logger="debops.core.ansible.ansiblerunner"):
        with pytest.raises(SystemExit):
            runner.execute()

    stub_project_secrets.lock.assert_called_once_with()
    assert "interrupted by user" in caplog.text


def test_runner_ensures_the_declared_store(stub_project, tmp_path):
    """The runner creates the known_hosts store directory which the
    view's 'ansible.cfg' declares, private like '~/.ssh'."""
    store = tmp_path / "stores" / "system" / "known_hosts"
    project = stub_project(
        cfg_options={"inventory": "ansible/inventory",
                     "ssh_args":
                     "-o UserKnownHostsFile=" + str(store)})

    AnsibleRunner(project, ansible_args=[])

    assert store.parent.is_dir()
    assert (os.stat(store.parent).st_mode & 0o777) == 0o700


def test_parse_list_hosts_reads_the_declared_hosts():
    output = '  hosts (2):\n  web1\n  web2\n'
    assert runner_module.parse_list_hosts(output) == ['web1', 'web2']


def test_parse_list_hosts_refuses_a_count_mismatch():
    with pytest.raises(ValueError):
        runner_module.parse_list_hosts('hosts (3):\nweb1\n')


def test_parse_list_hosts_refuses_a_missing_header():
    # A polluted or headerless output must not turn warning lines
    # into host names, which would open a misnamed batch
    with pytest.raises(ValueError):
        runner_module.parse_list_hosts('[WARNING]: No hosts matched\n')


def test_capture_returns_the_output_and_the_exit_code(
        stub_project, monkeypatch):
    runner = AnsibleRunner(stub_project(), ansible_args=['--list-hosts'])

    class FakePopen:
        returncode = 0

        def __init__(self, command, **kwargs):
            assert 'list-hosts' in command

        def communicate(self):
            return (b'hosts (1):\nweb1\n', b'')

    monkeypatch.setattr(runner_module.subprocess, 'Popen', FakePopen)
    returncode, output = runner.capture()

    assert returncode == 0
    assert output == 'hosts (1):\nweb1\n'
