.. Copyright (C) 2026 Maciej Delmanowski <drybjed@gmail.com>
.. Copyright (C) 2026 DebOps <https://debops.org/>
.. SPDX-License-Identifier: GPL-3.0-or-later

.. _verify_upstream:

Verifying upstream releases
===========================

The DebOps controller runs on tools built by other projects: Python,
Ansible, OpenTofu, GnuPG and :command:`git`, on a Debian or Ubuntu
operating system. Each upstream project publishes its releases with its
own verification mechanisms, or with none. A tampered controller tool runs
signed DebOps code with malicious intent. The signatures on the DebOps
releases alone do not protect you. Verify the provenance of the controller
tooling with the mechanisms the upstream projects provide.

This page lists the mechanisms that the upstream projects document
themselves. The examples use current releases of each project. The page
also names the projects that publish no signatures.

.. contents::
   :local:
   :depth: 2


Debian package archives
-----------------------

The managed hosts and the Ansible controller receive most of their
software from the Debian or Ubuntu package archives. The
:manpage:`apt-secure(8)` manual page describes the mechanism. The archive
publishes signed ``Release`` files. :command:`apt` verifies them against
the keys in the ``debian-archive-keyring`` package before it installs any
package. The archive verification runs by default and needs no
configuration.

Third-party APT repositories need attention. Pin each repository key to
its repository with the ``signed-by`` option of the
:file:`sources.list` entries, so that one repository cannot sign packages
for another. The `Debian wiki`__ describes the current practice. Debian 13
("Trixie") removed the :command:`apt-key` command. Use the ``signed-by``
mechanism instead.

.. __: https://wiki.debian.org/DebianRepository/UseThirdParty


Python interpreters
-------------------

Debian and Ubuntu provide the :command:`python3` interpreter as a package,
covered by the archive check above. When you install a Python interpreter
from python.org instead, verify the release signatures. CPython changed
its signing mechanism with the 3.14 series (`PEP 761`__):

- Releases up to the 3.13 series carry OpenPGP signatures made by the
  release managers. The `OpenPGP metadata page`__ lists the key of each
  release manager.
- From the 3.14 series on, releases carry Sigstore signatures only. The
  `Sigstore metadata page`__ lists the signing identity of each release
  series.

.. __: https://peps.python.org/pep-0761/
.. __: https://www.python.org/downloads/metadata/pgp/
.. __: https://www.python.org/downloads/metadata/sigstore/

Verify a 3.13 series release with OpenPGP. The example verifies the
3.13.18 source release, signed by the 3.12 and 3.13 release manager key:

.. code-block:: console

   user@workstation:~$ gpg --keyserver hkps://keyserver.ubuntu.com \
                         --recv-keys A821E680E5FA6305
   user@workstation:~$ curl -O \
       https://www.python.org/ftp/python/3.13.18/Python-3.13.18.tgz
   user@workstation:~$ curl -O \
       https://www.python.org/ftp/python/3.13.18/Python-3.13.18.tgz.asc
   user@workstation:~$ gpg --verify Python-3.13.18.tgz.asc Python-3.13.18.tgz
   gpg: Good signature from "Thomas Wouters <thomas@python.org>" [unknown]
   gpg: WARNING: This key is not certified with a trusted signature!
   gpg:          There is no indication that the signature belongs to the owner.
   Primary key fingerprint: 7169 605F 62C7 5135 6D05  4A26 A821 E680 E5FA 6305

Compare the fingerprint against the one listed on the OpenPGP metadata
page for the release manager of your release.

Verify a 3.14 series release with Sigstore. The example checks the
3.14.11 source release, signed with the identity of the 3.14 and 3.15
release manager:

.. code-block:: console

   user@workstation:~$ pipx install sigstore
   user@workstation:~$ curl -O \
       https://www.python.org/ftp/python/3.14.11/Python-3.14.11.tgz
   user@workstation:~$ curl -O \
       https://www.python.org/ftp/python/3.14.11/Python-3.14.11.tgz.sigstore
   user@workstation:~$ python -m sigstore verify identity \
       --bundle Python-3.14.11.tgz.sigstore \
       --cert-identity hugo@python.org \
       --cert-oidc-issuer https://github.com/login/oauth \
       Python-3.14.11.tgz
   OK: Python-3.14.11.tgz


Ansible
-------

DebOps uses two Ansible distribution channels, and they differ sharply in
what they sign.

The ``ansible-community/ansible-build-data`` repository publishes the
``ansible`` meta-package on PyPI through Trusted Publishing. The
``debops[ansible]`` extra installs this meta-package. Its files carry `PEP
740`__ attestations since the 10.6.0 release:

