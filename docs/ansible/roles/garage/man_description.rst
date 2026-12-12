.. Copyright (C) 2026 Thomas Blein <tblein-github@tblein.eu>
.. Copyright (C) 2026 DebOps <https://debops.org/>
.. SPDX-License-Identifier: GPL-3.0-only

Description
===========

`Garage`__ is an S3-compatible object store. The Ansible roles
``debops.garage`` and :ref:`debops.garage_server` manage a Garage
cluster and its use by applications on other hosts.

The ``debops.garage`` role is the "client" part. It manages access keys,
buckets and the permissions of the keys on the buckets, through the Garage
admin API. The admin API listens only on the loopback address of a Garage
node, so the role uses Ansible task delegation to that node. Use the
:ref:`debops.garage_server` role to manage the Garage nodes themselves.

.. __: https://garagehq.deuxfleurs.fr/
