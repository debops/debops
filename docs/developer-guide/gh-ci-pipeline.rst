.. Copyright (C) 2026 Maciej Delmanowski <drybjed@gmail.com>
.. Copyright (C) 2026 DebOps <https://debops.org/>
.. SPDX-License-Identifier: GPL-3.0-or-later

.. _gh_ci_pipeline:

GitHub Actions CI pipeline
==========================

The `DebOps CI Pipeline <https://github.com/debops/debops/blob/master/.github/workflows/debops-ci-pipeline.yml>`__
GitHub Actions workflow applies the DebOps playbooks defined in the role
manifest (:file:`lib/tests/gh-ci-pipeline/roles.yml`) on a GitHub-hosted
Ubuntu runner, using the :command:`debops` command. Each manifest entry is
tested in isolation: the playbook is applied twice, and the second
application must not report any changes - an idempotency check inherited
from the older GitLab CI-based "Jane" test framework.

The :command:`matrix.py` script in the same directory renders the manifest
into the workflow's job matrix. It is run by the workflow itself and can be
executed locally to preview or validate the manifest:

.. code-block:: console

   python3 lib/tests/gh-ci-pipeline/matrix.py --all

Role manifest
-------------

Each entry in :file:`roles.yml` describes a single test job. The fields
are:

``name``
  Unique identifier of the test entry, shown as the job name in the
  workflow. Entries that test the same playbook in different scenarios
  distinguish themselves here.

``role``
  Name of the role whose changes select the entry in path filtering.
  Defaults to the entry name. Set it explicitly when an entry tests
  a playbook under a scenario-specific name:

  .. code-block:: yaml

     - name: 'postgresql_server-replica'
       playbook: 'service/postgresql_server'
       role: 'postgresql_server'

``playbook``
  Playbook executed by :command:`debops run`, relative to the
  :file:`ansible/playbooks/` directory of a DebOps project. Defaults to
  the entry name. A list of playbooks can be specified instead, to apply
  them in order on the same host: the playbooks are applied one by one,
  and then the idempotency check re-applies each of them in the same
  order, so that later playbooks see the state applied by the earlier
  ones.

``always``
  When set, the entry runs on every CI invocation, regardless of the
  changed paths. The ``bootstrap`` and ``common`` playbooks are always
  tested this way, providing a base smoke test for each change.

``groups``
  List of Ansible inventory groups that the test host is added to before
  the playbook is applied. Most of the :file:`service/` playbooks only
  run against hosts in the ``debops_service_<name>`` group.

``inventoryspec``
  Inventory specification applied to the test project before the playbook
  runs, using the :command:`debops project refresh --template - --force`
  command. The value is an inventory specification YAML dictionary, see
  :ref:`inventory_specification` for its format. Use it to configure test
  scenarios: define the inventory hosts and groups, set group variables
  that select a specific service backend and so on. The specification is
  applied after the entry's ``groups`` and can replace the files generated
  during project initialization, including the :file:`hosts` file. The
  ``pipe()`` and ``include()`` functions of specification version 3 are
  not enabled in the pipeline.

  Related entries that test the same fixture share its contents through
  YAML anchors: the entry which defines the fixture names it, and the
  later entries reference it. Anchor definitions must precede the
  references in the manifest.

  The ``pre_script`` hook can prepare host state which the specification
  reads back. The storage jobs write a local fact file that exposes the
  device names assigned by the kernel, and the inventory specification
  references them through the ``ansible_local.ci_storage`` facts, because
  device names are not predictable across job runs.

``packages``
  List of APT packages installed on the runner in addition to the base
  set prepared by the workflow.

``pre_script``
  Shell commands executed in the project directory after its
  initialization, before the playbook is applied.

``post_script``
  Shell commands executed in the project directory with the virtualenv
  active after the playbook applications, used to test the service
  behavior. A non-zero exit status of the script fails the job.

``diagnostics``
  Shell commands executed when the job fails, used to dump the state of
  the service under test: health checks, the service journal,
  service-specific status queries. The output lands in the job log
  next to the failure. Generic system diagnostics - the failed systemd
  units, the journal tail, the disk and memory state, the listening
  ports - are collected for every job automatically.

``vars``
  Reserved for per-entry Ansible variable overrides. Not consumed yet;
  entries that define it are rejected by the :command:`matrix.py` script
  until support is implemented.

``runner``
  GitHub Actions runner image used by the job. Defaults to
  ``ubuntu-24.04``.

``timeout``
  Job timeout in minutes. Defaults to 30 minutes, so that a hung service
  cannot occupy a runner until the global 6 hour timeout.

