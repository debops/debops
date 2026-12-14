.. Copyright (C) 2026 Thomas Blein <tblein-github@tblein.eu>
.. Copyright (C) 2026 DebOps <https://debops.org/>
.. SPDX-License-Identifier: GPL-3.0-only

Default variable details
========================

Some of ``debops.garage`` default variables have more extensive
configuration than simple strings or lists, here you can find documentation
and examples for them.

.. only:: html

   .. contents::
      :local:
      :depth: 1


.. _garage__ref_keys:

garage__keys
------------

The ``garage__*_keys`` variables define the Garage access keys. The role
combines :envvar:`garage__default_keys`, :envvar:`garage__dependent_keys`,
:envvar:`garage__keys`, :envvar:`garage__group_keys` and
:envvar:`garage__host_keys`, and merges the entries with the same ``name``,
see :ref:`universal_configuration`. Each entry is a YAML dictionary with
these parameters:

``name``
  Required. Name of the access key in Garage. The role also uses it as the
  name of the directory of the key pair in
  :file:`secret/garage/clusters/<cluster>/keys/`. Entries with the same
  name are merged.

``state``
  Optional. If not specified or ``present``, the access key is imported in
  Garage when it does not exist, and renamed when its name differs. If
  ``absent``, the access key is deleted from Garage; the key pair files on
  the Ansible Controller are kept. If ``init``, the entry is prepared but
  not used until a later entry changes its state. If ``ignore``, the entry
  is not used.

``access_key_id``
  Optional. Access key ID in the Garage format: ``GK`` and 24 lowercase
  hexadecimal characters. If not specified, the role generates it and
  stores it on the Ansible Controller, see :ref:`debops.secret`.

``secret_key``
  Optional. Secret key, 64 lowercase hexadecimal characters. If not
  specified, the role generates it and stores it on the Ansible
  Controller. Do not write a secret in the inventory in clear text: use
  a lookup instead.

The role does not change the secret of an existing access key. When the
secret in Garage differs from the one defined for the role, the role stops
and changes nothing.

Examples
~~~~~~~~

Create two access keys, with generated key pairs:

.. code-block:: yaml

   garage__keys:

     - name: 'nextcloud'

     - name: 'backup'

Import an access key with a key pair that exists already, for example
a key of another Garage cluster whose applications move to this one. The
key pair is stored in the :file:`secret/` directory:

.. code-block:: yaml

   garage__keys:

     - name: 'legacy-app'
       access_key_id: '{{ lookup("file", secret + "/legacy-app/s3_access_key_id") }}'
       secret_key: '{{ lookup("file", secret + "/legacy-app/s3_secret_key") }}'

Delete an access key which is not used anymore:

.. code-block:: yaml

   garage__keys:

     - name: 'old-app'
       state: 'absent'

Replace the key of an application, for example after a leak of its secret:
create a key with a new name, configure the application with it, and then
delete the old key with a second change of the inventory:

.. code-block:: yaml

   garage__keys:

     - name: 'nextcloud'
       state: 'absent'

     - name: 'nextcloud-2'


.. _garage__ref_buckets:

garage__buckets
---------------

The ``garage__*_buckets`` variables define the Garage buckets and the
permissions of the access keys on them. The role combines
:envvar:`garage__default_buckets`, :envvar:`garage__dependent_buckets`,
:envvar:`garage__buckets`, :envvar:`garage__group_buckets` and
:envvar:`garage__host_buckets`, and merges the entries with the same
``name``. The ``keys`` lists of the merged entries are merged as well, by
key name. Each entry is a YAML dictionary with these parameters:

``name``
  Required. Global alias of the bucket in Garage, used in the S3 requests.
  Entries with the same name are merged.

``state``
  Optional. If not specified or ``present``, the bucket is created when it
  does not exist. If ``absent``, the bucket is deleted when it contains no
  objects; when it is not empty, the role stops and changes nothing. If
  ``init`` or ``ignore``, the entry is not used.

