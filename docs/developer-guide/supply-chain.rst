.. Copyright (C) 2026 Maciej Delmanowski <drybjed@gmail.com>
.. Copyright (C) 2026 DebOps <https://debops.org/>
.. SPDX-License-Identifier: GPL-3.0-or-later

.. _supply_chain:

DebOps release chain of trust
=============================

Every DebOps release travels from the project maintainer's workstation to
the services you install from: PyPI, the GitHub Container Registry and
Ansible Galaxy. The documentation for the release travels to ReadTheDocs
the same way. Each step in this path preserves a cryptographic link back
to the maintainer's OpenPGP key. This page describes the chain and shows
the commands that verify every link. The examples use the ``v3.4.2``
release. Substitute the release you care about.

.. contents::
   :local:
   :depth: 2


How the chain works
-------------------

.. graphviz::

   digraph SupplyChain {

       // Project maintainer
       maintainer [label="Project maintainer" shape="plaintext"];
       workstation [shape="record" style="filled" fillcolor="mediumseagreen"
                    label="<git> Signed commits and tags|<collection> Signed collection tarball|<manifest> Signed MANIFEST.json"];

       monorepo [style="filled" fillcolor="limegreen" label="github.com/debops/debops"];
       actions [shape="diamond" style="filled" fillcolor="tomato2" label="GitHub Actions"];

       pypi [style="filled" fillcolor="steelblue3" label="PyPI"];
       ghcr [style="filled" fillcolor="deepskyblue3" label="GitHub Container Registry"];
       dockerhub [style="filled" fillcolor="deepskyblue3" label="Docker Hub"];
       galaxy [style="filled" fillcolor="orange2" label="Ansible Galaxy"];
       readthedocs [style="filled" fillcolor="slategray4" label="ReadTheDocs"];
       release [style="filled" fillcolor="khaki1" label="GitHub release"];

       { rank="source" maintainer }
       { rank="sink" pypi, ghcr, dockerhub, galaxy, readthedocs }

       maintainer -> workstation [label="OpenPGP signatures"];
       workstation:git -> monorepo [label="git push"];
       monorepo -> actions [label="Tag push"];

       actions -> pypi [color="steelblue3" fontcolor="steelblue3"
                        label="Trusted Publishing, PEP 740 attestations"];
       actions -> ghcr [color="deepskyblue3" fontcolor="deepskyblue3"
                        label="cosign signature, provenance attestation"];
       actions -> readthedocs [color="slategray4" fontcolor="slategray4"
                               label="Documentation upload"];
       ghcr -> dockerhub [style="dashed" color="deepskyblue3" label="Image mirror"];

       workstation:collection -> release [color="darkgoldenrod2"
                                          label="Tarball and detached signature"];
       workstation:manifest -> release [color="darkgoldenrod2"
                                        label="MANIFEST.json signature"];
       workstation:collection -> galaxy [color="orange2" fontcolor="orange2"
                                         label="Collection upload"];
   }

The release process starts on the project maintainer's workstation. The
:file:`bin/new-stable-release` script commits the release changes and
creates an annotated :command:`git` tag, signed with the maintainer's
OpenPGP key. The same script builds the DebOps Ansible Collection tarball
and signs it with a detached OpenPGP signature.

Pushing the tag to the `debops/debops`__ repository triggers the publishing
workflows in the monorepo:

.. __: https://github.com/debops/debops/

- The ``pypi-publish`` workflow builds the Python packages from the tag and
  publishes them on PyPI through `Trusted Publishing`__. PyPI verifies the
  workflow's OpenID Connect identity against the publisher configuration of
  the ``debops`` project and records a `PEP 740`__ attestation for every
  published file. The attestation binds each file to the workflow run and,
  through the tag, to the maintainer's signature.

- The ``publish-docker`` workflow builds the DebOps controller image and
  publishes it to the GitHub Container Registry. The workflow signs the
  image with :command:`cosign` using its OpenID Connect identity. It also
  records a `SLSA provenance`__ attestation in the GitHub attestation store
  and the image registry. When the maintainers configure the Docker Hub
  credentials in the repository, the workflow mirrors the image to the
  Docker Hub.

- The ``docs`` workflow builds the HTML documentation from the pushed
  commit and uploads it to ReadTheDocs through the direct upload
  mechanism. ReadTheDocs records the commit that the upload claims and
  publishes the record through its public API. The site itself carries no
  signature.

