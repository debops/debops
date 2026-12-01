# Copyright (C) 2026 DebOps <https://debops.org/>
# SPDX-License-Identifier: GPL-3.0-or-later

"""Tests for the 'dpkg_divert' Ansible module shipped with DebOps."""

import errno
import importlib.util
import os
import unittest
from unittest import mock

try:
    import ansible  # noqa: F401
except ImportError:
    ansible = None

REPO_ROOT = os.path.realpath(os.path.join(
        os.path.dirname(__file__), '..', '..', '..'))
MODULE_PATH = os.path.join(REPO_ROOT, 'ansible', 'plugins', 'modules',
                           'dpkg_divert.py')


class ModuleFailed(Exception):
    pass


@unittest.skipIf(ansible is None, 'Ansible is not installed')
class TestDpkgDivertUnlinkError(unittest.TestCase):

    def load_module(self):
        spec = importlib.util.spec_from_file_location('dpkg_divert',
                                                      MODULE_PATH)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def test_unlink_failure_is_reported_with_fail_json(self):
        dpkg_divert = self.load_module()

        fake = mock.Mock()
        fake.check_mode = False
        fake.params = {'path': '/etc/foo.conf', 'state': 'absent',
                       'package': None, 'divert': None, 'rename': False,
                       'delete': True, 'force': False}
        fake.get_bin_path.side_effect = lambda name, required=False: name
        fake.run_command.return_value = (0, 'local diversion', '')
        fake.fail_json.side_effect = ModuleFailed

        with mock.patch.object(dpkg_divert, 'AnsibleModule',
                               return_value=fake), \
                mock.patch.object(dpkg_divert.os, 'unlink',
                                  side_effect=OSError(errno.EACCES,
                                                      'Permission denied')):
            with self.assertRaises(ModuleFailed):
                dpkg_divert.main()

        kwargs = fake.fail_json.call_args.kwargs
        self.assertIn('unlinking failed', kwargs['msg'])
        self.assertEqual(kwargs['path'], '/etc/foo.conf')