``keys``
  Optional. List of the access keys which use the bucket. Each element is
  the name of an access key, or a YAML dictionary with these parameters:

  ``name``
    Required. Name of the access key. The role finds its access key ID in
    the ``garage__*_keys`` variables, or in the key pair files on the Ansible
    Controller.

  ``state``
    Optional. If not specified or ``present``, the key gets the permissions
    defined below. If ``absent``, the key loses all its permissions on the
    bucket.

  ``read``
    Optional, boolean. Read access to the objects. Default: ``True``.

  ``write``
    Optional, boolean. Write access to the objects. Default: ``True``.

  ``owner``
    Optional, boolean. Owner access: the key can change the bucket
    settings with the S3 API, for example the website or CORS
    configuration, and delete the bucket. Default: ``False``.

  ``access_key_id``
    Optional. Access key ID of the key, when the key is not defined in the
    ``garage__*_keys`` variables.

  Access keys which are not in the list keep their permissions. The role
  does not remove them.

``quota``
  Optional. YAML dictionary with the quotas of the bucket. If not
  specified, the role does not change the quotas. The parameters are:

  ``max_size``
    Maximum size of the bucket, as a number of bytes or as a string with
    a unit converted by the Ansible ``human_to_bytes`` filter, which uses
    binary units: ``10G`` is 10 GiB. Empty: no size limit.

  ``max_objects``
    Maximum number of objects in the bucket. Empty: no limit.

  Garage sets both quotas together: the role always sends both values.
  Set both parameters empty to remove the quotas.

``website``
  Optional. Website mode of the bucket. If not specified, the role does not
  change it. If ``False``, the website mode is disabled. If ``True``, it is
  enabled with the :file:`index.html` index document. If it is a YAML
  dictionary, the website mode is enabled with these parameters:

  ``index_document``
    Optional. Name of the index document. Default: :file:`index.html`.

  ``error_document``
    Optional. Name of the document returned on errors.

  The website endpoint of Garage is reachable only when it is published,
  see :envvar:`garage_server__nginx_web_enabled` and
  :envvar:`garage_server__web_allow`.

Examples
~~~~~~~~

Create a bucket used by one application, with read and write access:

.. code-block:: yaml

   garage__buckets:

     - name: 'nextcloud-data'
       keys: [ 'nextcloud' ]

Give a backup key read access to the bucket of an application, without
write access:

.. code-block:: yaml

   garage__buckets:

     - name: 'nextcloud-data'
       keys:

         - name: 'nextcloud'

         - name: 'backup'
           write: False

Add the backup key to a bucket defined by an application role through
:envvar:`garage__dependent_buckets`. The ``keys`` lists are merged, so the
inventory entry adds the key and keeps the key of the application:

.. code-block:: yaml

   garage__group_buckets:

     - name: 'nextcloud-data'
       keys:

         - name: 'backup'
           write: False

Limit the size of a bucket to 100 GiB and to one million objects:

.. code-block:: yaml

   garage__buckets:

     - name: 'nextcloud-data'
       quota:
         max_size: '100G'
         max_objects: 1000000

Remove the quotas of a bucket:

.. code-block:: yaml

   garage__buckets:

     - name: 'nextcloud-data'
       quota:
         max_size: ''
         max_objects: ''

Publish a static website from a bucket, with a custom error page. The
``deploy`` key uploads the files and can change the bucket settings:

.. code-block:: yaml

   garage__buckets:

     - name: 'www.example.org'
       keys:

         - name: 'deploy'
           owner: True

       website:
         index_document: 'index.html'
         error_document: '404.html'

Take away the access of a key to a bucket, and keep the bucket:

.. code-block:: yaml

   garage__buckets:

     - name: 'nextcloud-data'
       keys:

         - name: 'backup'
           state: 'absent'

Delete an empty bucket:

.. code-block:: yaml

   garage__buckets:

     - name: 'old-app-data'
       state: 'absent'