- The maintainer attaches the signed collection tarball and its signature
  to the GitHub release and publishes the tarball on `Ansible Galaxy`__.

.. __: https://docs.pypi.org/trusted-publishers/
.. __: https://peps.python.org/pep-0740/
.. __: https://slsa.dev/provenance/v1
.. __: https://galaxy.ansible.com/debops/debops

The :ref:`DebOps Code Signing Policy <debops_policy__code_signing_policy>`
defines the signing rules behind this process.


The maintainer OpenPGP key
--------------------------

All signatures in the chain come from one OpenPGP key. The main key of the
project maintainer, Maciej Delmanowski, has the fingerprint:

.. code-block:: none

   2706 7A91 D620 EE91 D503  09D9 2DCC F53E 9BC7 4BEC

A signing subkey of this key signs the release tags and the release
artifacts. Fetch the public key from a keyserver and compare the
fingerprint with the value above:

.. code-block:: console

   user@workstation:~$ gpg --keyserver hkps://keyserver.ubuntu.com \
                         --recv-keys 27067A91D620EE91D50309D92DCCF53E9BC74BEC

The fingerprint is the identity of the key. A keyserver can serve any key
under a given name, so compare the fingerprint against the value published
here.


Verify the git history
----------------------

Each release tag is an annotated :command:`git` tag with an OpenPGP
signature. The release commit carries a signature as well. In a clone of
the monorepo, verify the signature of a release tag:

.. code-block:: console

   user@workstation:~$ git verify-tag v3.4.2
   gpg: Signature made Wed Dec  9 00:24:09 2026 CET
   gpg:                using RSA key CAC76F1C774AD50FD129B92F375A77ECA0A04619
   gpg:                issuer "drybjed@drybjed.net"
   gpg: Good signature from "Maciej Delmanowski <drybjed@drybjed.net>" [unknown]
   gpg: WARNING: This key is not certified with a trusted signature!
   gpg:          There is no indication that the signature belongs to the owner.
   Primary key fingerprint: 2706 7A91 D620 EE91 D503  09D9 2DCC F53E 9BC7 4BEC
        Subkey fingerprint: CAC7 6F1C 774A D50F D129  B92F 375A 77EC A0A0 4619

The ``WARNING`` lines appear for every key that your keyring does not
certify. They do not mean that the signature failed. Compare the primary
key fingerprint against the value from the previous section. When the
fingerprints match, the signature is good.

You can also review the signature trail of the release history:

.. code-block:: console

   user@workstation:~$ git log --show-signature -1 v3.4.2


Verify the Python packages on PyPI
----------------------------------

The ``pypi-publish`` workflow publishes the stable releases on the `Python
Package Index`__. The workflow builds the packages from the release tag on
a GitHub-hosted runner and uploads them through `Trusted Publishing`__.
PyPI verifies the workflow's OpenID Connect identity against the publisher
configuration of the project. The configuration pins the workflow name and
the ``release`` environment. PyPI records a `PEP 740`__ attestation for
each published file.

.. __: https://pypi.org/project/debops/
.. __: https://docs.pypi.org/trusted-publishers/
.. __: https://peps.python.org/pep-0740/

Verify the attestation of a published package with the
``pypi-attestations`` tool:

.. code-block:: console

   user@workstation:~$ pipx install pypi-attestations
   user@workstation:~$ pypi-attestations verify pypi \
       --repository https://github.com/debops/debops \
       pypi:debops-3.4.2.tar.gz
   OK: debops-3.4.2.tar.gz
   user@workstation:~$ pypi-attestations verify pypi \
       --repository https://github.com/debops/debops \
       pypi:debops-3.4.2-py2.py3-none-any.whl
   OK: debops-3.4.2-py2.py3-none-any.whl

The ``--repository`` value is part of the verification. The command fails
when the attestation belongs to a different repository.

Two limits apply to this link of the chain:

- The workflow builds the packages on a GitHub-hosted runner. The
  attestation ties the published files to the signed tag through the
  workflow run. It does not tie them to a build on the maintainer's
  workstation.

- The :command:`pip` command does not verify PEP 740 attestations. Run the
  verification above when the provenance of a package matters to you. The
  `PyPI attestation documentation`__ lists the tools that can verify
  attestations.

.. __: https://docs.pypi.org/attestations/consuming-attestations/


Verify the container images
---------------------------

The ``publish-docker`` workflow builds the DebOps controller image on
every change of the ``master`` and ``stable-*`` branches and on every
release tag. A weekly rebuild folds in the Debian security updates. The
workflow publishes the image as ``ghcr.io/debops/debops`` with these tags:

