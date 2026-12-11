.. Copyright (C) 2015-2017 Maciej Delmanowski <drybjed@gmail.com>
.. Copyright (C) 2015-2017 DebOps <https://debops.org/>
.. SPDX-License-Identifier: GPL-3.0-only

Getting started
===============

.. only:: html

   .. contents::
      :local:

General configuration
---------------------

On a new host, PostgreSQL server will be configured with a default cluster
``main`` running on port ``5432``.
The cluster will only listen to connections from ``localhost``.
The ansible management account and the ``root`` account will be able to login
to the PostgreSQL server using the ``postgres`` role. For example:

.. code-block:: console

   user@host:~$ psql -U postgres

The PostgreSQL version installed by the role will be a default version offered
by the distribution. If you want PostgreSQL 9.4 on Debian Wheezy, or an
upstream version of the server, you can enable the upstream APT repository from
inventory, by adding:

.. code-block:: yaml

   postgresql_server__upstream: True

Check :ref:`postgresql_server__ref_preferred_version` to learn more about
selecting custom PostgreSQL versions.

After installation you can use :ref:`debops.postgresql` role to configure
PostgreSQL roles and databases.

Remote access to the database
-----------------------------

By default, PostgreSQL listens only for connections on ``localhost``.

To enable remote access, you need to change the
:envvar:`postgresql_server__listen_addresses` list to specify either IP
addresses of the interfaces you want your host to listen on,
or ``*`` for all interfaces.

As the firewall blocks all connections to the PostgreSQL server by default, you
will also need to specify IP addresses or CIDR subnets which should be able to
connect to the clusters. Example configuration of variables in inventory:

.. code-block:: yaml

   postgresql_server__listen_addresses: [ '*' ]
   postgresql_server__allow: [ '192.0.2.0/24', '2001:db8::/32' ]

The default set of Host-Based Authentication rules permit connections from
remote hosts that are in the same subnet as the server, only over SSL, and
require the correct password to be provided to accept connections.

If you want to allow connections from other subnets than the server, you will
need to add your own HBA entries to the PostgreSQL cluster configuration.
Example for the default cluster:

.. code-block:: yaml

   postgresql_server__cluster_main:
     name: 'main'
     port: '5432'

     hba:
       - type: 'hostssl'
         database: 'samerole'
         user: 'all'
         address: [ '192.0.2.0/24', '2001:db8::/32' ]
         method: 'md5'

The ``debops.postgresql_server`` role is designed to use the PKI infrastructure
managed by the :ref:`debops.pki` role.

A **pki realm** can be picked with the :envvar:`postgresql_server__pki_realm`
variable, then remote connections to the server will be automatically
encrypted over SSL, otherwise dropped by default.

The TLS configuration of the server follows the TLS policy published by
the :ref:`debops.tls` role. The ``ssl_ecdh_curve`` option keeps a single
classical curve (the PostgreSQL default, ``prime256v1``): PostgreSQL up to
version 17 accepts a single curve name there; a colon-separated curve list
prevents the server from starting, and X25519 is rejected at startup
(verified on PostgreSQL 15). The policy-relevant key exchange groups arrive
with the ``ssl_groups`` option of PostgreSQL 18.

Support for pgBadger log analyzer
---------------------------------

The role includes support for `pgBadger`__, PostgreSQL log analyzer. The
support is disabled by default, but can be enabled using the
:envvar:`postgresql_server__pgbadger_logs` variable.

.. __: https://pgbadger.darold.net/

When enabled, the role will change the attributes of the
:file:`/var/log/postgresql/` directory - the owner will be set to the
``postgres`` UNIX account and group will be set to ``adm``; the SGID bit will
be set as well, which will make any new files to be owned by the ``adm`` group.
With this configuration, log rotation and any new PostgreSQL logs will have
correct permissions to be readable by the members of the ``adm`` system group.

The default log output will be set to ``stderr`` which will redirect PostgreSQL
logs to separate log files instead of syslog / journald service. This can be
controlled using the :envvar:`postgresql_server__log_destination` variable.

With this setup, users can create a separate, unprivileged UNIX account which
can have read-only access to PostgreSQL logs (or any other logs that belong to
the ``adm`` group.

Enabling pgBadger support can cause rapid log file size increase, depending on
the amount of traffic in the database. Ensure that a sufficient amount of disk
space is available for log files and check the configuration of log rotation.


Automatic daily backups
-----------------------

The role can configure the ``autopostgresqlbackup`` script to make daily
snapshots of the clusters. The :envvar:`postgresql_server__autopostgresqlbackup`
variable enables the feature, and the :envvar:`postgresql_server__auto_backup`
variable controls which clusters make the snapshots. Set the ``auto_backup``
parameter of a cluster entry to ``False`` to stop the snapshots of that cluster.
The snapshots are stored in the
:envvar:`postgresql_server__auto_backup_dir` directory.

When the installed ``autopostgresqlbackup`` package ships its own systemd
timer (Debian 13 and newer), the role disables that global timer and schedules
each cluster through an instanced :file:`autopostgresqlbackup@.timer` unit
instead. The timer instances are named after the per-cluster backup scripts,
for example ``autopostgresqlbackup@17-main.timer``. In this mode the role does
not install the per-cluster cron scripts.

On Debian releases where the package does not ship the timer, the snapshots
run from the per-cluster cron scripts in :file:`/etc/cron.daily/`. The role
removes the cron scripts again when the installed package starts to ship the
timer.


Example inventory
-----------------

To install and configure PostgreSQL server on a host, you need to add the host
to the ``[debops_service_postgresql_server]`` Ansible host group::

    [debops_service_postgresql_server]
    hostname

Example playbook
----------------

Here's an example playbook which uses the ``debops.postgresql_server`` role:

.. literalinclude:: ../../../../ansible/playbooks/service/postgresql_server.yml
   :language: yaml
   :lines: 1,5-

Ansible tags
------------

You can use Ansible ``--tags`` or ``--skip-tags`` parameters to limit what
tasks are performed during Ansible run. This can be used after the host is first
configured to speed up playbook execution, when you are sure that most of the
configuration is already in the desired state.

Available role tags:

``role::postgresql_server``
  Main role tag, should be used in the playbook to execute all of the role
  tasks as well as role dependencies.

``role::postgresql_server:packages``
  Run tasks related to package installation

``role::postgresql_server:config``
  Run tasks related to PostgreSQL Server configuration.

``role::postgresql_server:auto_backup``
  Run tasks that configure AutoPostgreSQLBackup scripts.
