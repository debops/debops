# Copyright (C) 2026 Maciej Delmanowski <drybjed@gmail.com>
# Copyright (C) 2026 DebOps <https://debops.org/>
# SPDX-License-Identifier: GPL-3.0-or-later

"""Tests for ``debops.core.projectdir``.

The helper tests bypass the constructor with ``__new__`` and exercise the
pure methods against small directory trees. The construction tests at the
bottom run the real ``__init__`` against project trees in temporary
directories, using a real ``Configuration`` instance with its system-wide
constructor bypassed; the integration tests complement these by driving the
whole project lifecycle through the command line.
"""

import logging
import copy
import os
import configparser
import re
import subprocess
import sys
from fnmatch import fnmatch
from types import SimpleNamespace
from unittest import mock

import pytest

import debops.core.projectdir as projectdir_module
import debops.core.tofu.binary as binary_module
from debops import get_project_context
from debops.core.ansible.projectrunner import AnsibleProjectRunner
from debops.core.config import Configuration
from debops.core.exceptions import ViewNotFoundError
from debops.core.projectdir import ProjectDir


@pytest.fixture(autouse=True)
def _hermetic_git(monkeypatch):
    """Real git operations in these tests must not inherit the git
    configuration of the machine running them.

    A global 'commit.gpgsign = true' makes every commit demand a GPG
    passphrase in the middle of the suite, and a missing identity
    fails the commits outright. The environment neutralizes the
    machine configuration; the tests which need an identity set it in
    the repository itself."""
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_SYSTEM", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("GIT_AUTHOR_NAME", "DebOps Tests")
    monkeypatch.setenv("GIT_AUTHOR_EMAIL", "debops-tests@example.org")
    monkeypatch.setenv("GIT_COMMITTER_NAME", "DebOps Tests")
    monkeypatch.setenv("GIT_COMMITTER_EMAIL", "debops-tests@example.org")


def _stub_config(raw):
    """A stub of the configuration surface the project code uses: the
    raw tree, and the resolved accessors the read sites call. The
    stubs carry the pattern-free trees, so the views resolve to
    themselves."""
    views = raw.get('views', {}) if isinstance(raw, dict) else {}
    return SimpleNamespace(
        raw=raw, _env_vars={},
        view_names=lambda: list(views.keys()),
        view=lambda name: views[name])


def make_project(raw):
    project = ProjectDir.__new__(ProjectDir)
    project.config = _stub_config(raw)
    project.encrypt = None
    project.keys = None
    return project


def make_project_at(tmp_path, raw=None, project_type="modern"):
    """A mostly-stub project rooted in a real directory, for the helpers
    which read or write files in the project directory."""
    project = ProjectDir.__new__(ProjectDir)
    project.path = str(tmp_path)
    project.name = os.path.basename(project.path)
    project.project_type = project_type
    project.config = _stub_config(
        raw if raw is not None else {"views": {}})
    project.encrypt = None
    project.keys = None
    return project


def test_find_up_dir_finds_a_marker_in_an_ancestor(tmp_path):
    project = make_project({})
    path = tmp_path / "a" / "b" / "c"
    path.mkdir(parents=True)
    (tmp_path / "marker").mkdir()
    (path / "marker").mkdir()

    found = project._find_up_dir(str(path), ("marker",))

    assert found == str(path / "marker")


def test_find_up_dir_skips_a_missing_marker_in_between(tmp_path):
    project = make_project({})
    path = tmp_path / "a" / "b" / "c"
    path.mkdir(parents=True)
    (tmp_path / "a" / "marker").mkdir()

    found = project._find_up_dir(str(path), ("marker",))

    assert found == str(tmp_path / "a" / "marker")


def test_find_up_dir_returns_none_without_a_marker(tmp_path):
    project = make_project({})

    assert project._find_up_dir(str(tmp_path), ("nope",)) is None


def test_is_git_repo_detects_a_repository(tmp_path):
    subprocess = __import__("subprocess")
    subprocess.check_call(["git", "init", "-q"], cwd=str(tmp_path))

    assert ProjectDir.__new__(ProjectDir)._is_git_repo(str(tmp_path)) is True


def test_is_git_repo_rejects_a_plain_directory(tmp_path):
    assert ProjectDir.__new__(ProjectDir)._is_git_repo(str(tmp_path)) is False


def test_report_unused_vars_warns_about_unknown_entries(tmp_path, caplog):
    project = make_project({})
    (tmp_path / "group_vars").mkdir()
    (tmp_path / "group_vars" / "web.yml").write_text("")
    (tmp_path / "group_vars" / "db.yml").write_text("")
    (tmp_path / "host_vars").mkdir()
    (tmp_path / "host_vars" / "extra.yml").write_text("")

    project._report_unused_vars(
        str(tmp_path), "@all:\n  |--@db:\n  |  |--db01\n")

    assert "group_vars/web" in caplog.text
    assert "group_vars/db" not in caplog.text
    assert "host_vars/extra" in caplog.text


def test_parse_graph_names_skips_empty_entries():
    groups, hosts = ProjectDir._parse_graph_names(
            "@all:\n\n  |--@web:\n  |  |--web1\n")

    assert groups == {"all", "web"}
    assert hosts == {"web1"}


def test_report_spec_result_covers_every_verb(tmp_path, caplog):
    project = make_project({})
    result = {
        "removed": [str(tmp_path / "removed")],
        "planned_removed": [str(tmp_path / "would-remove")],
        "written": [str(tmp_path / "written")],
        "planned": [str(tmp_path / "would-create")],
        "skipped": [str(tmp_path / "skipped")],
        "kept": [str(tmp_path / "kept")],
    }

    with caplog.at_level(logging.NOTICE, logger="debops.core.projectdir"):
        project._report_spec_result(result, str(tmp_path), dry_run=False)

        assert "Removed removed" in caplog.text
        assert "Would remove would-remove" in caplog.text
        assert "Created written" in caplog.text
        assert "Would create would-create" in caplog.text
        assert "Skipped existing skipped" in caplog.text
        assert "Kept kept" in caplog.text
        assert ("Use '--force' to overwrite or remove paths which already "
                "exist.") in caplog.text
        assert "Applied the inventory specification." not in caplog.text

        result["skipped"] = []
        project._report_spec_result(result, str(tmp_path), dry_run=False)
        assert "Applied the inventory specification." in caplog.text

        project._report_spec_result({"planned": [str(tmp_path / "x")]},
                                    str(tmp_path), dry_run=True)
        assert caplog.text.count("Applied the inventory specification.") == 1


def test_venv_enabled_reads_the_configuration():
    assert make_project(
            {"project": {"venv": {"enabled": True}}})._venv_enabled() is True
    assert make_project(
            {"project": {"venv": {"enabled": False}}})._venv_enabled() is False
    assert make_project({"project": {}})._venv_enabled() is False
    assert make_project({})._venv_enabled() is False


def test_venv_enabled_accepts_string_values():
    assert make_project(
            {"project": {"venv": {"enabled": "yes"}}})._venv_enabled() is True
    assert make_project(
            {"project": {"venv": {"enabled": "no"}}})._venv_enabled() is False


def test_venv_enabled_tolerates_a_config_without_get():
    assert make_project(None)._venv_enabled() is False


def test_update_venv_binaries_records_the_venv_origin(tmp_path):
    project = make_project_at(tmp_path, raw={
        "binaries": {"ansible": "ansible"}})
    project.config = make_configuration(raw={
        "project": {"venv": {"enabled": True, "path": ".debops/venv"}},
        "binaries": {"ansible": "ansible"}})

    project._update_venv_binaries()

    scope, origin, data = project.config._layers[-1]
    assert (scope, origin) == ("runtime", "debops")
    assert project.config.raw["binaries"]["ansible"] == str(
        tmp_path / ".debops" / "venv" / "bin" / "ansible")


def test_inventory_spec_config_tolerates_a_config_without_get():
    policy = make_project(None)._inventory_spec_config()

    assert policy == {"enabled": True,
                      "max_version": projectdir_module.SPEC_VERSION,
                      "allow_io": False}


def test_inventory_inspect_requires_the_binary(tmp_path):
    raw = {"binaries": {"ansible-inventory": "bogus-inventory-binary"}}

    with pytest.raises(ValueError):
        make_project(raw)._inventory_inspect(str(tmp_path), str(tmp_path),
                                             "graph")


def test_inventory_inspect_returns_the_graph(tmp_path, monkeypatch):
    raw = {"binaries": {"ansible-inventory": sys.executable}}
    project = make_project(raw)
    process = mock.Mock()
    process.communicate.return_value = (
        b"@all:\n  |--@ungrouped:\n  |  |--localhost\n", b"")
    process.returncode = 0
    popen = mock.Mock(return_value=process)
    monkeypatch.setattr(projectdir_module.subprocess, "Popen", popen)

    result = project._inventory_inspect(str(tmp_path), str(tmp_path), "graph")

    assert "@all:" in result
    argv = popen.call_args.args[0]
    assert argv[:3] == [sys.executable, "-i", str(tmp_path)]
    assert "--graph" in argv
    assert "--vars" in argv


@pytest.mark.parametrize(("mode", "extra"), [
    ("list", ["--list"]),
    ("host", ["--host", "web01"]),
])
def test_inventory_inspect_selects_the_right_action(
        tmp_path, monkeypatch, mode, extra):
    raw = {"binaries": {"ansible-inventory": sys.executable}}
    project = make_project(raw)
    process = mock.Mock()
    process.communicate.return_value = (b"{}", b"")
    process.returncode = 0
    popen = mock.Mock(return_value=process)
    monkeypatch.setattr(projectdir_module.subprocess, "Popen", popen)

    project._inventory_inspect(str(tmp_path), str(tmp_path), mode,
                               host="web01")

    argv = popen.call_args.args[0]
    assert argv[:3] == [sys.executable, "-i", str(tmp_path)]
    assert argv[3:] == extra


