# Copyright (C) 2026 Maciej Delmanowski <drybjed@gmail.com>
# Copyright (C) 2026 DebOps <https://debops.org/>
# SPDX-License-Identifier: GPL-3.0-or-later

"""Tests for the debops.tls fact pipeline.

The pipeline has two halves. The policy data template derives the
capability layer at deployment time (the supported subset of the
guideline group list in three tiers, the GnuTLS priority keywords
accepted on the host). The fact script is a static relay that reads
the deployed data file and prints it as local facts.

The template is rendered through Jinja with local implementations of
the ansible filters and tests it uses (extract, combine, match,
version, to_nice_json); they mirror the ansible semantics for the
inputs the guideline data contains. The tests exercise the derivation
with pinned probe fixtures representing the capability tiers of the
fleet: a bookworm host with OpenSSL 3.0 where the group enumeration is
unavailable, and a trixie host with OpenSSL 3.5 where it works.
"""

import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest

import jinja2

REPO_ROOT = os.path.realpath(os.path.join(
        os.path.dirname(__file__), '..', '..', '..'))
ROLE = os.path.join(REPO_ROOT, 'ansible', 'roles', 'tls')
DATA_TEMPLATE = os.path.join(ROLE, 'templates', 'etc', 'debops', 'data',
                             'tls', 'guidelines.json.j2')
SCRIPT_TEMPLATE = os.path.join(ROLE, 'templates', 'etc', 'ansible',
                               'facts.d', 'tls.fact.j2')
GUIDELINE = os.path.join(ROLE, 'files', 'data', 'tlsref.org', 'guidelines-6.0.json')

POLICY = {
    'tls_versions': ['TLSv1.2', 'TLSv1.3'],
    'tls_curves': ['X25519MLKEM768', 'X25519', 'prime256v1', 'secp384r1'],
}

CAPABILITY = {
    'group_aliases': {'prime256v1': 'secp256r1'},
    'openssl_min_group_versions': {'X25519MLKEM768': '3.5.0'},
}

GNUTLS_BOOKWORM = {
    'gnutls_cli': True,
    'gnutls_version': '3.7.9',
    'gnutls_accepted': ['+VERS-TLS1.3', '+VERS-TLS1.2', '+ECDHE-ECDSA',
                        '+ECDHE-RSA', '+CHACHA20-POLY1305', '+AES-128-GCM',
                        '+AES-256-GCM', '+AEAD', '+SIGN-ALL',
                        '+GROUP-X25519', '+GROUP-SECP256R1',
                        '+GROUP-SECP384R1'],
}

# GnuTLS 3.8.9 (trixie) rejects the ML-KEM hybrid group keyword; the
# accepted set is the classical one (verified live).
GNUTLS_TRIXIE = {
    'gnutls_cli': True,
    'gnutls_version': '3.8.9',
    'gnutls_accepted': ['+VERS-TLS1.3', '+VERS-TLS1.2', '+ECDHE-ECDSA',
                        '+ECDHE-RSA', '+CHACHA20-POLY1305', '+AES-128-GCM',
                        '+AES-256-GCM', '+AEAD', '+SIGN-ALL',
                        '+GROUP-X25519', '+GROUP-SECP256R1',
                        '+GROUP-SECP384R1'],
}


def version_tuple(text, length=3):
    parts = []
    for part in text.split('.'):
        if not part.isdigit():
            break
        parts.append(int(part))
    parts.extend([0] * (length - len(parts)))
    return tuple(parts[:length])


def build_render_environment():
    """A Jinja environment with the ansible filters and tests the
    policy data template uses, mirroring their semantics for the
    inputs the guideline data contains."""
    env = jinja2.Environment()

    def filter_extract(value, container):
        return container[value]

    def filter_combine(value, other):
        result = dict(value)
        result.update(other)
        return result

    def filter_match(value, pattern):
        return re.match(pattern, value) is not None

    def test_version(value, other, operator='>='):
        left, right = version_tuple(value), version_tuple(other)
        if operator == '>=':
            return left >= right
        raise NotImplementedError(operator)

    def test_match(value, pattern):
        return re.match(pattern, value) is not None

    env.filters.update({
        'extract': filter_extract,
        'combine': filter_combine,
        'match': filter_match,
        'to_nice_json': lambda value: json.dumps(value, indent=4,
                                                 sort_keys=True),
    })
    env.tests['version'] = test_version
    env.tests['match'] = test_match
    return env