``idempotency``
  ``strict`` (default) fails the job when the second playbook application
  still reports changes; ``advisory`` only issues a warning. Entries
  added to the manifest start as ``advisory`` and are flipped to
  ``strict`` once verified clean.

``schedule``
  Weekday of the daily sweep that applies the entry:
  ``monday`` through ``sunday``. The scheduled sweep runs one weekday
  shard per day, so the full manifest is tested every week even when
  the daily workload makes a full run impractical. Entries without a
  ``schedule`` field run in every sweep - new batches can land before
  their shards are picked. The field only affects the sweep: merge and
  pull request runs select their entries by changed paths.

``stage``
  Name of the stage in the dependency-ordered execution plan: entries
  of a later stage are skipped when an earlier stage fails, so a base
  role regression does not repeat itself in every dependent entry.
  The field is accepted by the :command:`matrix.py` script and not
  consumed yet; new batches can tag their entries before the stage
  gating is implemented.

``excluded``, ``reason``
  Entries that cannot be tested on the hosted runners are kept in the
  manifest with ``excluded: True`` and a ``reason`` field that documents
  why. The :command:`matrix.py` script skips them.

Path filtering
--------------

On pull requests, the workflow diffs the pull request against its base
branch and selects the entries to run:

- Entries marked as ``always`` are run unconditionally.
- Changes under a role tree select the entries whose ``role`` field
  matches that role, and the entries whose playbooks deploy that role
  as a dependency. Most :file:`service/` playbooks bundle the roles
  their service integrates with - the :file:`service/bind` playbook
  deploys :ref:`debops.resolvconf`, the :file:`service/rspamd`
  playbook deploys :ref:`debops.postfix` - so a change to a dependency
  role retests the services that consume it.
- Changes that affect the whole pipeline - shared Ansible configuration,
  the APT requirements used to prepare the environment, or a role without
  its own test entry - select the full matrix, since such a role can be
  a dependency of any playbook.
- Pushes to repository branches apply the same changed-path filtering
  against the commit before the push. Pushes that replace history or
  that fail to diff run the full matrix, and new branches do too.

Scheduled sweep
---------------

The `DebOps CI Pipeline sweep <https://github.com/debops/debops/blob/master/.github/workflows/debops-ci-pipeline-sweep.yml>`__
workflow runs daily and applies one weekday shard of the manifest,
selected by the :command:`matrix.py --day` option: the entries whose
``schedule`` field matches the weekday, plus the entries without a
``schedule`` field and the ``always`` entries. The sweep catches
environment drift that the merge pipeline cannot see, because the
runner images change from week to week without any manifest change
to mark it.

The sweep retries a failed playbook application once inside the job,
so that transient runner failures do not reach the results. When a
shard fails, a report job files one digest issue per weekday, labeled
``ci-failure`` and titled after the shard; the digest is updated in
place - with a comment only when the failed job set changes - while it
stays open, and closed by hand once the failure is resolved. The
report job does not run on green sweeps. The workflow needs the
``issues`` permission for the digest, which the merge pipeline does
not.

The base runner image
---------------------

The tests run on GitHub-hosted runners running the ``ubuntu-24.04`` image.
Unlike a freshly installed Ubuntu server, the image is a curated developer
toolset, rebuilt weekly; its exact contents at each build are listed in the
auto-generated `Ubuntu2404-Readme.md`__ file in the ``actions/runner-images``
repository, and the image version used by a job is visible in its log.

.. __: https://github.com/actions/runner-images/blob/main/images/ubuntu/Ubuntu2404-Readme.md

Most of the preinstalled software is inert, but some of it interacts with the
DebOps roles under test:

- The ``mysql`` and ``postgresql`` servers are installed, with a MySQL instance
  configured with the ``root``/``root`` credentials and an initialized
  PostgreSQL cluster, both with the service disabled. The
  :ref:`debops.mariadb_server` and :ref:`debops.postgresql_server` roles
  encounter existing cluster state instead of an empty host.
- The ``apache2`` and ``nginx`` servers are installed and preconfigured to
  listen on port 80, with the services inactive.
- The Docker daemon is running, together with containerd, Docker Compose and
  Podman; the :ref:`debops.docker_server` role replaces the daemon under it.
- PHP with the Xdebug extension, Ruby, Node.js with the ``n`` and ``nvm``
  version managers, and several OpenJDK releases are preinstalled, which
  changes what the :ref:`debops.php`, :ref:`debops.ruby`, :ref:`debops.nodejs`
  and :ref:`debops.java` roles find on the host.
- The systemd-resolved stub resolver owns the local DNS on ``127.0.0.53`` and
  the systemd-timesyncd service is active, which the :ref:`debops.unbound`,
  :ref:`debops.bind`, :ref:`debops.dnsmasq`, :ref:`debops.resolvconf` and
  :ref:`debops.ntp` roles need to account for.