def test_inventory_inspect_reports_a_failed_command(tmp_path, monkeypatch):
    raw = {"binaries": {"ansible-inventory": sys.executable}}
    project = make_project(raw)
    process = mock.Mock()
    process.communicate.return_value = (b"", b"")
    process.returncode = 2
    monkeypatch.setattr(projectdir_module.subprocess, "Popen",
                        mock.Mock(return_value=process))

    with pytest.raises(ChildProcessError):
        project._inventory_inspect(str(tmp_path), str(tmp_path), "graph")


def test_write_venv_config_creates_the_files(tmp_path, monkeypatch):
    monkeypatch.setattr(projectdir_module, "find_missing_external_deps",
                        lambda names: {})
    project = make_project_at(tmp_path)

    project._write_venv_config(str(tmp_path))

    venv_yml = (tmp_path / ".debops" / "conf.d" / "venv.yml").read_text()
    assert "venv:" in venv_yml
    assert "enabled: True" in venv_yml
    requirements = (tmp_path / ".debops" / "requirements.txt").read_text()
    assert "\npython-ldap\n" in requirements


def test_write_venv_config_does_not_overwrite_existing_files(tmp_path,
                                                             monkeypatch):
    monkeypatch.setattr(projectdir_module, "find_missing_external_deps",
                        lambda names: {})
    project = make_project_at(tmp_path)
    requirements = tmp_path / ".debops" / "requirements.txt"
    requirements.parent.mkdir(parents=True)
    requirements.write_text("custom\n")

    project._write_venv_config(str(tmp_path))

    assert requirements.read_text() == "custom\n"


COLLECTIONS_STUB = (
        "  # Uncomment this if you want to use DebOps Collection from "
        "Ansible Galaxy\n"
        "  # instead of the one included in the DebOps Python package.\n"
        "  #- name: 'debops.debops'\n"
        "  #  version: '*'\n")


def write_collections_requirements(tmp_path, content):
    requirements = tmp_path / "ansible" / "collections" / "requirements.yml"
    requirements.parent.mkdir(parents=True, exist_ok=True)
    requirements.write_text(content)
    return requirements


def test_enable_venv_collections_requirements_uncomments_the_stub(tmp_path):
    project = make_project_at(tmp_path)
    requirements = write_collections_requirements(
            tmp_path, "---\ncollections:\n\n" + COLLECTIONS_STUB)

    project._enable_venv_collections_requirements()

    content = requirements.read_text()
    assert "Uncomment this" not in content
    assert "  - name: 'debops.debops'\n" in content
    # The entry is static; the installed version is pinned in the lock file
    assert "    version: '*'\n" in content
    assert content.startswith("---\ncollections:\n")


def test_enable_venv_collections_requirements_keeps_an_active_entry(tmp_path):
    project = make_project_at(tmp_path)
    content = ("---\ncollections:\n\n"
               "  - name: 'debops.debops'\n    version: '1.2.3'\n")
    requirements = write_collections_requirements(tmp_path, content)

    project._enable_venv_collections_requirements()

    assert requirements.read_text() == content


def test_enable_venv_collections_requirements_appends_a_missing_entry(
        tmp_path):
    project = make_project_at(tmp_path)
    requirements = write_collections_requirements(
            tmp_path,
            "---\ncollections:\n\n  - name: 'ansible.posix'\n"
            "    version: '*'\n")

    project._enable_venv_collections_requirements()

    content = requirements.read_text()
    assert content.count("- name: 'debops.debops'") == 1
    assert content.index("ansible.posix") < content.index("debops.debops")


def test_enable_venv_collections_requirements_appends_without_a_newline(
        tmp_path):
    project = make_project_at(tmp_path)
    requirements = write_collections_requirements(
            tmp_path,
            "---\ncollections:\n\n  - name: 'ansible.posix'\n"
            "    version: '*'")

    project._enable_venv_collections_requirements()

    content = requirements.read_text()
    assert content.count("- name: 'debops.debops'") == 1
    assert content.endswith("\n")
    assert "version: '*'\n\n  # The DebOps Collection" in content


def test_append_venv_gitignore_appends_the_entry_once(tmp_path):
    project = make_project_at(tmp_path)
    (tmp_path / ".gitignore").write_text(".env\n")

    project._append_venv_gitignore()
    project._append_venv_gitignore()

    content = (tmp_path / ".gitignore").read_text()
    assert content.startswith(".env\n")
    assert content.count("/.debops/venv/") == 1


def test_append_venv_gitignore_creates_a_missing_file(tmp_path):
    project = make_project_at(tmp_path)

    project._append_venv_gitignore()

    content = (tmp_path / ".gitignore").read_text()
    assert not content.startswith("\n")
    assert "/.debops/venv/" in content


def test_rewrite_view_collections_path_replaces_the_value(tmp_path):
    project = make_project_at(tmp_path)
    conf_d = tmp_path / ".debops" / "conf.d"
    conf_d.mkdir(parents=True)
    view_yml = conf_d / "view-system.yml"
    view_yml.write_text(
            "views:\n"
            "  system:\n"
            "    ansible:\n"
            "      defaults:\n"
            "        collections_path: '~/x:~/.ansible/collections'\n")

    project._rewrite_view_collections_path("system")

    content = view_yml.read_text()
    assert ("collections_path: '${DEBOPS_PROJECT_PATH}/ansible/collections'"
            in content)
    assert "~/.ansible/collections" not in content
    assert content.startswith("views:\n  system:\n")


def test_rewrite_view_collections_path_ignores_a_missing_option(tmp_path):
    project = make_project_at(tmp_path)
    conf_d = tmp_path / ".debops" / "conf.d"
    conf_d.mkdir(parents=True)
    view_yml = conf_d / "view-system.yml"
    view_yml.write_text("views:\n  system: {}\n")

    project._rewrite_view_collections_path("system")

    assert view_yml.read_text() == "views:\n  system: {}\n"


def test_rewrite_view_collections_path_ignores_a_missing_file(tmp_path,
                                                              caplog):
    project = make_project_at(tmp_path)

    with caplog.at_level(logging.INFO, logger="debops.core.projectdir"):
        assert project._rewrite_view_collections_path("system") is False

    assert "View configuration file not found" in caplog.text


def test_enable_venv_rejects_a_legacy_project(tmp_path):
    project = make_project_at(tmp_path, project_type="legacy")

    with pytest.raises(ValueError, match="modern"):
        project.enable_venv()


def test_enable_venv_is_a_noop_when_already_enabled(tmp_path, caplog):
    project = make_project_at(tmp_path, raw={
        "views": {},
        "project": {"venv": {"enabled": True}}})
    write_collections_requirements(
            tmp_path, "---\ncollections:\n\n"
            "  - name: 'debops.debops'\n    version: '3.3.2'\n")

    with caplog.at_level(logging.NOTICE, logger="debops.core.projectdir"):
        assert project.enable_venv() is False
    assert "already enabled" in caplog.text
    assert not (tmp_path / ".debops" / "conf.d").exists()


def enable_venv_project(tmp_path, monkeypatch, raw=None):
    """A stub project ready for a happy-path 'enable_venv' call."""
    project = make_project_at(tmp_path, raw=raw)
    project.config.merge = mock.Mock()
    monkeypatch.setattr(ProjectDir, "refresh", mock.Mock())
    monkeypatch.setattr(ProjectDir, "commit", mock.Mock())
    monkeypatch.setattr(projectdir_module, "find_missing_external_deps",
                        lambda names: {})
    write_collections_requirements(tmp_path, "---\ncollections: []\n")
    return project


def test_enable_venv_writes_the_configuration(tmp_path, monkeypatch, caplog):
    project = enable_venv_project(tmp_path, monkeypatch,
                                  raw={"views": {}, "project": {}})

    with caplog.at_level(logging.NOTICE, logger="debops.core.projectdir"):
        assert project.enable_venv() is True

    assert (tmp_path / ".debops" / "conf.d" / "venv.yml").exists()
    assert (tmp_path / ".debops" / "requirements.txt").exists()
    assert "/.debops/venv/" in (tmp_path / ".gitignore").read_text()
    # The environment file is not modified; PATH is prepended at runtime
    assert not (tmp_path / ".debops" / "environment").exists()
    ProjectDir.refresh.assert_not_called()
    ProjectDir.commit.assert_not_called()
    assert "Enabled Python virtual environment" in caplog.text
    assert "debops project venv install" in caplog.text


def test_enable_venv_commits_when_auto_commit_is_enabled(tmp_path,
                                                         monkeypatch):
    project = enable_venv_project(tmp_path, monkeypatch, raw={
        "views": {}, "project": {"git": {"auto_commit": True}}})

    assert project.enable_venv() is True

    ProjectDir.commit.assert_called_once_with()


def make_venv_config(tmp_path, enabled=True, env_vars=None):
    """A stub config for the runtime PATH handling."""
    return SimpleNamespace(
        raw={"project": {"venv": {"enabled": enabled, "path": ".debops/venv"}}},
        _env_vars=env_vars if env_vars is not None else {})


