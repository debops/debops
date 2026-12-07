.. Copyright (C) 2026 Maciej Delmanowski <drybjed@gmail.com>
.. Copyright (C) 2026 DebOps <https://debops.org/>
.. SPDX-License-Identifier: GPL-3.0-only

Getting started
===============

.. only:: html

   .. contents::
      :local:


The published facts
-------------------

The role deploys a policy data file at
:file:`/etc/debops/data/tls/guidelines.json` and a fact script at
:file:`/etc/ansible/facts.d/tls.fact` on each host. The fact script
relays the policy data as the ``ansible_local.tls`` fact, which
contains the guideline values for the selected profile, among them
``tls_versions``, ``ciphers`` (in IANA, OpenSSL and GnuTLS dialects),
``ciphersuites``, ``tls_curves``, ``tls_curves_supported``, the
certificate constraints (``certificate_types``, ``certificate_curves``,
``certificate_signatures``, ``rsa_key_size``, the lifespans), and the
detected ``openssl_version`` and ``gnutls_version``. The fact also
carries the ``profile``, ``guideline_version``, ``guideline_url`` and
``guideline_fetched`` provenance keys.

The capability facts reflect the host at the last tls role run: the
capability probes run during the role deployment, not at fact
gathering. Run the ``scope/tls`` playbook after upgrading the TLS
libraries of a host for the published facts to track the upgrade.


Selecting a policy profile
--------------------------

The role selects a policy profile with :envvar:`tls__profile`. The
``intermediate`` profile enables TLSv1.2 and TLSv1.3 with a wide
client base; ``modern`` enables TLSv1.3 only:

.. code-block:: yaml

   tls__profile: 'modern'


Example inventory
-----------------

The :ref:`debops.tls` role is included in the DebOps common playbook
and in the DebOps bootstrap playbooks, therefore you don't need to do
anything special to enable it on a host. To disable the role on
selected hosts, set ``tls__enabled: False`` in their inventory
variables; the role then removes the deployed policy data file and the
fact script.


TLS configuration options in application services
-------------------------------------------------

No DebOps role consumes the published facts yet; consumer roles can
render their own service syntax from the published lists. The table
maps common TLS configuration options of the application services in
DebOps to the corresponding facts; the Jinja expressions are valid in
role defaults and templates.

.. table::

   ==============================  ====================================  =====================================================
   Application                      Configuration option                  Policy fact
   ==============================  ====================================  =====================================================
   nginx                           ``ssl_ciphers``                       ``ciphers.openssl | join(':')``
   nginx                           ``ssl_protocols``                     ``tls_versions | join(' ')``
   nginx                           ``ssl_conf_command Ciphersuites``     ``ciphersuites | join(':')``
   nginx                           ``ssl_ecdh_curve``                    leave unset; the library group list applies
   apache                          ``SSLCipherSuite``                    ``ciphers.openssl | join(':')``
   apache                          ``SSLProtocol``                       ``tls_versions``, ``+`` prefixed
   apache                          ``SSLOpenSSLConfCmd Ciphersuites``    ``ciphersuites | join(':')``
   postfix                         ``tls_high_cipherlist``               ``ciphers.openssl | join(':')``
   postfix                         ``tls_medium_cipherlist``             ``ciphers.openssl | join(':')``
   postfix                         ``smtpd_tls_mandatory_protocols``     ``'>=' ~ tls_versions | first``
   postgresql                      ``ssl_ciphers``                       ``ciphers.openssl | join(':')``
   postgresql                      ``ssl_min_protocol_version``          ``tls_versions | first``
   postgresql                      ``ssl_groups`` (PG 18)                ``tls_curves_supported | join(':')``
   postgresql                      ``ssl_tls13_ciphers`` (PG 18)         ``ciphersuites | join(':')``
   dovecot                         ``ssl_cipher_list``                   ``ciphers.openssl | join(':')``
   dovecot                         ``ssl_min_protocol``                  ``tls_versions | first``
   dovecot                         ``ssl_cipher_suites``                 ``ciphersuites | join(':')``
   slapd                           ``olcTLSCipherSuite``                 ``ciphers.openssl | join(':')`` [#]_
   mariadb                         ``ssl_cipher``                        ``ciphers.openssl | join(':')``
   mosquitto                       ``ciphers``                           ``ciphers.openssl | join(':')``
   bind                            tls block ``ciphers``                 ``ciphers.openssl | join(':')``
   bind                            tls block ``cipher-suites`` (9.20)    ``ciphersuites | join(':')``
   ==============================  ====================================  =====================================================

.. [#] On bookworm, slapd links GnuTLS and consumes
   ``ciphers.gnutls | join(':')`` instead; on trixie and newer, slapd
   links OpenSSL.

The OpenSSL cipher list serves every listed service on trixie. The
TLS 1.3 cipher suites are configurable in nginx, apache, dovecot,
mariadb, bind (``cipher-suites``) and postgresql
(``ssl_tls13_ciphers``); the remaining services select them through
the library defaults. The key exchange groups are published for
consumers that require an explicit group list; leave the curve
directives of a service unset where its library group list is
acceptable, so that the ML-KEM hybrid groups can be negotiated on
OpenSSL 3.5.


Verifying the published policy
------------------------------

The ``scope/tls/verify`` playbook checks the published configuration
against the TLS libraries of the host: the OpenSSL cipher list and the
derived GnuTLS priority string must be accepted by the host libraries
and enable exactly the published cipher suites. On the ``modern``
profile the OpenSSL check is skipped: a TLS 1.3 only policy has no
OpenSSL cipher list expression, and its suite set is validated by the
GnuTLS check. The verification fails closed on hosts without the
deployed facts.

.. code-block:: console

   debops run scope/tls/verify -l hostname

The verification checks the host libraries, not the correctness of the
policy itself: the guideline data is vendored from the authority, and
its integrity is maintained through the git history of this repository.


Updating the guideline data
---------------------------

The guideline snapshot is vendored in the role at
:file:`files/guideline-6.0.json`, and its provenance is recorded in
the :envvar:`tls__guideline_version`, :envvar:`tls__guideline_url` and
:envvar:`tls__guideline_fetched` variables. When the authority
publishes a new guideline, replace the vendored file, update the
provenance variables, and review the GnuTLS keyword mappings and the
OpenSSL version map; the update is designed to be a single commit.
The ``make versions`` command checks the vendored version against the
upstream tags through the role's uscan watch file,
:file:`meta/watch-tlsref-guideline`.

The TLSRef project tracks the open policy questions in its
`issue tracker`__. At the time of writing, two issues were pending:
whether P-384 should replace P-256 in the certificate recommendations,
and whether RSA-3072 should replace RSA-2048. Both were prompted by
the December 2026 post-quantum transition guidance.

.. __: https://github.com/tlsref/configurator/issues


Example playbook
----------------

If you are using this role without DebOps, here's an example Ansible
playbook that uses the ``debops.tls`` role:

.. literalinclude:: ../../../../ansible/playbooks/service/tls.yml
   :language: yaml
   :lines: 1,5-


Ansible tags
------------

You can use Ansible ``--tags`` or ``--skip-tags`` parameters to limit
what tasks are performed during an Ansible run.

Available role tags:

``role::tls``
  Main role tag.

``skip::tls``
  Skip the main role tasks.

``meta::facts``
  Deploy or remove the policy data file and the fact script; target or
  skip them independently of the role.
