.. Copyright (C) 2026 Thomas Blein <tblein-github@tblein.eu>
.. Copyright (C) 2026 DebOps <https://debops.org/>
.. SPDX-License-Identifier: GPL-3.0-only

Getting started
===============

.. only:: html

   .. contents::
      :local:


Server and client roles
-----------------------

The ``debops.garage`` role is only the "client" part. A Garage cluster
managed by the :ref:`debops.garage_server` role must exist first. The client
role can run on any host: usually the host of the application which uses
the S3 storage, or a Garage node itself.

The role manages:

- access keys, see :ref:`garage__ref_keys`;
- buckets, their quotas and their website mode, and the permissions of
  the access keys on them, see :ref:`garage__ref_buckets`.

The role does not connect the Garage nodes and does not manage the cluster
layout. These are properties of the nodes, managed on the server side.


Garage server
-------------

The role uses the Garage admin API (version 2). The admin API listens only
on the loopback address of a Garage node, so the role runs the API requests
on that node with Ansible task delegation. The node must be in the Ansible
inventory and managed by Ansible.

Local Garage server
~~~~~~~~~~~~~~~~~~~

When the :ref:`debops.garage_server` role is applied on the current host,
the role detects it and uses the current host without more configuration.

Remote Garage server
~~~~~~~~~~~~~~~~~~~~

On other hosts, set the inventory name of a Garage node in the inventory:

.. code-block:: yaml

   garage__server: 's3-node1'

The role saves the value in its local facts, so the variable is needed only
on the first run. Without a server, the role saves its local facts and does
not manage keys or buckets.

The role reads the cluster name, the S3 endpoint and the S3 region from the
``ansible_local.garage_server`` local facts of the Garage node, and the admin
API token from :envvar:`garage__admin_token_file` on that node. Apply the
:ref:`debops.garage_server` role on the node first.


Access key secrets
------------------

Garage generates the secret of a key that it creates, and cannot change the
secret of a key later. The role therefore generates the key pair on the
Ansible Controller and imports it into Garage. The key pair is then known
before the key exists, and stays the same over the runs. The files are
stored in the :file:`secret/` directory, see :ref:`debops.secret`:

.. code-block:: none

   secret/garage/clusters/<cluster>/keys/<name>/access_key_id
   secret/garage/clusters/<cluster>/keys/<name>/secret_key

The :file:`access_key_id` file contains 24 hexadecimal characters. The
access key ID is this value with the ``GK`` prefix, the format of Garage.
The :file:`secret_key` file contains 64 hexadecimal characters.

When an access key exists in Garage with another secret, the role stops
and changes nothing. To change the secret of a key, create a key with a new
name, configure the application with it, and then remove the old key.

An application role reads the same files with the ``password`` lookup and
the same parameters, so the lookup gives the same values before and after
the ``debops.garage`` role runs:

.. code-block:: yaml

   application__s3_access_key_id: '{{ "GK" + lookup("password",
                                      secret + "/garage/clusters/"
                                      + ansible_local.garage.cluster_name
                                      + "/keys/application/access_key_id"
                                      + " chars=digits,abcdef length=24") | lower }}'

   application__s3_secret_key: '{{ lookup("password",
                                   secret + "/garage/clusters/"
                                   + ansible_local.garage.cluster_name
                                   + "/keys/application/secret_key"
                                   + " chars=digits,abcdef length=64") | lower }}'


Example inventory
-----------------

To manage keys and buckets from a host, add the host to the
``[debops_service_garage]`` Ansible inventory group:

.. code-block:: none

   [debops_service_garage_server]
   s3-node1

   [debops_service_garage]
   app1

Then define the keys and the buckets of the host, for example in
:file:`ansible/inventory/host_vars/app1/garage.yml`:

.. code-block:: yaml

   garage__server: 's3-node1'

   garage__host_keys:
     - name: 'application'

   garage__host_buckets:
     - name: 'application-data'
       keys: [ 'application' ]

These variables create the ``application`` access key, create the
``application-data`` bucket, and give the key read and write access to
the bucket.


Example playbook
----------------

Here's an example Ansible playbook that uses the ``debops.garage`` role:

.. literalinclude:: ../../../../ansible/playbooks/service/garage.yml
   :language: yaml
   :lines: 1,5-


Usage as a role dependency
--------------------------

An application role can define its keys and buckets in its own default
variables, and an application playbook passes them to the ``debops.garage``
role:

.. code-block:: yaml

   application__garage__dependent_keys:

     - name: '{{ application__s3_key }}'

   application__garage__dependent_buckets:

     - name: '{{ application__s3_bucket }}'
       keys: [ '{{ application__s3_key }}' ]

.. code-block:: yaml

   - role: garage
     tags: [ 'role::garage', 'skip::garage' ]
     garage__dependent_keys:
       - '{{ application__garage__dependent_keys }}'
     garage__dependent_buckets:
       - '{{ application__garage__dependent_buckets }}'

The lists are merged by name with the inventory lists, see
:ref:`universal_configuration`. The inventory can then change a bucket
defined by an application role, for example add a quota or give a backup
key read access to it.


Local Ansible facts
-------------------

The role saves these local facts, which other roles use to configure their
S3 clients:

``ansible_local.garage.server``
  The inventory name of the Garage node, see :envvar:`garage__server`.

``ansible_local.garage.delegate_to``
  The inventory name of the host which runs the admin API requests.

``ansible_local.garage.cluster_name``
  The name of the Garage cluster. It selects the directory of the key
  pairs in :file:`secret/`.

``ansible_local.garage.s3_endpoint``
  The URL of the S3 API.

``ansible_local.garage.s3_region``
  The S3 region name.


Check mode
----------

In check mode, the role reads the keys and the buckets from Garage, and
stops when a secret differs. The changes are skipped and not shown as
changed, because the Ansible ``uri`` module does not support the check
mode.


Removal of keys and buckets
---------------------------

An access key with the ``absent`` state is deleted from Garage. The key
pair files on the Ansible Controller are kept. Before you remove a key,
remove it from the ``keys`` lists of the buckets, or set its state to
``absent`` there.

A bucket with the ``absent`` state is deleted only when it contains no
objects. When the bucket is not empty, the role stops. The role never
deletes objects.
