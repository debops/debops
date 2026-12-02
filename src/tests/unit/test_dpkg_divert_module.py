# Copyright (C) 2026 DebOps <https://debops.org/>
# SPDX-License-Identifier: GPL-3.0-or-later

"""Tests for the 'dpkg_divert' Ansible module shipped with DebOps."""

import errno
import importlib.util
import os
import sys
import types
import unittest
from unittest import mock

REPO_ROOT = os.path.realpath(os.path.join(
        os.path.dirname(__file__), '..', '..', '..'))

# Both copies of the module are tested so that they cannot drift apart.
MODULE_PATHS = [
    os.path.join(REPO_ROOT, 'ansible', 'plugins', 'modules',
                 'dpkg_divert.py'),
    os.path.join(REPO_ROOT, 'ansible', 'roles', 'ansible_plugins',
                 'library', 'dpkg_divert.py'),
]


class ModuleFailed(Exception):
    pass


def ansible_module_stubs():
    """Build a minimal 'ansible.module_utils' tree.

    The module under test imports two names from ansible, and the test
    mocks 'AnsibleModule' anyway. The stubs keep the load working on
    hosts without ansible-core, and keep the behavior identical in
    every CI job.
    """
    stubs = {}
    for name in ('ansible',
                 'ansible.module_utils',
                 'ansible.module_utils.basic',
                 'ansible.module_utils.common',
                 'ansible.module_utils.common.text',
                 'ansible.module_utils.common.text.converters'):
        stubs[name] = types.ModuleType(name)
    stubs['ansible.module_utils.basic'].AnsibleModule = type(
        'AnsibleModule', (), {})
    stubs['ansible.module_utils.common.text.converters'].to_native = (
        lambda obj, *args, **kwargs: str(obj))
    return stubs


class TestDpkgDivertUnlinkError(unittest.TestCase):

    def load_module(self, path):
        with mock.patch.dict(sys.modules, ansible_module_stubs()):
            spec = importlib.util.spec_from_file_location('dpkg_divert',
                                                          path)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
        return module

    def test_unlink_failure_is_reported_with_fail_json(self):
        for path in MODULE_PATHS:
            with self.subTest(path=os.path.relpath(path, REPO_ROOT)):
                dpkg_divert = self.load_module(path)

                fake = mock.Mock()
                fake.check_mode = False
                fake.params = {'path': '/etc/foo.conf', 'state': 'absent',
                               'package': None, 'divert': None,
                               'rename': False, 'delete': True,
                               'force': False}
                fake.get_bin_path.side_effect = (
                    lambda name, required=False: name)
                fake.run_command.return_value = (0, 'local diversion', '')
                fake.fail_json.side_effect = ModuleFailed

                with mock.patch.object(dpkg_divert, 'AnsibleModule',
                                       return_value=fake), \
                        mock.patch.object(dpkg_divert.os, 'unlink',
                                          side_effect=OSError(
                                              errno.EACCES,
                                              'Permission denied')):
                    with self.assertRaises(ModuleFailed):
                        dpkg_divert.main()

                kwargs = fake.fail_json.call_args.kwargs
                self.assertIn('unlinking failed', kwargs['msg'])
                self.assertEqual(kwargs['path'], '/etc/foo.conf')