def test_prepend_venv_path_prepends_the_venv_bin(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", "/usr/bin")
    project = make_project_at(tmp_path)
    project.config = make_venv_config(tmp_path)
    project.config.set_env = lambda key, value: (
        project.config._env_vars.__setitem__(key, value))

    project._prepend_venv_path()

    venv_bin = str(tmp_path / ".debops" / "venv" / "bin")
    assert project.config._env_vars["PATH"] == venv_bin + ":/usr/bin"


def test_prepend_venv_path_skipped_when_not_enabled(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", "/usr/bin")
    project = make_project_at(tmp_path)
    project.config = make_venv_config(tmp_path, enabled=False)

    project._prepend_venv_path()

    assert "PATH" not in project.config._env_vars


def test_prepend_venv_path_respects_a_path_override(tmp_path, monkeypatch):
    """A PATH defined in an environment file overrides the runtime value."""
    monkeypatch.setenv("PATH", "/usr/bin")
    project = make_project_at(tmp_path)
    project.config = make_venv_config(
            tmp_path, env_vars={"PATH": "/custom/bin:/usr/bin"})

    project._prepend_venv_path()

    assert project.config._env_vars["PATH"] == "/custom/bin:/usr/bin"


def test_prepend_venv_path_does_not_prepend_twice(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", "/usr/bin")
    project = make_project_at(tmp_path)
    project.config = make_venv_config(tmp_path)
    project.config.set_env = lambda key, value: (
        project.config._env_vars.__setitem__(key, value))

    project._prepend_venv_path()
    project._prepend_venv_path()

    assert project.config._env_vars["PATH"].count("/.debops/venv/bin") == 1


def test_prepend_venv_path_skips_a_process_path_entry(tmp_path, monkeypatch):
    venv_bin = str(tmp_path / ".debops" / "venv" / "bin")
    monkeypatch.setenv("PATH", venv_bin + ":/usr/bin")
    project = make_project_at(tmp_path)
    project.config = make_venv_config(tmp_path)
    project.config.set_env = mock.Mock()

    project._prepend_venv_path()

    project.config.set_env.assert_not_called()
    assert "PATH" not in project.config._env_vars


def test_auto_commit_commits_when_enabled():
    project = make_project({"project": {"git": {"auto_commit": True}}})
    project.commit = mock.Mock()

    project.auto_commit()

    project.commit.assert_called_once_with()


def test_auto_commit_skipped_when_disabled():
    project = make_project({"project": {"git": {"auto_commit": False}}})
    project.commit = mock.Mock()

    project.auto_commit()

    project.commit.assert_not_called()


def test_auto_commit_tolerates_a_missing_option():
    project = make_project({"project": {}})
    project.commit = mock.Mock()

    project.auto_commit()

    project.commit.assert_not_called()


def test_commit_is_a_noop_outside_a_git_repository(tmp_path, monkeypatch):
    """Outside a git repository commit() returns before doing any
    work; the commit hooks never fire outside a project."""
    project = make_project_at(tmp_path)
    hooks = mock.Mock()
    monkeypatch.setattr(projectdir_module, "run_hooks", hooks)

    project.commit()

    hooks.assert_not_called()


def test_commit_unstages_changes_without_a_message(
        tmp_path, monkeypatch, caplog):
    project = make_project({"project": {}})
    project.path = str(tmp_path)
    (tmp_path / ".debops.cfg").write_text("")
    project._is_git_repo = lambda path: True
    hooks = mock.Mock()
    monkeypatch.setattr(projectdir_module, "run_hooks", hooks)
    repo = mock.Mock()
    repo.head.commit.diff.return_value = [mock.Mock()]
    repo.index.commit.side_effect = KeyError
    monkeypatch.setattr(projectdir_module.git, "Repo",
                        mock.Mock(return_value=repo))

    project.commit(interactive=True)

    repo.git.reset.assert_called_once_with()
    assert "auto_commit_message" in caplog.text
    assert [call.args[1] for call in hooks.call_args_list] == [
        "pre-commit", "post-commit"]


def test_commit_commits_when_there_are_changes(tmp_path, monkeypatch):
    project = make_project({"project": {"git": {
        "auto_commit_message": "Changes committed automatically"}}})
    project.path = str(tmp_path)
    (tmp_path / ".debops.cfg").write_text("")
    project._is_git_repo = lambda path: True
    monkeypatch.setattr(projectdir_module, "run_hooks", mock.Mock())
    repo = mock.Mock()
    repo.head.commit.diff.return_value = [mock.Mock()]
    monkeypatch.setattr(projectdir_module.git, "Repo",
                        mock.Mock(return_value=repo))

    project.commit()

    repo.index.commit.assert_called_once_with(
            "Changes committed automatically")


def _git(project_dir, *args):
    subprocess.run(["git", "-C", str(project_dir), *args],
                   check=True, capture_output=True)


def _git_identity(project_dir):
    _git(project_dir, "config", "user.email", "debops-tests@example.org")
    _git(project_dir, "config", "user.name", "DebOps Tests")


def test_commit_records_only_the_named_paths(tmp_path):
    write_legacy_project(tmp_path)
    project = ProjectDir(str(tmp_path), config=make_configuration())
    _git(str(tmp_path), "init")
    _git_identity(str(tmp_path))
    (tmp_path / "one.txt").write_text("one\n")
    (tmp_path / "two.txt").write_text("two\n")
    _git(str(tmp_path), "add", "-A")
    _git(str(tmp_path), "commit", "-m", "init")

    (tmp_path / "one.txt").write_text("changed\n")
    (tmp_path / "two.txt").write_text("changed\n")

    project.commit(message="record one", paths=["one.txt"])

    head = subprocess.run(
        ["git", "-C", str(tmp_path), "show", "--name-only", "--format="],
        capture_output=True, text=True, check=True).stdout.splitlines()
    assert head == ["one.txt"]
    # The change outside the named paths stays pending
    status = subprocess.run(
        ["git", "-C", str(tmp_path), "status", "--porcelain"],
        capture_output=True, text=True, check=True).stdout.splitlines()
    assert len(status) == 1


def test_commit_ignores_named_paths_without_changes(tmp_path):
    write_legacy_project(tmp_path)
    project = ProjectDir(str(tmp_path), config=make_configuration())
    _git(str(tmp_path), "init")
    _git_identity(str(tmp_path))
    (tmp_path / "one.txt").write_text("one\n")
    _git(str(tmp_path), "add", "-A")
    _git(str(tmp_path), "commit", "-m", "init")

    project.commit(message="nothing to do", paths=["missing.txt"])

    log = subprocess.run(
        ["git", "-C", str(tmp_path), "log", "--oneline"],
        capture_output=True, text=True, check=True).stdout.splitlines()
    assert len(log) == 1  # only the initial commit


def test_commit_uses_the_given_message(tmp_path):
    write_legacy_project(tmp_path)
    project = ProjectDir(str(tmp_path), config=make_configuration())
    _git(str(tmp_path), "init")
    _git_identity(str(tmp_path))
    (tmp_path / "new.txt").write_text("x\n")

    project.commit(message="A specific message")

    subject = subprocess.run(
        ["git", "-C", str(tmp_path), "log", "-1", "--format=%s"],
        capture_output=True, text=True, check=True).stdout.strip()
    assert subject == "A specific message"


def test_commit_commits_the_whole_tree_on_an_unborn_branch(tmp_path):
    write_legacy_project(tmp_path)
    project = ProjectDir(str(tmp_path), config=make_configuration(raw=dict(
        DEFAULT_PROJECT_RAW,
        project={"git": {"auto_commit_message": "First commit"}})))
    _git(str(tmp_path), "init")
    _git_identity(str(tmp_path))
    (tmp_path / "one.txt").write_text("one\n")

    project.commit()

    log = subprocess.run(
        ["git", "-C", str(tmp_path), "log", "--oneline"],
        capture_output=True, text=True, check=True).stdout.splitlines()
    assert len(log) == 1


def test_commit_ignores_a_foreign_git_repository(tmp_path, monkeypatch):
    """A git directory which is not a DebOps project directory is left
    alone: the auto-commit must not touch repositories DebOps does not
    own, like /etc managed by etckeeper."""
    # The git configuration of the machine running the tests is kept
    # out: a global 'commit.gpgsign' would make the commit below ask
    # for a GPG passphrase.
    git_env = dict(os.environ,
                   GIT_CONFIG_GLOBAL=os.devnull,
                   GIT_CONFIG_SYSTEM=os.devnull,
                   GIT_AUTHOR_NAME="DebOps Tests",
                   GIT_AUTHOR_EMAIL="debops-tests@example.org",
                   GIT_COMMITTER_NAME="DebOps Tests",
                   GIT_COMMITTER_EMAIL="debops-tests@example.org")
    subprocess.run(["git", "init", "-q"], cwd=str(tmp_path),
                   env=git_env, check=True)
    (tmp_path / "tracked").write_text("initial\n")
    subprocess.run(["git", "-C", str(tmp_path), "add", "tracked"],
                   env=git_env, check=True)
    subprocess.run(["git", "-C", str(tmp_path), "commit", "-q",
                    "-m", "initial"], env=git_env, check=True)
    project = make_project_at(tmp_path, raw={
        "project": {"git": {
            "auto_commit_message": "Changes committed automatically"}}})
    hooks = mock.Mock()
    monkeypatch.setattr(projectdir_module, "run_hooks", hooks)

    project.commit()

    hooks.assert_not_called()
    head_count = subprocess.run(
        ["git", "-C", str(tmp_path), "rev-list", "--count", "HEAD"],
        capture_output=True, text=True, check=True)
    assert head_count.stdout.strip() == "1"


def test_write_file_guard_refuses_an_outside_target(tmp_path):
    project = make_project_at(tmp_path)

    with pytest.raises(ValueError):
        project._write_file(os.path.join(str(tmp_path), "..", "escape"),
                            "content\n")


def test_create_aborts_on_a_failing_pre_init_hook(tmp_path):
    project = make_project_at(tmp_path)
    hook_dir = tmp_path / ".debops" / "hooks" / "pre-init"
    hook_dir.mkdir(parents=True)
    hook = hook_dir / "00-fail"
    hook.write_text("#!/bin/sh\nexit 1\n")
    hook.chmod(0o755)

    with pytest.raises(ChildProcessError, match="pre-init"):
        project.create()


def test_create_rejects_a_venv_in_a_legacy_project(tmp_path):
    project = ProjectDir(str(tmp_path), create=True,
                         config=make_configuration())

    with pytest.raises(ValueError, match="modern"):
        project.create(git_repo=False, venv=True)


def test_create_points_the_environment_at_the_created_view(tmp_path):
    """After creating a project with a custom default view, the view
    context and the environment refer to the view which was created,
    not to the fallback view resolved before the project existed."""
    project = ProjectDir(str(tmp_path / "example"), create=True,
                         project_type="modern",
                         config=make_configuration())
    assert project.view == "system"

    project.create(git_repo=False, default_view="webservers")

    assert project.view == "webservers"
    ansible_config = project.config._env_vars["ANSIBLE_CONFIG"]
    assert "ansible/views/webservers/ansible.cfg" in ansible_config
    assert os.path.isfile(ansible_config)
    inventory = project.config._env_vars["DEBOPS_ANSIBLE_INVENTORY"]
    assert "ansible/views/webservers/inventory" in inventory
    assert project.config._env_vars["DEBOPS_PROJECT_VIEW"] == "webservers"
    assert get_project_context() == "example:webservers"


def test_create_validates_the_recipients_before_creating(
        tmp_path, gpg_stub):
    """An unusable GPG key aborts the initialization before anything is
    created: no project directory may be left behind."""
    gpg = gpg_stub(exit_code=2, message="gpg: Unusable public key")
    raw = dict(DEFAULT_PROJECT_RAW, binaries=dict(
        DEFAULT_PROJECT_RAW["binaries"], gpg=gpg))
    project = ProjectDir(str(tmp_path / "example"), create=True,
                         project_type="modern", encrypt="git-crypt",
                         keys="broken@example.org",
                         config=make_configuration(raw))

    with pytest.raises(ValueError, match="cannot be used for encryption"):
        project.create()

    assert not (tmp_path / "example").exists()


def test_create_requires_recipients_for_encryption(tmp_path, gpg_stub):
    gpg = gpg_stub()
    raw = dict(DEFAULT_PROJECT_RAW, binaries=dict(
        DEFAULT_PROJECT_RAW["binaries"], gpg=gpg))
    project = ProjectDir(str(tmp_path / "example"), create=True,
                         project_type="modern", encrypt="git-crypt",
                         config=make_configuration(raw))

    with pytest.raises(ValueError,
                       match="List of GPG recipients not specified"):
        project.create()

    assert not (tmp_path / "example").exists()


def test_mkview_refuses_git_crypt_on_an_unencrypted_repository(
        tmp_path, gpg_stub):
    """Creating a view cannot retrofit repository-wide git-crypt
    encryption. The command refuses instead of writing an inactive
    filter declaration, under which the secrets of the new view would
    be stored as plaintext."""
    gpg = gpg_stub()
    raw = dict(DEFAULT_PROJECT_RAW, binaries=dict(
        DEFAULT_PROJECT_RAW["binaries"], gpg=gpg))
    project = ProjectDir(str(tmp_path / "example"), create=True,
                         project_type="modern", encrypt="git-crypt",
                         keys="test@example.org",
                         config=make_configuration(raw))
    project.create(git_repo=False)

    with pytest.raises(ValueError,
                       match="repository is not set up for git-crypt"):
        project.mkview(view="other")

    assert not (tmp_path / "example" / "ansible" / "views" /
                "other").exists()


def test_mkview_creates_the_encfs_volume_of_the_new_view(
        tmp_path, monkeypatch, gpg_stub):
    """'mkview --encrypt encfs' creates the EncFS volume of the new
    view, the way project creation does for the default view."""
    gpg = gpg_stub()
    raw = dict(DEFAULT_PROJECT_RAW, binaries=dict(
        DEFAULT_PROJECT_RAW["binaries"], gpg=gpg))
    store_class = mock.Mock()
    monkeypatch.setattr(projectdir_module, "AnsibleSecretStore",
                        store_class)
    project = ProjectDir(str(tmp_path / "example"), create=True,
                         project_type="modern", encrypt="encfs",
                         keys="test@example.org",
                         config=make_configuration(raw))
    project.create(git_repo=False)

    project.mkview(view="other")

    assert store_class.call_args.args[1] == "other"
    store_class.return_value.encrypt_encfs.assert_called_with()


def test_create_encfs_initializes_the_legacy_secrets(
        tmp_path, monkeypatch, gpg_stub):
    """'init --encrypt encfs' creates the EncFS volume of a legacy
    project. The secrets split moved the volume creation into the
    modern creation path only, and a legacy project reported success
    while staying unencrypted."""
    gpg = gpg_stub()
    raw = dict(DEFAULT_PROJECT_RAW, binaries=dict(
        DEFAULT_PROJECT_RAW["binaries"], gpg=gpg))
    store_class = mock.Mock()
    monkeypatch.setattr(projectdir_module, "AnsibleSecretStore",
                        store_class)
    project = ProjectDir(str(tmp_path / "example"), create=True,
                         project_type="legacy", encrypt="encfs",
                         keys="test@example.org",
                         config=make_configuration(raw))
    project.create(git_repo=False)

    store_class.return_value.encrypt_encfs.assert_called_with()


def test_create_ssh_writes_the_known_hosts_configuration(tmp_path):
    """'init --ssh' writes the TOML drop-in of the default view, creates
    the store directory and carries the declared store into the
    generated 'ansible.cfg'."""
    project = ProjectDir(str(tmp_path / "example"), create=True,
                         project_type="modern",
                         config=make_configuration())
    project.create(git_repo=False, ssh=True)

    drop_in = (tmp_path / "example" / ".debops" / "conf.d" /
               "view-system-ssh.toml")
    content = drop_in.read_text()
    assert "known_hosts = 'project'" in content
    assert ".debops/ssh/views/system/known_hosts" in content
    assert "-o 'UserKnownHostsFile=" in content
    assert "ControlMaster=auto" in content

    store_dir = (tmp_path / "example" / ".debops" / "ssh" / "views" /
                 "system")
    for directory in (tmp_path / "example" / ".debops" / "ssh",
                      tmp_path / "example" / ".debops" / "ssh" / "views",
                      store_dir):
        assert directory.is_dir()
        assert (os.stat(directory).st_mode & 0o777) == 0o700

    gitignore = (tmp_path / "example" / ".gitignore").read_text()
    # The store files are tracked in the project repository, so the
    # history records the changes of the host trust; the transient
    # copies and the scan throwaways of the rescan are not
    assert "/.debops/ssh/views/*/known_hosts.*" in gitignore
    assert not fnmatch("known_hosts", "known_hosts.*")
    assert fnmatch("known_hosts.1baqveun", "known_hosts.*")
    assert fnmatch("known_hosts.1baqveun.old", "known_hosts.*")
    assert fnmatch("known_hosts.scan.1baqveun", "known_hosts.*")
    assert not (tmp_path / "example" / ".debops" / "ssh" /
                ".gitignore").exists()


def test_mkview_ssh_writes_the_drop_in_for_the_new_view(tmp_path):
    project = ProjectDir(str(tmp_path / "example"), create=True,
                         project_type="modern",
                         config=make_configuration())
    project.create(git_repo=False)
    project.mkview(view="other", ssh=True)

    ansible_cfg = (tmp_path / "example" / "ansible" / "views" / "other" /
                   "ansible.cfg").read_text()
    assert "UserKnownHostsFile=" in ansible_cfg
    assert ".debops/ssh/views/other/known_hosts" in ansible_cfg


def test_create_refuses_ssh_for_legacy_projects(tmp_path):
    project = ProjectDir(str(tmp_path / "example"), create=True,
                         project_type="legacy",
                         config=make_configuration())

    with pytest.raises(ValueError,
                       match='only in "modern" DebOps project'):
        project.create(git_repo=False, ssh=True)

    assert not (tmp_path / "example").exists()


def test_create_aborts_on_a_failed_git_crypt_init(tmp_path, monkeypatch,
                                                  gpg_stub):
    """A git-crypt initialization failure aborts the project creation
    instead of waiting forever for the keys to appear."""
    gpg = gpg_stub()
    raw = dict(DEFAULT_PROJECT_RAW, git={"init_message": "Initialize"},
               binaries=dict(DEFAULT_PROJECT_RAW["binaries"], gpg=gpg))
    project = ProjectDir(str(tmp_path / "example"), create=True,
                         project_type="modern", encrypt="git-crypt",
                         keys="test@example.org",
                         config=make_configuration(raw))
    monkeypatch.setattr(projectdir_module, "run_hooks",
                        mock.Mock(return_value=True))
    monkeypatch.setattr(ProjectDir, "_create_modern_project", mock.Mock())
    repo = mock.Mock()
    monkeypatch.setattr(projectdir_module.git, "Repo",
                        mock.Mock(init=mock.Mock(return_value=repo)))
    # The first Popen is the gpg probe of the recipients, which must
    # succeed for the flow to reach the git-crypt steps
    probe = mock.MagicMock()
    probe.__enter__.return_value.communicate.return_value = (b"", b"")
    probe.__enter__.return_value.poll.return_value = 0
    probe.__enter__.return_value.returncode = 0
    process = mock.Mock(returncode=1)
    process.communicate.return_value = (b"", b"")
    monkeypatch.setattr(projectdir_module.subprocess, "Popen",
                        mock.Mock(side_effect=[probe, process]))
    monkeypatch.chdir(tmp_path)

    with pytest.raises(ChildProcessError, match="git-crypt"):
        project.create(git_repo=True)

    process.communicate.assert_called_once_with()


def test_create_aborts_when_git_crypt_cannot_add_a_user(
        tmp_path, monkeypatch, gpg_stub):
    """A git-crypt failure while adding a user aborts the project
    creation with an error exit code instead of reporting success."""
    gpg = gpg_stub()
    raw = dict(DEFAULT_PROJECT_RAW, git={"init_message": "Initialize"},
               binaries=dict(DEFAULT_PROJECT_RAW["binaries"], gpg=gpg))
    project = ProjectDir(str(tmp_path / "example"), create=True,
                         project_type="modern", encrypt="git-crypt",
                         keys="test@example.org",
                         config=make_configuration(raw))
    monkeypatch.setattr(projectdir_module, "run_hooks",
                        mock.Mock(return_value=True))
    monkeypatch.setattr(ProjectDir, "_create_modern_project", mock.Mock())
    repo = mock.Mock()
    monkeypatch.setattr(projectdir_module.git, "Repo",
                        mock.Mock(init=mock.Mock(return_value=repo)))
    probe = mock.MagicMock()
    probe.__enter__.return_value.communicate.return_value = (b"", b"")
    probe.__enter__.return_value.poll.return_value = 0
    probe.__enter__.return_value.returncode = 0
    init_process = mock.Mock(returncode=0)
    init_process.communicate.return_value = (b"", b"")
    user_process = mock.Mock(returncode=1)
    user_process.communicate.return_value = (b"", b"")
    monkeypatch.setattr(projectdir_module.subprocess, "Popen",
                        mock.Mock(side_effect=[probe, init_process,
                                               user_process]))
    monkeypatch.chdir(tmp_path)

    with pytest.raises(ChildProcessError, match="add the GPG user"):
        project.create(git_repo=True)

    user_process.communicate.assert_called_once_with()


def test_enable_venv_collections_requirements_without_the_comment(tmp_path):
    project = make_project_at(tmp_path)
    requirements = write_collections_requirements(
            tmp_path,
            "---\ncollections:\n\n"
            "  #- name: 'debops.debops'\n"
            "  #  version: '*'\n")

    project._enable_venv_collections_requirements()

    content = requirements.read_text()
    assert content.count("- name: 'debops.debops'") == 1
    assert "  - name: 'debops.debops'\n" in content


def test_enable_venv_collections_requirements_with_a_tampered_comment(
        tmp_path):
    project = make_project_at(tmp_path)
    requirements = write_collections_requirements(
            tmp_path,
            "---\ncollections:\n\n"
            "  # my own note about the collection\n"
            "  #- name: 'debops.debops'\n"
            "  #  version: '*'\n")

    project._enable_venv_collections_requirements()

    content = requirements.read_text()
    # The user's own comment is preserved, the entry is activated
    assert "  # my own note about the collection\n" in content
    assert "  - name: 'debops.debops'\n" in content
    assert "#- name: 'debops.debops'" not in content


def test_enable_venv_collections_requirements_without_a_version(tmp_path):
    project = make_project_at(tmp_path)
    requirements = write_collections_requirements(
            tmp_path,
            "---\ncollections:\n\n"
            "  #- name: 'debops.debops'\n")

    project._enable_venv_collections_requirements()

    content = requirements.read_text()
    assert "  - name: 'debops.debops'\n" in content
    # The entry is static; the installed version is pinned in the lock file
    assert "    version: '*'\n" in content


def test_enable_venv_collections_requirements_repairs_a_broken_stub(
        tmp_path):
    """The stub written with a broken indent is replaced in place."""
    project = make_project_at(tmp_path)
    requirements = write_collections_requirements(
            tmp_path,
            "---\ncollections:\n\n"
            "# Uncomment this if you want to use DebOps Collection from "
            "Ansible Galaxy\n"
            "  # instead of the one included in the DebOps Python package.\n"
            "  #- name: 'debops.debops'\n"
            "  #  version: '*'\n")

    project._enable_venv_collections_requirements()

    content = requirements.read_text()
    assert content.count("- name: 'debops.debops'") == 1
    assert "  - name: 'debops.debops'\n" in content
    assert "Uncomment this" not in content


def render_requirements_yml(**kwargs):
    """Render the 'requirements.yml' project template the same way the
    project creation does."""
    import jinja2
    import pkgutil
    template = jinja2.Template(
            pkgutil.get_data('debops',
                             os.path.join('_data',
                                          'templates',
                                          'projectdir',
                                          'modern',
                                          'requirements.yml.j2'))
            .decode('utf-8'), trim_blocks=True)
    return template.render(**kwargs) + '\n'


def test_requirements_yml_stub_branch_is_indented_and_trimmed():
    content = render_requirements_yml(include_debops_collection=False)

    assert "\n  #- name: 'debops.debops'\n" in content
    assert "\n  #  version: '*'\n" in content
    assert "\n  # Uncomment this" in content
    # No content at column 0 below the 'collections:' key
    for line in content.split("collections:\n", 1)[1].splitlines():
        assert line == "" or line.startswith(" ")
    assert content.endswith("\n") and not content.endswith("\n\n")


def test_requirements_yml_collection_branch_is_indented_and_trimmed():
    content = render_requirements_yml(include_debops_collection=True)

    assert "\n  - name: 'debops.debops'\n    version: '*'\n" in content
    assert "\n  # The DebOps Collection" in content
    for line in content.split("collections:\n", 1)[1].splitlines():
        assert line == "" or line.startswith(" ")
    assert content.endswith("\n") and not content.endswith("\n\n")


def test_venv_path_defaults_to_the_project_subdirectory(tmp_path):
    project = make_project_at(tmp_path)
    project.config = make_venv_config(tmp_path)

    assert project._venv_path() == str(tmp_path / ".debops" / "venv")


def test_venv_path_accepts_an_absolute_path(tmp_path):
    project = make_project_at(tmp_path)
    project.config = make_venv_config(tmp_path)
    project.config.raw["project"]["venv"]["path"] = "/shared/venv"

    assert project._venv_path() == "/shared/venv"


def test_venv_path_expands_a_tilde(tmp_path):
    project = make_project_at(tmp_path)
    project.config = make_venv_config(tmp_path)
    project.config.raw["project"]["venv"]["path"] = "~/shared/venv"

    assert project._venv_path() == (os.path.expanduser("~")
                                    + "/shared/venv")


def test_update_venv_binaries_points_the_ansible_binaries_at_the_venv(
        tmp_path):
    project = make_project_at(tmp_path)
    project.config = make_venv_config(tmp_path)
    project.config.raw["binaries"] = {}
    project.config.merge = mock.Mock(side_effect=lambda data, **kwargs: (
        project.config.raw["binaries"].update(data["binaries"])))

    project._update_venv_binaries()

    venv_bin = str(tmp_path / ".debops" / "venv" / "bin")
    assert project.config.raw["binaries"]["ansible-playbook"] == (
            venv_bin + "/ansible-playbook")
    assert project.config.raw["binaries"]["ansible-galaxy"] == (
            venv_bin + "/ansible-galaxy")


def test_apply_venv_runtime_computes_binaries_and_path(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", "/usr/bin")
    project = make_project_at(tmp_path)
    project.config = make_venv_config(tmp_path)
    project.config.raw["binaries"] = {}
    project.config.merge = mock.Mock(side_effect=lambda data, **kwargs: (
        project.config.raw["binaries"].update(data["binaries"])))
    project.config.set_env = lambda key, value: (
        project.config._env_vars.__setitem__(key, value))

    project._apply_venv_runtime()

    venv_bin = str(tmp_path / ".debops" / "venv" / "bin")
    assert project.config.raw["binaries"]["ansible"] == venv_bin + "/ansible"
    assert project.config._env_vars["PATH"] == venv_bin + ":/usr/bin"


def test_apply_venv_runtime_is_a_noop_when_not_enabled(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", "/usr/bin")
    project = make_project_at(tmp_path)
    project.config = make_venv_config(tmp_path, enabled=False)
    project.config.raw["binaries"] = {}
    project.config.merge = mock.Mock()

    project._apply_venv_runtime()

    assert project.config.raw["binaries"] == {}
    assert "PATH" not in project.config._env_vars


def test_enable_venv_python_scope_skips_the_collections_side(tmp_path,
                                                             monkeypatch):
    project = enable_venv_project(tmp_path, monkeypatch,
                                  raw={"views": {}, "project": {}})
    rewrite = mock.Mock()
    monkeypatch.setattr(ProjectDir, "_rewrite_view_collections_path", rewrite)
    requirements = write_collections_requirements(
            tmp_path, "---\ncollections:\n\n" + COLLECTIONS_STUB)

    assert project.enable_venv(scope="python") is True

    assert (tmp_path / ".debops" / "conf.d" / "venv.yml").exists()
    rewrite.assert_not_called()
    # The 'debops.debops' entry is not activated
    assert "#- name: 'debops.debops'" in requirements.read_text()
    ProjectDir.refresh.assert_not_called()


def test_enable_venv_collections_scope_skips_the_python_side(tmp_path,
                                                             monkeypatch):
    project = enable_venv_project(tmp_path, monkeypatch,
                                  raw={"views": {}, "project": {}})
    requirements = write_collections_requirements(
            tmp_path, "---\ncollections:\n\n" + COLLECTIONS_STUB)

    assert project.enable_venv(scope="collections") is True

    # No virtual environment configuration is written
    assert not (tmp_path / ".debops").exists()
    # The 'debops.debops' entry is activated
    assert "  - name: 'debops.debops'\n" in requirements.read_text()


def test_enable_venv_refreshes_when_a_view_changes(tmp_path, monkeypatch):
    project = enable_venv_project(tmp_path, monkeypatch,
                                  raw={"views": {"system": {}},
                                       "project": {}})
    conf_d = tmp_path / ".debops" / "conf.d"
    conf_d.mkdir(parents=True)
    (conf_d / "view-system.yml").write_text(
            "views:\n"
            "  system:\n"
            "    ansible:\n"
            "      defaults:\n"
            "        collections_path: '~/x:~/.ansible/collections'\n")

    assert project.enable_venv(scope="collections") is True

    ProjectDir.refresh.assert_called_once_with()
    content = (conf_d / "view-system.yml").read_text()
    assert "collections_path: '${DEBOPS_PROJECT_PATH}/ansible/collections'" in content


def test_enable_venv_rejects_an_unknown_scope(tmp_path, monkeypatch):
    project = enable_venv_project(tmp_path, monkeypatch,
                                  raw={"views": {}, "project": {}})

    with pytest.raises(ValueError, match="scope"):
        project.enable_venv(scope="bogus")


def test_ensure_collections_lock_unignored_inserts_the_negation(tmp_path):
    project = make_project_at(tmp_path)
    (tmp_path / ".gitignore").write_text(
            "/ansible/collections/*\n!/ansible/collections/requirements.yml\n")

    assert project._ensure_collections_lock_unignored() is True
    assert project._ensure_collections_lock_unignored() is False

    lines = (tmp_path / ".gitignore").read_text().splitlines()
    assert lines == ["/ansible/collections/*",
                     "!/ansible/collections/requirements.yml",
                     "!/ansible/collections/requirements.lock.yml"]


def test_ensure_collections_lock_unignored_appends_without_the_marker(
        tmp_path):
    project = make_project_at(tmp_path)
    (tmp_path / ".gitignore").write_text("/ansible/collections/*\n")

    assert project._ensure_collections_lock_unignored() is True

    lines = (tmp_path / ".gitignore").read_text().splitlines()
    assert lines[-1] == "!/ansible/collections/requirements.lock.yml"


def test_ensure_collections_lock_unignored_ignores_other_files(tmp_path):
    project = make_project_at(tmp_path)
    (tmp_path / ".gitignore").write_text("/.debops/venv/\n")

    assert project._ensure_collections_lock_unignored() is False
    assert (tmp_path / ".gitignore").read_text() == "/.debops/venv/\n"


def test_load_specs_reports_overlapping_definitions(tmp_path, caplog):
    first = tmp_path / "first.yml"
    second = tmp_path / "second.yml"
    first.write_text("version: 0\nfiles:\n  hosts: first\n")
    second.write_text("version: 0\nfiles:\n  hosts: second\n")
    project = make_project_at(tmp_path)
    project.view = "system"

    with caplog.at_level(logging.NOTICE, logger="debops.core.projectdir"):
        files, keep = project._load_specs(
            str(tmp_path / "inventory"),
            spec_sources=[str(first), str(second)])

    assert files == {"hosts": "second"}
    assert keep == []
    assert 'File "hosts" from' in caplog.text
    assert "replaces an earlier definition" in caplog.text


def test_load_spec_source_rejects_a_terminal_stdin(tmp_path, monkeypatch):
    project = make_project_at(tmp_path)
    monkeypatch.setattr(projectdir_module.sys, "stdin",
                        SimpleNamespace(isatty=lambda: True))

    with pytest.raises(ValueError, match="standard input"):
        project._load_spec_source("-")


def test_process_spec_logs_a_dry_run(tmp_path, caplog):
    project = make_project_at(tmp_path)
    project._load_specs = mock.Mock(return_value=({"hosts": "x"}, []))
    project._report_spec_result = mock.Mock()
    inventory = SimpleNamespace(path=str(tmp_path),
                                apply_spec=mock.Mock(return_value={}))

    with caplog.at_level(logging.INFO, logger="debops.core.projectdir"):
        project._process_spec(inventory, frozenset(), dry_run=True)

    assert "will not be written to disk" in caplog.text
    inventory.apply_spec.assert_called_once_with(
            {"hosts": "x"}, pre_existing=frozenset(), overwrite=False,
            dry_run=True, keep=[])
    project._report_spec_result.assert_called_once_with(
            {}, os.path.realpath(str(tmp_path)), True)


def test_process_spec_inspects_without_files(tmp_path):
    project = make_project_at(tmp_path)
    project._load_specs = mock.Mock(return_value=({}, []))
    project.show_inventory = mock.Mock()
    inventory = SimpleNamespace(path=str(tmp_path))

    project._process_spec(inventory, frozenset(), inspect_mode="graph")

    project.show_inventory.assert_called_once_with(
            inventory, {}, frozenset(), [], inspect_mode="graph",
            inspect_host=None, dry_run=False, force=False)


# ProjectDir construction
#
# The tests below run the real '__init__' against project trees in
# temporary directories. The 'Configuration' instance is real, but its
# system-wide constructor is bypassed: the merge, load and environment
# methods behave as in production without reading system paths.

DEFAULT_PROJECT_RAW = {
    "binaries": {
        "ansible": "ansible",
        "ansible-inventory": "ansible-inventory",
        "ansible-galaxy": "ansible-galaxy",
        "ansible-playbook": "ansible-playbook",
        "git": "git",
        "git-crypt": "git-crypt",
        "encfs": "encfs",
        "gpg": "gpg",
        "umount": "umount",
        "fusermount": "fusermount",
        "tofu": "tofu",
    },
}


@pytest.fixture(autouse=True)
def _restore_environ():
    """Keep the caller's project and inventory out of temporary projects."""
    saved = os.environ.copy()
    os.environ.pop("ANSIBLE_CONFIG", None)
    os.environ.pop("DEBOPS_ANSIBLE_INVENTORY", None)
    yield
    os.environ.clear()
    os.environ.update(saved)


def make_configuration(raw=None):
    config = Configuration.__new__(Configuration)
    config._env_files = []
    config._env_vars = {}
    config._env_overrides = []
    config._violations = []
    config._schema_source = "debops"
    config._schema_instance = None
    config._env_prefix = "DEBOPS_CONFIG__"
    config._config_files = []
    config._config = (dict(DEFAULT_PROJECT_RAW) if raw is None
                      else dict(raw))
    config._layers = [("defaults", "defaults",
                       copy.deepcopy(config._config))]
    config._resolved_tree = None
    return config


def write_legacy_project(tmp_path):
    (tmp_path / ".debops.cfg").write_text(
            "[debops]\nnamespace = debops\n")
    return tmp_path


def write_modern_project(tmp_path, conf_d=None):
    conf_d_dir = tmp_path / ".debops" / "conf.d"
    conf_d_dir.mkdir(parents=True)
    if conf_d is not None:
        (conf_d_dir / "project.yml").write_text(conf_d)
    return tmp_path


def open_project_with_views(tmp_path, selected, views):
    conf = "views:\n"
    for view in views:
        conf += (f"  {view}:\n"
                 "    ansible:\n"
                 "      defaults:\n"
                 f"        inventory: {view}/hosts\n")
    write_modern_project(tmp_path, conf)
    active = tmp_path / "ansible" / "views" / selected
    active.mkdir(parents=True)
    (active / "ansible.cfg").write_text("[defaults]\ninventory = initial\n")
    return ProjectDir(str(tmp_path), config=make_configuration(), view=selected)


def assert_active_view(project, view, inventory):
    path = os.path.join(project.path, "ansible", "views", view, "ansible.cfg")
    assert project.view == view
    assert project.ansible_cfg.path == path
    assert project.ansible_cfg.get_option("inventory") == inventory
    assert project.environment()["ANSIBLE_CONFIG"] == path
    assert AnsibleProjectRunner(project)._inventory_paths == [inventory]


@pytest.mark.parametrize("selected", ["system", "web"])
def test_refresh_updates_the_selected_view(tmp_path, selected):
    views = ("system", "web")
    project = open_project_with_views(tmp_path, selected, views)

    project.refresh()

    for view in views:
        cfg = configparser.ConfigParser()
        cfg.read(tmp_path / "ansible" / "views" / view / "ansible.cfg")
        assert cfg["defaults"]["inventory"] == f"{view}/hosts"
    assert_active_view(project, selected, f"{selected}/hosts")


def test_refresh_failure_does_not_select_another_view(tmp_path):
    project = open_project_with_views(tmp_path, "system", ("system", "web"))
    (tmp_path / "ansible" / "views" / "web" / "ansible.cfg").mkdir(parents=True)

    with pytest.raises(IsADirectoryError):
        project.refresh()

    assert_active_view(project, "system", "system/hosts")


def test_refresh_legacy_project_keeps_inventory_override(tmp_path, monkeypatch):
    monkeypatch.setenv("DEBOPS_ANSIBLE_INVENTORY", "custom")
    (tmp_path / ".debops.cfg").write_text("[ansible defaults]\ninventory = hosts\n")
    project = ProjectDir(str(tmp_path), config=make_configuration())

    project.refresh()

    assert project.ansible_cfg.path == str(tmp_path / "ansible.cfg")
    assert project.ansible_cfg.get_option("inventory") == "hosts"
    assert project.environment()["DEBOPS_ANSIBLE_INVENTORY"] == "custom"


def test_mkview_keeps_the_selected_view(tmp_path):
    project = open_project_with_views(tmp_path, "system", ("system",))

    project.mkview("web")

    assert (tmp_path / "ansible" / "views" / "web" / "ansible.cfg").is_file()
    assert_active_view(project, "system", "initial")


def test_reload_reads_the_selected_ansible_config(tmp_path, monkeypatch):
    project = open_project_with_views(tmp_path, "web", ("system", "web"))
    monkeypatch.setattr(projectdir_module, "Configuration", make_configuration)
    (tmp_path / "ansible" / "views" / "web" / "ansible.cfg").write_text(
        "[defaults]\ninventory = changed\n")

    project.reload()

    assert_active_view(project, "web", "changed")


def test_init_detects_a_legacy_project(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    write_legacy_project(tmp_path)

    project = ProjectDir(str(tmp_path), config=make_configuration())

    assert project.project_type == "legacy"
    assert project.name == os.path.basename(tmp_path)
    # The project context is recorded for the journal's correlation
    assert get_project_context() == "{}:system".format(os.path.basename(tmp_path))
    assert project.config.raw["views"]["system"]["debops"] == {
            "namespace": "debops"}
    # The option's origin is the legacy configuration file it came from
    assert project.config.config_origins(
            "views.system.debops.namespace") == [
        ("views.system.debops.namespace", "project",
         str(tmp_path / ".debops.cfg"), "debops")]
    assert project.config._env_vars["DEBOPS_PROJECT_PATH"] == str(tmp_path)
    assert project.config._env_vars["ANSIBLE_CONFIG"] == str(tmp_path / "ansible.cfg")
    assert (project.config._env_vars["DEBOPS_ANSIBLE_INVENTORY"]
            == str(tmp_path / "ansible" / "inventory"))


def test_init_detects_a_modern_project_from_a_subdirectory(
        tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    write_modern_project(tmp_path)
    subdir = tmp_path / "src" / "roles"
    subdir.mkdir(parents=True)

    project = ProjectDir(str(subdir), config=make_configuration())

    assert project.project_type == "modern"
    assert project.path == str(tmp_path)
    assert project.name == os.path.basename(tmp_path)
    assert project.view == "system"
    assert project.config._env_vars["DEBOPS_PROJECT_VIEW"] == "system"
    assert (project.config._env_vars["DEBOPS_ANSIBLE_INVENTORY"]
            == str(tmp_path / "ansible" / "views" / "system" / "inventory"))


def test_init_loads_the_view_dotenv(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    write_modern_project(tmp_path)
    view_dir = tmp_path / "ansible" / "views" / "system"
    view_dir.mkdir(parents=True)
    (view_dir / ".env").write_text("VIEW_LOCAL=from-view\n")

    project = ProjectDir(str(tmp_path), config=make_configuration())

    assert project.config._env_vars["VIEW_LOCAL"] == "from-view"


def test_init_the_view_dotenv_ranks_above_the_project_dotenv(
        tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    write_modern_project(tmp_path)
    (tmp_path / ".env").write_text("SHARED=from-project\n"
                                   "PROJECT_ONLY=1\n")
    view_dir = tmp_path / "ansible" / "views" / "system"
    view_dir.mkdir(parents=True)
    (view_dir / ".env").write_text("SHARED=from-view\n")

    project = ProjectDir(str(tmp_path), config=make_configuration())

    assert project.config._env_vars["SHARED"] == "from-view"
    assert project.config._env_vars["PROJECT_ONLY"] == "1"


def test_init_loads_the_legacy_view_dotenv_once(tmp_path, monkeypatch):
    """A legacy project's only view is the project root itself, whose
    '.env' is already loaded as the project environment."""
    monkeypatch.chdir(tmp_path)
    write_legacy_project(tmp_path)
    (tmp_path / ".env").write_text("ONCE=1\n")

    project = ProjectDir(str(tmp_path), config=make_configuration())

    assert project.config._env_vars["ONCE"] == "1"
    assert project.config._env_files.count(str(tmp_path / ".env")) == 1


def test_init_rejects_a_directory_without_a_project(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    with pytest.raises(NotADirectoryError):
        ProjectDir(str(tmp_path), config=make_configuration())


def test_init_create_flag_accepts_a_missing_project(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    project = ProjectDir(str(tmp_path), create=True,
                         config=make_configuration())

    assert project.project_type == "legacy"
    assert project.name == os.path.basename(tmp_path)
    assert project.config._env_vars["DEBOPS_PROJECT_PATH"] == str(tmp_path)


def test_init_create_flag_honors_the_type_argument(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    project = ProjectDir(str(tmp_path), create=True, project_type="modern",
                         config=make_configuration())

    assert project.project_type == "modern"
    assert project.name == os.path.basename(tmp_path)


def test_init_rejects_the_home_directory(tmp_path, monkeypatch):
    monkeypatch.setattr(projectdir_module, "DEBOPS_USER_HOME_DIR",
                        str(tmp_path))
    monkeypatch.chdir(tmp_path)

    with pytest.raises(IsADirectoryError):
        ProjectDir(str(tmp_path), config=make_configuration())


def test_init_anchors_the_project_at_the_ansible_config_directory(
        tmp_path, monkeypatch):
    project_dir = write_modern_project(tmp_path / "example")
    (project_dir / "ansible.cfg").write_text("")
    monkeypatch.setenv("ANSIBLE_CONFIG", str(project_dir / "ansible.cfg"))
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)

    project = ProjectDir(str(elsewhere), config=make_configuration())

    assert project.path == str(project_dir)
    assert project.project_type == "modern"
    assert os.getcwd() == str(elsewhere)


def test_init_leaves_the_working_directory_alone(tmp_path, monkeypatch):
    # The library must not move the process working directory; the
    # clients pass explicit directories instead
    project_dir = write_modern_project(tmp_path / "project")
    monkeypatch.chdir(tmp_path)

    ProjectDir(str(project_dir), config=make_configuration())

    assert os.getcwd() == str(tmp_path)


def test_init_picks_the_view_from_the_current_directory(tmp_path, monkeypatch):
    project_dir = tmp_path / "example"
    view_dir = project_dir / "ansible" / "views" / "web" / "site"
    view_dir.mkdir(parents=True)
    raw = dict(DEFAULT_PROJECT_RAW, views={"web": {}, "db": {}})
    monkeypatch.chdir(view_dir)

    project = ProjectDir(str(project_dir / "fresh"), project_type="modern",
                         create=True, config=make_configuration(raw),
                         cwd=str(view_dir))

    assert project.path == str(project_dir / "fresh")
    assert project.view == "web"
    assert project.config._env_vars["DEBOPS_PROJECT_VIEW"] == "web"


def test_init_without_a_working_directory_honors_the_explicit_view(
        tmp_path, monkeypatch):
    # The daemon's shape: no working directory context, the view comes
    # from the caller
    monkeypatch.chdir(tmp_path)
    write_modern_project(tmp_path, conf_d=(
        "views:\n  web: {}\n"))

    project = ProjectDir(str(tmp_path), view="web",
                         config=make_configuration())

    assert project.view == "web"


def test_init_without_a_working_directory_uses_the_default_view(
        tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    write_modern_project(tmp_path, conf_d=(
        "project:\n"
        "  default_view: web\n"
        "views:\n"
        "  web: {}\n"))

    project = ProjectDir(str(tmp_path), config=make_configuration())

    assert project.view == "web"


def test_init_rejects_an_unknown_view(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    write_modern_project(tmp_path)

    with pytest.raises(ViewNotFoundError):
        ProjectDir(str(tmp_path), view="nonexistent",
                   config=make_configuration())


def test_init_honors_the_default_view_option(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    write_modern_project(tmp_path, conf_d=(
        "project:\n"
        "  default_view: web\n"
        "views:\n"
        "  web: {}\n"))

    project = ProjectDir(str(tmp_path), config=make_configuration())

    assert project.view == "web"
    assert (project.config._env_vars["DEBOPS_ANSIBLE_INVENTORY"]
            == str(tmp_path / "ansible" / "views" / "web" / "inventory"))


def test_resolve_view_selects_the_explicit_view():
    assert ProjectDir.resolve_view(
        "/proj", "/proj", ["system", "web"], explicit="web") == "web"


def test_resolve_view_rejects_an_unknown_explicit_view():
    with pytest.raises(ViewNotFoundError):
        ProjectDir.resolve_view("/proj", "/proj", ["system"],
                                explicit="web")


def test_resolve_view_prefers_the_explicit_view_over_the_directory(tmp_path):
    cwd = tmp_path / "ansible" / "views" / "web"
    cwd.mkdir(parents=True)
    root = tmp_path / "proj"
    root.mkdir()
    assert ProjectDir.resolve_view(
        str(root), str(cwd), ["system", "web", "db"], explicit="db") == "db"


def test_resolve_view_picks_the_view_from_the_working_directory(tmp_path):
    # The cwd inside 'ansible/views/<name>' selects that view even when
    # the project root lies elsewhere
    cwd = tmp_path / "ansible" / "views" / "web" / "site"
    cwd.mkdir(parents=True)
    root = tmp_path / "proj"
    root.mkdir()
    assert ProjectDir.resolve_view(
        str(root), str(cwd), ["system", "web"]) == "web"


def test_resolve_view_walks_out_of_a_view_subdirectory(tmp_path):
    cwd = tmp_path / "ansible" / "views" / "web" / "site" / "deeper"
    cwd.mkdir(parents=True)
    root = tmp_path / "proj"
    root.mkdir()
    assert ProjectDir.resolve_view(
        str(root), str(cwd), ["system", "web"]) == "web"


def test_resolve_view_ignores_the_working_directory_at_the_root(tmp_path):
    # At the project root there is no view directory to walk out of
    root = tmp_path / "proj"
    (root / "ansible" / "views" / "web").mkdir(parents=True)
    assert ProjectDir.resolve_view(
        str(root), str(root), ["system", "web"]) == "system"


def test_resolve_view_leaves_an_ambiguous_directory_to_the_default(tmp_path):
    # Both 'web' and 'web/site' are prefixes of the current directory,
    # so the match is ambiguous and the default view applies
    cwd = tmp_path / "ansible" / "views" / "web" / "site"
    cwd.mkdir(parents=True)
    root = tmp_path / "proj"
    root.mkdir()
    assert ProjectDir.resolve_view(
        str(root), str(cwd), ["system", "web", "web/site"],
        default="system") == "system"


def test_resolve_view_falls_back_to_the_default_view():
    assert ProjectDir.resolve_view(
        "/proj", "/proj", ["system", "web"], default="web") == "web"


def test_resolve_view_defaults_to_the_system_view():
    assert ProjectDir.resolve_view("/proj", "/proj", ["system"]) == "system"


def test_resolve_view_picks_the_view_from_the_tofu_directory(tmp_path):
    """The complementary view trees resolve the same view: the cwd
    inside 'tofu/views/<name>' selects it like the 'ansible/views/'
    directory does."""
    cwd = tmp_path / "tofu" / "views" / "web" / "site"
    cwd.mkdir(parents=True)
    root = tmp_path / "proj"
    root.mkdir()
    assert ProjectDir.resolve_view(
        str(root), str(cwd), ["system", "web"]) == "web"


def test_resolve_view_walks_out_of_a_tofu_view_subdirectory(tmp_path):
    cwd = tmp_path / "tofu" / "views" / "web" / "secret" / "plans"
    cwd.mkdir(parents=True)
    root = tmp_path / "proj"
    root.mkdir()
    assert ProjectDir.resolve_view(
        str(root), str(cwd), ["system", "web"]) == "web"


def test_resolve_view_resolves_the_same_view_from_both_tool_trees(
        tmp_path):
    ansible_dir = tmp_path / "proj" / "ansible" / "views" / "web"
    tofu_dir = tmp_path / "proj" / "tofu" / "views" / "web"
    ansible_dir.mkdir(parents=True)
    tofu_dir.mkdir(parents=True)
    assert ProjectDir.resolve_view(
        str(tmp_path / "proj"), str(ansible_dir), ["web"]) == "web"
    assert ProjectDir.resolve_view(
        str(tmp_path / "proj"), str(tofu_dir), ["web"]) == "web"


def test_resolve_view_refuses_an_unregistered_tofu_view_directory(
        tmp_path):
    """A view directory which the project does not define refuses the
    resolution: falling back to the default view would run the
    operation against a different view than the directory the
    operator stands in."""
    cwd = tmp_path / "tofu" / "views" / "dev"
    cwd.mkdir(parents=True)
    root = tmp_path / "proj"
    root.mkdir()
    with pytest.raises(ViewNotFoundError, match="does not define"):
        ProjectDir.resolve_view(
            str(root), str(cwd), ["system", "web"])


def test_resolve_view_refuses_an_unregistered_ansible_view_directory(
        tmp_path):
    cwd = tmp_path / "ansible" / "views" / "dev"
    cwd.mkdir(parents=True)
    root = tmp_path / "proj"
    root.mkdir()
    with pytest.raises(ViewNotFoundError, match="does not define"):
        ProjectDir.resolve_view(
            str(root), str(cwd), ["system", "web"])


def test_resolve_view_is_lenient_when_not_strict(tmp_path):
    """The project creation resolves leniently: the views of the new
    project do not exist yet, the enclosing view directory of another
    project does not refuse the resolution."""
    cwd = tmp_path / "tofu" / "views" / "dev"
    cwd.mkdir(parents=True)
    root = tmp_path / "proj"
    root.mkdir()
    assert ProjectDir.resolve_view(
        str(root), str(cwd), [], strict=False) == "system"


def test_resolve_view_ignores_a_root_nested_in_a_view_tree(tmp_path):
    """A project whose root lies inside the view tree of another
    project resolves through its configuration: the enclosing view
    directory is the project root itself, not view intent."""
    root = tmp_path / "ansible" / "views" / "proj"
    (root / "work").mkdir(parents=True)
    assert ProjectDir.resolve_view(
        str(root), str(root / "work"), ["system"]) == "system"


def test_init_merges_the_project_environment_file(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    write_modern_project(tmp_path)
    (tmp_path / ".debops" / "environment").write_text(
            "DEBOPS_TEST_MARKER=from-file\n")

    project = ProjectDir(str(tmp_path), config=make_configuration())

    assert project.config._env_vars["DEBOPS_TEST_MARKER"] == "from-file"


def test_init_keeps_an_existing_inventory_environment(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    write_legacy_project(tmp_path)
    monkeypatch.setenv("DEBOPS_ANSIBLE_INVENTORY", "/custom/inventory")

    project = ProjectDir(str(tmp_path), config=make_configuration())

    # The ambient value wins over the generated one, so the inventory
    # path is not recorded
    assert "DEBOPS_ANSIBLE_INVENTORY" not in project.config._env_vars


def test_init_applies_the_venv_runtime(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    write_legacy_project(tmp_path)
    raw = dict(DEFAULT_PROJECT_RAW, project={"venv": {"enabled": True}})

    project = ProjectDir(str(tmp_path), config=make_configuration(raw))

    venv_bin = str(tmp_path / ".debops" / "venv" / "bin")
    assert project._commands["ansible-galaxy"] == os.path.join(
            venv_bin, "ansible-galaxy")
    assert project.config._env_vars["PATH"].startswith(venv_bin + os.pathsep)


def test_init_applies_the_tofu_runtime(tmp_path, monkeypatch):
    """The project open points the 'binaries.tofu' option at the
    managed binary of the version which the view pins, when it is
    installed: the effective binary is what 'debops config get'
    reports, the way the venv binaries point at the virtualenv."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(binary_module, "xdg_data_home", str(tmp_path))
    managed = binary_module.managed_binary_path("1.13.9")
    os.makedirs(os.path.dirname(managed))
    with open(managed, "w") as handle:
        handle.write("#!/bin/sh\nexit 0\n")
    os.chmod(managed, 0o755)
    write_modern_project(tmp_path, conf_d=(
        "views:\n"
        "  system:\n"
        "    tofu:\n"
        "      binary_version: '1.13.9'\n"))
    raw = dict(DEFAULT_PROJECT_RAW)
    raw["binaries"] = dict(DEFAULT_PROJECT_RAW["binaries"], tofu="tofu")

    project = ProjectDir(str(tmp_path), config=make_configuration(raw))

    assert project.view == "system"
    assert project.config.raw["binaries"]["tofu"] == managed


def test_init_keeps_the_configured_binary_without_the_managed_one(
        tmp_path, monkeypatch):
    """A view whose pinned binary is not installed keeps the
    configured option at the project open: the runtime resolution is
    conditional, the runner enforces the pin."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(binary_module, "xdg_data_home", str(tmp_path))
    write_modern_project(tmp_path, conf_d=(
        "views:\n"
        "  system:\n"
        "    tofu:\n"
        "      binary_version: '1.13.9'\n"))
    raw = dict(DEFAULT_PROJECT_RAW)
    raw["binaries"] = dict(DEFAULT_PROJECT_RAW["binaries"], tofu="tofu")

    project = ProjectDir(str(tmp_path), config=make_configuration(raw))

    assert project.config.raw["binaries"]["tofu"] == "tofu"


def test_init_detects_an_encrypted_inventory(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    write_modern_project(tmp_path, conf_d="views:\n  system: {}\n")
    (tmp_path / "ansible" / "views" / "system" / ".encfs.secret").mkdir(
            parents=True)

    project = ProjectDir(str(tmp_path), config=make_configuration())

    assert project.config.raw["views"]["system"]["encryption"] == {
            "enabled": True, "mounted": False, "type": "encfs"}


def test_mkview_refuses_the_hostile_view_names(tmp_path):
    """The view name lands in the configuration tree keys, the drop-in
    file names and the store paths of the view, and it is part of the
    MCP instance names; a name outside of the letters, the digits and
    the underscores is refused."""
    project = ProjectDir(str(tmp_path / "example"), create=True,
                         project_type="modern",
                         config=make_configuration())
    project.create(git_repo=False)

    with pytest.raises(ValueError):
        project.mkview(view="my.view")
    with pytest.raises(ValueError):
        project.mkview(view="has-dash")
    with pytest.raises(ValueError):
        project.mkview(view="-leading")
    with pytest.raises(ValueError):
        project.mkview(view="has space")


def test_create_refuses_a_dash_in_the_default_view(tmp_path):
    """'debops project init --default-view' validates the view name
    the same way 'debops project mkview' does."""
    project = ProjectDir(str(tmp_path / "example"), create=True,
                         project_type="modern",
                         config=make_configuration())

    with pytest.raises(ValueError):
        project.create(git_repo=False, default_view="has-dash")
    assert not (tmp_path / "example" / "ansible").exists()


def test_the_project_machinery_imports_without_dnspython():
    """The runners and the project directory import the ssh store
    substrate; the DNS resolver of the SSHFP verification stays out
    of the import graph."""
    code = ('import sys\n'
            'import debops.core.projectdir\n'
            'import debops.core.ansible.projectrunner\n'
            'sys.exit(1 if "dns.resolver" in sys.modules else 0)\n')
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join(
        [os.path.dirname(os.path.dirname(os.path.dirname(
            os.path.abspath(projectdir_module.__file__)))),
         env.get("PYTHONPATH", "")]).rstrip(os.pathsep)

    result = subprocess.run([sys.executable, "-c", code], env=env,
                            capture_output=True, text=True)

    assert result.returncode == 0, result.stderr


def test_the_pattern_reaches_the_generated_view_configuration(tmp_path):
    """A 'views.*' fragment ranks after the configuration layers which
    precede it and fills the view files which load after it: the
    generated 'ansible.cfg' of the existing and of the new view
    carries the pattern-provided option where the view files do not
    define it."""
    raw = dict(DEFAULT_PROJECT_RAW, views={
        "system": {"ansible": {"defaults": {"inventory": "hosts"}}}})
    config = make_configuration(raw)
    config._layers.append(
        ("project", "views-runlog.yml",
         {"views": {"*": {"ansible": {"defaults": {
             "callbacks_enabled": "timer"}}}}}))

    project = ProjectDir(str(tmp_path / "example"), create=True,
                         project_type="modern", config=config)
    project.create(git_repo=False)
    project.mkview(view="other")

    for view in ("system", "other"):
        cfg = configparser.ConfigParser()
        cfg.read(str(tmp_path / "example" / "ansible" / "views" /
                     view / "ansible.cfg"))
        assert cfg["defaults"]["callbacks_enabled"] == "timer"