def render_data_template(probes, profile='intermediate'):
    """Render the policy data template with a probe result set and
    return the parsed JSON document."""
    with open(GUIDELINE, encoding='utf-8') as fh:
        guideline = json.load(fh)
    env = build_render_environment()
    with open(DATA_TEMPLATE, encoding='utf-8') as fh:
        template = env.from_string(fh.read())
    context = {
        'tls__profile': profile,
        'tls__guideline_version': '6.0',
        'tls__guideline_url': 'https://data.tlsref.org/guidelines/6.0.json',
        'tls__guideline_fetched': '2026-12-07',
        'tls__group_aliases': CAPABILITY['group_aliases'],
        'tls__openssl_min_group_versions':
            CAPABILITY['openssl_min_group_versions'],
        'tls__gnutls_priority_keywords':
            ['NONE', '-VERS-ALL', '+ECDHE-ECDSA', '+ECDHE-RSA',
             '+CHACHA20-POLY1305', '+AES-128-GCM', '+AES-256-GCM',
             '+AEAD', '+SIGN-ALL'],
        'tls__gnutls_version_keywords': {
            'TLSv1.3': '+VERS-TLS1.3', 'TLSv1.2': '+VERS-TLS1.2'},
        'tls__gnutls_group_keywords': {
            'X25519MLKEM768': '+GROUP-X25519MLKEM768',
            'X25519': '+GROUP-X25519',
            'prime256v1': '+GROUP-SECP256R1',
            'secp384r1': '+GROUP-SECP384R1'},
        'tls__fact_policy': guideline['configurations'][profile],
        'tls__fact_probes': probes,
    }
    return json.loads(template.render(**context))


class DataTemplateTestCase(unittest.TestCase):

    def test_bookworm_tier_drops_the_hybrid_group(self):
        """On a bookworm-capable host (OpenSSL 3.0, no group
        enumeration), the version map filters the ML-KEM hybrid group
        and the accepted classical groups stay, in guideline order."""
        probes = {'openssl_version': '3.0.22', 'openssl_groups': None}
        probes.update(GNUTLS_BOOKWORM)
        data = render_data_template(probes)
        self.assertEqual(data['tls_curves_supported'],
                         ['X25519', 'prime256v1', 'secp384r1'])
        self.assertNotIn('+GROUP-X25519MLKEM768', data['ciphers']['gnutls'])
        self.assertEqual(data['openssl_version'], '3.0.22')
        self.assertEqual(data['gnutls_version'], '3.7.9')

    def test_trixie_tier_keeps_the_hybrid_group(self):
        """On a trixie host (OpenSSL 3.5 with the group enumeration),
        the ML-KEM hybrid group stays in the supported list when the
        enumeration reports it. The GnuTLS dialect of the same host
        stays classical-only: GnuTLS 3.8.9 rejects the ML-KEM group
        keyword (verified live)."""
        probes = {'openssl_version': '3.5.10',
                  'openssl_groups': ['x25519mlkem768', 'x25519',
                                     'secp256r1', 'secp384r1',
                                     'ffdhe2048']}
        probes.update(GNUTLS_TRIXIE)
        data = render_data_template(probes)
        self.assertEqual(data['tls_curves_supported'], POLICY['tls_curves'])
        self.assertNotIn('+GROUP-X25519MLKEM768', data['ciphers']['gnutls'])
        self.assertEqual(data['openssl_version'], '3.5.10')

    def test_guideline_values_publish_verbatim(self):
        """The policy values publish unchanged: the cipher lists, the
        TLS 1.3 suites, the certificate constraints."""
        probes = {'openssl_version': '3.0.22', 'openssl_groups': None}
        probes.update(GNUTLS_BOOKWORM)
        data = render_data_template(probes)
        self.assertEqual(data['ciphers']['openssl'],
                         ['ECDHE-ECDSA-AES128-GCM-SHA256',
                          'ECDHE-RSA-AES128-GCM-SHA256',
                          'ECDHE-ECDSA-AES256-GCM-SHA384',
                          'ECDHE-RSA-AES256-GCM-SHA384',
                          'ECDHE-ECDSA-CHACHA20-POLY1305',
                          'ECDHE-RSA-CHACHA20-POLY1305'])
        self.assertEqual(data['ciphersuites'],
                         ['TLS_AES_128_GCM_SHA256',
                          'TLS_AES_256_GCM_SHA384',
                          'TLS_CHACHA20_POLY1305_SHA256'])
        self.assertEqual(data['rsa_key_size'], 2048)
        self.assertEqual(data['maximum_certificate_lifespan'], 366)
        self.assertFalse(data['server_preferred_order'])

    def test_modern_profile_derives_its_own_version_keywords(self):
        """The 'modern' profile enables TLSv1.3 only; the derived
        GnuTLS dialect must not enable TLSv1.2 beside it."""
        probes = {'openssl_version': '3.5.10', 'openssl_groups': None}
        probes.update(GNUTLS_TRIXIE)
        data = render_data_template(probes, profile='modern')
        self.assertEqual(data['tls_versions'], ['TLSv1.3'])
        self.assertIn('+VERS-TLS1.3', data['ciphers']['gnutls'])
        self.assertNotIn('+VERS-TLS1.2', data['ciphers']['gnutls'])

    def test_absent_gnutls_falls_back_to_the_unprobed_base(self):
        """Without gnutls-cli the dialect publishes unprobed: the
        family and version keywords of the whitelist, which are valid
        across the supported GnuTLS releases. Group keywords never
        publish unprobed."""
        probes = {'openssl_version': '3.0.22', 'openssl_groups': None,
                  'gnutls_cli': False, 'gnutls_version': '',
                  'gnutls_accepted': []}
        data = render_data_template(probes)
        self.assertEqual(data['ciphers']['gnutls'],
                         ['NONE', '-VERS-ALL', '+ECDHE-ECDSA',
                          '+ECDHE-RSA', '+CHACHA20-POLY1305',
                          '+AES-128-GCM', '+AES-256-GCM', '+AEAD',
                          '+SIGN-ALL', '+VERS-TLS1.2', '+VERS-TLS1.3'])

    def test_data_file_publishes_only_documented_keys(self):
        """The data file contains only publishable policy values,
        which is what makes the pure fact relay safe: any internal
        key added to the template would end up in the published
        facts."""
        probes = {'openssl_version': '3.0.22', 'openssl_groups': None}
        probes.update(GNUTLS_BOOKWORM)
        data = render_data_template(probes)
        with open(GUIDELINE, encoding='utf-8') as fh:
            guideline_keys = set(
                json.load(fh)['configurations']['intermediate'])
        role_keys = {'profile', 'guideline_version', 'guideline_url',
                     'guideline_fetched', 'openssl_version',
                     'gnutls_version', 'tls_curves_supported'}
        self.assertEqual(set(data), guideline_keys | role_keys)