- The ``openssh-server`` package is installed and its host keys exist, so the
  :ref:`debops.sshd` role does not exercise the fresh-install path.
- The platform itself provides facts that differ from a self-hosted host:
  the primary interface is managed by netplan and systemd-networkd, IPv6 is
  not available, a swap file is active and the hostname is a random
  runner-generated name.

The image does not ship snapd, unattended-upgrades, ufw or LXD, so the
corresponding interference present on a default Ubuntu installation does not
apply here.

The image contents change from week to week; the ``runner`` field of the
manifest entry pins the operating system release, while the image build rolls.
Role entries should not rely on the specific preinstalled versions, only on
their presence or absence.

Neutralizing image defaults
~~~~~~~~~~~~~~~~~~~~~~~~~~~

Entries that are affected by the preinstalled state use the ``pre_script``
and ``post_script`` hooks to compensate. Prefer asserting the state that
DebOps manages over removing the preinstalled one: a service test that
passes against the preinstalled server but fails against the DebOps-managed
one is exactly the regression the pipeline should catch.

Stop a preinstalled service before the playbook runs, so that the role
manages the service start and finds no competing daemon:

.. code-block:: yaml

   - name: 'docker_server'
     playbook: 'service/docker_server'
     pre_script: |
       sudo systemctl stop docker.service docker.socket containerd.service

Test the service through the socket or interface DebOps configures, so that
the test fails if the preinstalled server is answering instead of the
role-managed one:

.. code-block:: yaml

   - name: 'mariadb_server'
     playbook: 'service/mariadb_server'
     groups: [ 'debops_service_mariadb_server' ]
     post_script: |
       mariadb --socket /run/mysqld/mysqld.sock -e 'SELECT VERSION();'

Disable the daily APT maintenance timers when a job is sensitive to
background package operations holding the dpkg lock:

.. code-block:: yaml

   pre_script: |
     sudo systemctl stop apt-daily.timer apt-daily-upgrade.timer
     sudo systemctl mask apt-daily.service apt-daily-upgrade.service

Removing the preinstalled packages with :command:`apt-get purge` makes the
install path of a role fully clean, at the cost of additional job time; use
it only when the difference between installing and reconfiguring the service
matters for the test.

Fixtures for client roles
'''''''''''''''''''''''''

The hosted runners provide a single host with no network peers, so roles
that talk to a service elsewhere need the other half of the setup created
locally. Two patterns cover this without applying both halves of a
DebOps service through the roles under test:

Configure a minimal service manually in the ``pre_script``, so that the
client role under test has something to work with. The ``debops.nfs`` job
installs the NFS kernel server package, writes an :file:`/etc/exports`
file and starts the service by hand, and the ``debops.nfs_server`` role is
never applied; the post_script mounts the export to verify the client:

.. code-block:: yaml

   - name: 'nfs'
     playbook: 'service/nfs'
     groups: [ 'debops_service_nfs' ]
     pre_script: |
       sudo apt-get install -y nfs-kernel-server
       sudo mkdir -p /srv/nfs4/ci
       printf '%s\n' \
         '/srv/nfs4 127.0.0.1(rw,fsid=0,sync,no_subtree_check)' \
         '/srv/nfs4/ci 127.0.0.1(rw,sync,no_subtree_check)' \
         | sudo tee /etc/exports
       sudo exportfs -ra
       sudo systemctl start nfs-server

Conversely, a server role under test can verify its functionality with a
manual client: the ``debops.nfs_server`` job mounts the server's own
export through :command:`mount` in the post_script, without applying the
client role.

When the server requires TLS, add a name covered by the server's
certificate to :file:`/etc/hosts` in the ``pre_script``, and probe the
service through that name. The LDAP jobs resolve ``ldap.example.org`` to
the loopback interface this way, because the PKI realm's certificate
covers the reserved documentation domain but not the runner's hostname.

Watch out for packages that arrive through the ``Recommends``
relationships of packages the role installs. Hosts managed through the
``common`` playbook install packages without Recommends, but the test
jobs run without it, and an unmanaged cache daemon installed as a
Recommendation kept stale negative lookups from the package installation
window. The ``debops.nslcd`` job manages the :command:`nscd` cache daemon
through the :ref:`debops.nscd` role to avoid this.

Excluded roles
--------------

Roles that cannot be meaningfully tested on the GitHub-hosted runners
(hardware management like ``debops.hwraid``, bootloader and network
interface reconfiguration, roles that require a LAN segment or more
resources than a hosted runner provides) are kept in the manifest with
the ``excluded`` field set and a ``reason`` describing why they are
skipped, so that the state of the pipeline is visible in one place.
