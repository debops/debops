.. Copyright (C) 2026 Maciej Delmanowski <drybjed@gmail.com>
.. Copyright (C) 2026 DebOps <https://debops.org/>
.. SPDX-License-Identifier: GPL-3.0-only

Description
===========

TLS policy in the roles tree is scattered: nginx and apache carry
verbatim duplicates of the Mozilla intermediate cipher string,
postgresql ships a legacy expression, and postfix relies on its
built-in defaults. The ``debops.tls`` role centralizes this by
publishing TLS policy as local facts under ``ansible_local.tls``,
taken verbatim from the `TLSRef`__ guideline data, the successor of
the Mozilla SSL Configuration Generator.

.. __: https://tlsref.org/

The guideline values publish unchanged; DebOps does not define policy
levels of its own. The published lists stay structured: cipher suites
in IANA, OpenSSL and GnuTLS naming, key exchange groups, and
certificate requirements, so that consumer roles can render their own
service syntax from them. A per-host capability layer adapts the
authority data to what the TLS libraries of each host can negotiate,
and the ``scope/tls/verify`` playbook checks the published lists
against the host's TLS libraries.