def render_fact_script(data_file):
    """Render the fact script template with a data file path and
    return the script source."""
    with open(SCRIPT_TEMPLATE, encoding='utf-8') as fh:
        source = fh.read()
    source = source.replace('{{tls__data_file | to_json}}',
                            json.dumps(data_file))
    source = source.replace("{{ ansible_python['executable'] }}",
                            sys.executable)
    return source


class FactScriptTestCase(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.tmpdir = tempfile.mkdtemp(prefix='debops-tls-test-')
        cls.data_file = os.path.join(cls.tmpdir, 'guidelines.json')
        with open(cls.data_file, 'w', encoding='utf-8') as fh:
            json.dump(render_data_template(
                {'openssl_version': '3.0.22', 'openssl_groups': None,
                 'gnutls_cli': True, 'gnutls_version': '3.7.9',
                 'gnutls_accepted': ['+VERS-TLS1.3', '+VERS-TLS1.2',
                                     '+ECDHE-ECDSA', '+ECDHE-RSA',
                                     '+CHACHA20-POLY1305', '+AES-128-GCM',
                                     '+AES-256-GCM', '+AEAD', '+SIGN-ALL',
                                     '+GROUP-X25519', '+GROUP-SECP256R1',
                                     '+GROUP-SECP384R1']}), fh, indent=4)
        cls.script_path = os.path.join(cls.tmpdir, 'tls.fact')
        with open(cls.script_path, 'w', encoding='utf-8') as fh:
            fh.write(render_fact_script(cls.data_file))
        os.chmod(cls.script_path, 0o755)

    def _run(self, script_path):
        return subprocess.run([script_path], capture_output=True,
                              text=True)

    def test_relay_publishes_the_deployed_data(self):
        """The relay reads the data file and prints it as JSON."""
        result = self._run(self.script_path)
        self.assertEqual(result.returncode, 0)
        data = json.loads(result.stdout)
        self.assertEqual(data['profile'], 'intermediate')
        self.assertIn('ciphers', data)

    def test_missing_data_file_publishes_nothing(self):
        """Without the policy data file the script publishes nothing:
        capability facts without the policy they qualify would leave
        the consumers a partial fact dict."""
        source = render_fact_script(
            os.path.join(self.tmpdir, 'missing.json'))
        script_path = os.path.join(self.tmpdir, 'tls.fact.missing')
        with open(script_path, 'w', encoding='utf-8') as fh:
            fh.write(source)
        os.chmod(script_path, 0o755)
        result = self._run(script_path)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout, '')


if __name__ == '__main__':
    unittest.main()