- the branch name for branch builds: ``master``, ``stable-3.4`` and so on
- the release version without the ``v`` prefix for tag builds: ``3.4.2``
- ``latest``, updated on every release tag build

The workflow signs each image with :command:`cosign` in keyless mode. The
signing certificate carries the identity of the workflow run. The workflow
also records a `SLSA provenance`__ attestation in the GitHub attestation
store.

.. __: https://slsa.dev/provenance/v1

Verify the provenance of an image with the :command:`gh` command. Pin the
image by digest: resolve the digest of an image tag first. Then verify the
attestation against the digest.

.. code-block:: console

   user@workstation:~$ gh attestation verify \
       oci://ghcr.io/debops/debops@sha256:8708a510f8f71f68aa0222d48f9018d469520048c6f809e21d386fa14da7790f \
       -R debops/debops
   Loaded digest sha256:8708a510f8f71f68aa0222d48f9018d469520048c6f809e21d386fa14da7790f for oci://ghcr.io/debops/debops@sha256:8708a510f8f71f68aa0222d48f9018d469520048c6f809e21d386fa14da7790f
   Loaded 1 attestation from GitHub API

   The following policy criteria will be enforced:
   - Predicate type must match:................ https://slsa.dev/provenance/v1
   - Source Repository Owner URI must match:... https://github.com/debops
   - Source Repository URI must match:......... https://github.com/debops/debops
   - Subject Alternative Name must match regex: (?i)^https://github\.com/debops/debops/
   - OIDC Issuer must match:................... https://token.actions.githubusercontent.com

   ✓ Verification succeeded!

   The following 1 attestation matched the policy criteria

   - Attestation #1
     - Build repo:..... debops/debops
     - Build workflow:. .github/workflows/publish-docker.yml@refs/heads/master
     - Signer repo:.... debops/debops
     - Signer workflow: .github/workflows/publish-docker.yml@refs/heads/master

The :command:`cosign` tool reads the same attestation from the image
registry:

.. code-block:: console

   user@workstation:~$ cosign verify-attestation \
       --type https://slsa.dev/provenance/v1 \
       --certificate-identity-regexp \
         '^https://github.com/debops/debops/.github/workflows/publish-docker.yml@' \
       --certificate-oidc-issuer https://token.actions.githubusercontent.com \
       ghcr.io/debops/debops@sha256:8708a510f8f71f68aa0222d48f9018d469520048c6f809e21d386fa14da7790f

The identity constraint pins the verification to the ``publish-docker``
workflow of the ``debops/debops`` repository. An image signed by any other
workflow or repository fails the verification.


Verify the Ansible Collection
-----------------------------

The release script builds the DebOps Ansible Collection tarball on the
maintainer's workstation and signs it twice. The whole archive gets a
detached OpenPGP signature. The ``MANIFEST.json`` file inside it gets
one as well. That file carries the checksums of every file in the
collection, and :command:`ansible-galaxy` verifies it during the
installation. The script attaches all three files to the corresponding
`GitHub release`__. Ansible Galaxy hosts the same tarball and provides
no signatures of its own, so the release assets are the place to verify
the collection.

.. __: https://github.com/debops/debops/releases

The distribution server is part of the threat model. In December 2026,
attackers exploited a vulnerability in the Ansible Galaxy
infrastructure. The service went offline for the duration of the
investigation. A registry under attack can serve modified copies of the
collections it hosts, and version pinning does not catch the change.
The release-attached signatures defend against this vector. They verify
the collection against the maintainer's OpenPGP key, which the
distribution server does not control. See the `Lava Research Team
report`_ and the `Ansible Community announcement`_.

.. _Lava Research Team report: https://lava.security/blog/ansible-galaxy-compromise
.. _Ansible Community announcement: https://forum.ansible.com/t/galaxy-ansible-com-currently-down/47041

Verify the release archive
~~~~~~~~~~~~~~~~~~~~~~~~~~

Download the tarball and its signature from a release and verify the
signature:

.. code-block:: console

   user@workstation:~$ gh release download v3.4.2 -R debops/debops \
       -p 'debops-debops-3.4.2.tar.gz*'
   user@workstation:~$ gpg --verify debops-debops-3.4.2.tar.gz.asc \
                           debops-debops-3.4.2.tar.gz
   gpg: Signature made Wed Dec  9 00:27:41 2026 CET
   gpg:                using RSA key CAC76F1C774AD50FD129B92F375A77ECA0A04619
   gpg:                issuer "drybjed@drybjed.net"
   gpg: Good signature from "Maciej Delmanowski <drybjed@drybjed.net>" [unknown]
   gpg: WARNING: This key is not certified with a trusted signature!
   gpg:          There is no indication that the signature belongs to the owner.
   Primary key fingerprint: 2706 7A91 D620 EE91 D503  09D9 2DCC F53E 9BC7 4BEC

After the verification, the tarball can be installed directly with the
:command:`ansible-galaxy collection install` command.

Verify the collection during the installation
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The :command:`ansible-galaxy` installer can verify the collection
signature itself. It verifies a detached GPG signature over the
``MANIFEST.json`` file, which contains the checksums of every file in
the collection. The signature verification applies to the collections
installed from a distribution server like Ansible Galaxy. Installs from
a URL or a tarball file ignore the signatures.

Prepare the keyring that :command:`ansible-galaxy` uses and import the
maintainer's key into it:

.. code-block:: console

   user@workstation:~$ gpg --no-default-keyring --keyring ~/.ansible/pubring.kbx \
                         --keyserver hkps://keyserver.ubuntu.com \
                         --recv-keys 27067A91D620EE91D50309D92DCCF53E9BC74BEC

Then install the collection with the signature attached to the release:

.. code-block:: console

   user@workstation:~$ ansible-galaxy collection install 'debops.debops:3.4.2' \
       --signature https://github.com/debops/debops/releases/download/v3.4.2/debops-debops-3.4.2-MANIFEST.json.asc \
       --keyring ~/.ansible/pubring.kbx \
       --required-valid-signature-count +1

The ``+1`` requirement fails the installation when the signature is
missing or invalid. Without the plus sign, an unsigned collection
installs silently. Pass the ``--signature`` option on every
installation, because Ansible Galaxy provides no signatures of its own
and no way to discover the author's ones. The verification needs the
:command:`gpg` command on the controller and is available since
ansible-core 2.13. The :ref:`installation documentation <install>`
shows the same commands together with the :file:`requirements.yml`
form.


Verify the documentation
------------------------

The documentation site offers no signatures. ReadTheDocs serves the HTML
over TLS and provides no integrity mechanism for the content. The
publishing workflow leaves one trace: ReadTheDocs records the commit
that each upload claims and exposes the record through its public API.

Verify the record for a released version and compare the commit with the
release tag:

.. code-block:: console

   user@workstation:~$ curl -s \
       https://readthedocs.org/api/v3/projects/debops-direct/versions/v3.4.2/builds/ \
       | jq '.results[] | {id, commit, created, success}'
   {
     "id": 36499870,
     "commit": "2fb3ea2876353c5edc566dadfc2ef83786a7adcb",
     "created": "2026-12-08T23:44:26.667421Z",
     "success": true
   }
   user@workstation:~$ git rev-parse 'v3.4.2^{commit}'
   2fb3ea2876353c5edc566dadfc2ef83786a7adcb

The commit in the record is a claim made by the workflow run that held
the upload token. ReadTheDocs does not fetch or verify the commit, and
nothing binds the served HTML to it. The check shows that the upload
claims the release commit, not that the served bytes match it. Treat the
documentation site as the least verifiable link of the chain.


What the chain does not guarantee
---------------------------------

Each link in the chain has limits:

- The publishing workflows build the PyPI packages and the container images
  on GitHub-hosted runners. The attestations tie the artifacts to the
  signed tag, not to the maintainer's workstation.

- The GitHub account and the Actions infrastructure sit between the signed
  tag and the published artifacts. The signed tag is the anchor of the
  chain: it exists before anything is published, and you can verify it
  independently of GitHub's own records.

- Ansible Galaxy serves the collection tarball without signatures. The
  signed copy of the tarball lives in the GitHub release assets.

- The documentation site carries no signatures. The commit that
  ReadTheDocs records for each build is a claim of the uploading
  workflow run, and nothing binds the served HTML to that commit.

- The DebOps controller runs on tools published by other projects. Their
  release processes carry their own guarantees, described in
  :ref:`verify_upstream`. A compromised controller tool can run signed
  DebOps code with malicious intent.


See also
--------

- :ref:`debops_policy__code_signing_policy` - the signing policy of the
  project
- :ref:`verify_upstream` - verification of the upstream tools the DebOps
  controller depends on
- :doc:`/news/releases` - the release model and schedule
