.. Copyright (C) 2018 Maciej Delmanowski <drybjed@gmail.com>
.. Copyright (C) 2018 DebOps <https://debops.org/>
.. SPDX-License-Identifier: GPL-3.0-only

Getting started
===============

.. only:: html

   .. contents::
      :local:


Example inventory
-----------------

The ``sys`` layer playbook applies the ``debops.apt_mark`` role to hosts in
the ``[debops_service_apt_mark]`` inventory group. The role is an opt-in
wrapper around the :command:`apt-mark` command. Add the hosts which need
APT package state management to the group, for example in the
:file:`ansible/inventory/groups` file:

.. code-block:: ini

   [debops_service_apt_mark]
   hostname

The role does not touch hosts outside of the group.


Example playbook
----------------

If you are using this role without DebOps, here's an example Ansible playbook
that uses the ``debops.apt_mark`` role:

.. literalinclude:: ../../../../ansible/playbooks/service/apt_mark.yml
   :language: yaml
   :lines: 1,5-


Ansible tags
------------

You can use Ansible ``--tags`` or ``--skip-tags`` parameters to limit what
tasks are performed during Ansible run. This can be used after a host was first
configured to speed up playbook execution, when you are sure that most of the
configuration is already in the desired state.

Available role tags:

``role::apt_mark``
  Main role tag, should be used in the playbook to execute all of the role
  tasks as well as role dependencies.


Other resources
---------------

List of other useful resources related to the ``debops.apt_mark`` Ansible role:

- Manual pages: :man:`apt-mark(8)`