.. __: https://peps.python.org/pep-0740/

.. code-block:: console

   user@workstation:~$ pypi-attestations verify pypi \
       --repository https://github.com/ansible-community/ansible-build-data \
       pypi:ansible-15.1.0-py3-none-any.whl
   OK: ansible-15.1.0-py3-none-any.whl

The ``ansible/ansible`` repository publishes the ``ansible-core`` package,
which the meta-package pulls in as a dependency, with a manual upload. The
package carries no attestations, and the releases attach no checksums or
signatures. Since the 2.15.0 release, the git tags are lightweight and
unsigned.

The "Verified" badge on the ``ansible/ansible`` release page marks
GitHub's own signature on the release commit. The release manager merges
the release pull request through the GitHub web interface, and GitHub
signs every commit created this way with its platform key. The badge
shows that a named GitHub account performed the merge on GitHub. It is
not a project signature, and it says nothing about the published
packages.

The signing discussion has a long public record. The request to sign
Ansible releases dates from 2016 (`issue #16871`__). A 2024 pull request
added signatures to the distribution packages. The maintainers closed it
unmerged in 2025, because PyPI accepts attestations only from Trusted
Publisher identities (`PR #84350`__). The proposal to publish
``ansible-core`` through GitHub Actions remains open (`PR #79469`__).

.. __: https://github.com/ansible/ansible/issues/16871
.. __: https://github.com/ansible/ansible/pull/84350
.. __: https://github.com/ansible/ansible/pull/79469

Until ``ansible-core`` gains signed releases, its provenance rests on the
TLS transport of PyPI. Where the operating system provides Ansible as a
package, the archive check above covers it.


OpenTofu
--------

The OpenTofu project signs each :command:`tofu` release twice: with
OpenPGP and with :command:`cosign` in keyless mode. The `standalone
installation documentation`__ shows the checksum and cosign verification
steps, and the official install script performs them automatically. After
you download the release archive and the ``SHA256SUMS`` file, verify the
checksum file:

.. __: https://opentofu.org/docs/intro/install/standalone/

.. code-block:: console

   user@workstation:~$ curl -O \
       https://github.com/opentofu/opentofu/releases/download/v1.13.13/tofu_1.13.13_SHA256SUMS
   user@workstation:~$ curl -O \
       https://github.com/opentofu/opentofu/releases/download/v1.13.13/tofu_1.13.13_SHA256SUMS.sig
   user@workstation:~$ curl -O \
       https://github.com/opentofu/opentofu/releases/download/v1.13.13/tofu_1.13.13_SHA256SUMS.pem
   user@workstation:~$ cosign verify-blob \
       --certificate-identity \
         'https://github.com/opentofu/opentofu/.github/workflows/release.yml@refs/heads/v1.13' \
       --signature tofu_1.13.13_SHA256SUMS.sig \
       --certificate tofu_1.13.13_SHA256SUMS.pem \
       --certificate-oidc-issuer https://token.actions.githubusercontent.com \
       tofu_1.13.13_SHA256SUMS
   Verified OK

The identity pins the verification to the OpenTofu release workflow on
the release branch of the series you install. Compare the downloaded
archives against the verified checksum file with
:command:`sha256sum --check`.

The same checksum file carries an OpenPGP signature made by the OpenTofu
release key. Fetch the key from the address published by the project and
compare the fingerprint:

.. code-block:: console

   user@workstation:~$ curl -fsSL https://get.opentofu.org/opentofu.asc | gpg --import
   user@workstation:~$ curl -O \
       https://github.com/opentofu/opentofu/releases/download/v1.13.13/tofu_1.13.13_SHA256SUMS.gpgsig
   user@workstation:~$ gpg --verify tofu_1.13.13_SHA256SUMS.gpgsig \
                           tofu_1.13.13_SHA256SUMS
   gpg: Good signature from "OpenTofu (This key is used to sign opentofu providers) <core@opentofu.org>" [unknown]
   Primary key fingerprint: E3E6 E43D 84CB 852E ADB0  051D 0C0A F313 E5FD 9F80

The `Deb repository page`__ lists the signing key of the OpenTofu APT
repository. :command:`apt` verifies it the same way as the Debian archive
keys.

.. __: https://opentofu.org/docs/intro/install/deb/


See also
--------

- :ref:`supply_chain` - the DebOps release chain of trust
- :doc:`/opentofu-guide/index` - the OpenTofu integration in DebOps
