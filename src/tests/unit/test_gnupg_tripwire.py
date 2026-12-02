# Copyright (C) 2026 Maciej Delmanowski <drybjed@gmail.com>
# Copyright (C) 2026 DebOps <https://debops.org/>
# SPDX-License-Identifier: GPL-3.0-or-later

"""The hermeticity guard of the unit suite: the GnuPG scratch home
and its secret key canary."""

import os

from tests.unit.conftest import secret_key_material


def test_a_home_without_private_keys_reports_no_material(tmp_path):
    """A home which was never written and a home which only the
    read-only gpg use wrote -- the trustdb and the public keyring --
    carry no secret key material: the canary stays quiet."""
    assert secret_key_material(str(tmp_path)) == []
    os.makedirs(os.path.join(str(tmp_path), 'private-keys-v1.d'))
    assert secret_key_material(str(tmp_path)) == []


def test_lock_files_of_the_agent_are_not_material(tmp_path):
    """The lock files the gpg-agent holds during its operations are
    not key material: the canary ignores them."""
    private_keys = os.path.join(str(tmp_path), 'private-keys-v1.d')
    os.makedirs(private_keys)
    with open(os.path.join(private_keys,
                           'ABCDEF.lock'), 'w') as handle:
        handle.write('')
    assert secret_key_material(str(tmp_path)) == []


def test_a_secret_key_file_is_the_leak_signal(tmp_path):
    """A file in 'private-keys-v1.d' means key material was generated
    or imported during a test: the canary names it."""
    private_keys = os.path.join(str(tmp_path), 'private-keys-v1.d')
    os.makedirs(private_keys)
    with open(os.path.join(
            private_keys,
            'E3E6E43D84CB852EADB0051D0C0AF313E5FD9F80'), 'w') as handle:
        handle.write('secret key material')
    assert secret_key_material(str(tmp_path)) == [
        'E3E6E43D84CB852EADB0051D0C0AF313E5FD9F80']
