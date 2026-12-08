.. Copyright (C) 2014-2017 Maciej Delmanowski <drybjed@drybjed.net>
.. Copyright (C) 2015-2017 Robin Schneider <ypid@riseup.net>
.. Copyright (C) 2014-2017 DebOps <https://debops.org/>
.. SPDX-License-Identifier: GPL-3.0-only

Getting started
===============

.. only:: html

   .. contents::
      :local:

.. include:: ../../../includes/global.rst


Security defaults
-----------------

The role configures nginx with the TLS policy published by the
:ref:`debops.tls` role: the protocol list, the OpenSSL cipher list and
the server cipher preference order come from the ``ansible_local.tls``
facts. Without the policy facts the role falls back to the ``modern``
profile values of the TLS guideline: TLSv1.3 only, with the
``ssl_ciphers`` directive omitted so that the TLS 1.3 cipher suites
stay the library default of nginx.

The role does not pin the ECDH curve: the TLS library of the host
negotiates its own group list, which keeps the post-quantum hybrid key
exchange groups negotiable on hosts with OpenSSL 3.5 and newer.

Clients are allowed to choose ciphers, because they know best if they
have support for hardware-accelerated AES.

No dhparam is set if the only protocol is TLSv1.3, because that
protocol uses `Ephemeral Diffie-Hellman key exchange`_, which employs
one-time keys for the current network session. Omitting the option is
purely cosmetic, resulting in a cleaner configuration file.

If `HTTP Strict Transport Security`_ (see also: `HSTS Cheat Sheet`_) is enabled,
the default age is 2 years.

.. _Ephemeral Diffie-Hellman key exchange: https://en.wikipedia.org/wiki/Diffie%E2%80%93Hellman_key_exchange
.. _HSTS Cheat Sheet: https://cheatsheetseries.owasp.org/cheatsheets/HTTP_Strict_Transport_Security_Cheat_Sheet.html

Example inventory
-----------------

To manage Nginx on a given host or set of hosts, they need to be added
to the ``[debops_service_nginx]`` Ansible group in the inventory:

.. code:: ini

   [debops_service_nginx]
   hostname

Example playbook
----------------

If you are using this role without DebOps, here's an example Ansible playbook
that uses the ``debops.nginx`` role:

.. literalinclude:: ../../../../ansible/playbooks/service/nginx.yml
   :language: yaml
   :lines: 1,6-

Ansible tags
------------

You can use Ansible ``--tags`` or ``--skip-tags`` parameters to limit what
tasks are performed during Ansible run. This can be used after a host was first
configured to speed up playbook execution, when you are sure that most of the
configuration is already in the desired state.

Available role tags:

``role::nginx``
  Main role tag, should be used in the playbook to execute all of the role
  tasks as well as role dependencies.

``type::dependency``
  This tag specifies which tasks are defined in role dependencies. You can use
  this to omit them using ``--skip-tags`` parameter.

``depend-of::nginx``
  Execute all ``debops.nginx`` role dependencies in its context.

``depend::secret:nginx``
  Run :ref:`debops.secret` dependent role in ``debops.nginx`` context.

``depend::apt_preferences:nginx``
  Run :ref:`debops.apt_preferences` dependent role in ``debops.nginx`` context.

``depend::ferm:nginx``
  Run :ref:`debops.ferm` dependent role in ``debops.nginx`` context.

``role::nginx:servers``
  Configure nginx servers configuration as configured by the ``nginx_servers``
  variable.
