.. Copyright (C) 2026 Maciej Delmanowski <drybjed@gmail.com>
.. Copyright (C) 2026 DebOps <https://debops.org/>
.. SPDX-License-Identifier: GPL-3.0-or-later

.. _os_release_transitions:

OS release transitions
======================

The DebOps project is developed primarily against Debian Stable and Ubuntu LTS
releases. New versions of these operating systems are released infrequently -
roughly every two years - but each release requires coordinated changes in
several Ansible roles. This document describes where those changes live, so
that a transition to a new OS release doesn't start with a hunt through the
codebase.

.. contents::
   :local:
   :depth: 2


Release map
-----------

The most important concept to understand when looking for release-related code
is the "release map". Several roles and playbooks hardcode a chain of Debian
codename transitions that mirrors the "stable ladder" used by Debian itself:

.. code-block:: text

   testing -> stable -> oldstable -> oldoldstable

In DebOps the live copy of this chain lives in two places:

- :ref:`debops.apt_preferences` role - the
  ``apt_preferences__next_release`` variable, which maps each Debian (and, in
  principle, Ubuntu) codename to the next one. The role uses it to generate
  APT preferences entries for backported packages on release upgrades.
- The :file:`ansible/playbooks/tools/dist-upgrade.yml` playbook - the
  ``dist_upgrade_version_map`` variable, used to rewrite the APT sources
  during a release upgrade.

These two copies must always be kept in sync. See the
:ref:`update_the_release_map` section below for how to modify them.

New Debian Stable
-----------------

A new Debian Stable release triggers a rotation of the release ladder across
the roles: the current Stable becomes Oldstable, the current Testing becomes
Stable, and so on. The roles below each encode this ladder in their own way.

.. _update_the_release_map:

Update the release map
~~~~~~~~~~~~~~~~~~~~~~

Extend both copies of the release map with the transition that just
happened, and add the mapping from the new Stable to the new Testing release
that a future transition would need. The ``apt_preferences__next_release``
map in the role defaults keeps all its entries active. In the dist-upgrade
playbook, the mappings are currently active as well, including the mapping
into Testing. Check the state of the existing entries and match it when you
add new ones.

For example, when ``trixie`` became Stable, the dist-upgrade playbook and the
role map gained a ``'bookworm': 'trixie'`` entry, followed by a
``'trixie': 'forky'`` entry for the transition that is yet to come.

Update the suite ladder
~~~~~~~~~~~~~~~~~~~~~~~

The :ref:`debops.reprepro` role manages Debian repositories whose
distributions follow the Debian suite name conventions (``stable``,
``oldstable``, ``oldoldstable``). On each new Stable release:

- The :envvar:`reprepro__default_instances` variable has a list of
  distributions with their ``Suite`` values. Rotate those values so that the
  distribution of the previous Stable gets the ``oldstable`` suite, the
  previous Oldstable gets ``oldoldstable``, and the new Stable gets the
  ``stable`` suite.
- The distribution that provides the ``testing`` suite switches to the
  codename of the next Debian Testing release. At the Trixie transition, the
  ``trixie`` testing instance became the ``forky`` instance.
- Add a new distribution instance for the new Stable codename. Its
  ``Architectures`` and ``Components`` list will need to be checked against
  the list of architectures and components actually supported by the new
  release - for example, ``non-free-firmware`` component was added in Debian
  Bookworm, and ``i386`` support was discontinued in Debian Trixie.
- The ``incoming`` section has an ``Allow:`` list with aliases that map
  codenames to suite names (for example ``stable>codename``). These aliases
  need to be updated to reflect the new suite assignments.
- Remove the distribution that is no longer maintained (the one that fell off
  the end of the ladder).

Update the Preseed profiles
~~~~~~~~~~~~~~~~~~~~~~~~~~~

The :ref:`debops.preseed` role defines preseed configurations for installing
Debian from scratch. The :envvar:`preseed__default_definitions` variable
contains a list of profiles, each tied to a specific Debian release via the
``release`` attribute. For a new Stable release:

- Add several new entries to the profile list - typically one for each
  "flavor" that the role defines (plain, user, VM and VM-user variants). Look
  at how the profiles for the current Stables are structured and duplicate
  that structure for the new codename.
- Verify that the preseed options referenced by the new profiles still make
  sense for the installer version shipped with the new release.

Update the install media
~~~~~~~~~~~~~~~~~~~~~~~~

If the Debian netboot installs are in use, the
:ref:`debops.netboot_assistant` role maintains the list of available Debian
netboot images, separately from the release maps. Each tracked Debian
release has install entries in the
:envvar:`netboot_assistant__default_installs` list, so a new Stable release
needs new entries for its codename. By default, a :command:`systemd` timer
runs a refresh script that compares the downloaded netboot tarballs against
the SHA256SUMS published on the Debian mirrors and re-downloads them when
Debian publishes updated installer images, so the existing entries need no
manual checksum updates.

Update APT sources handling
~~~~~~~~~~~~~~~~~~~~~~~~~~~

The :ref:`debops.apt` role constructs the standard Debian and Ubuntu APT
repositories from the detected codename, so most of it needs no changes for a
new Stable release. There are, however, a few release-dependent details kept
in the role's defaults:

- A list of archived releases whose repositories have moved to
  :file:`archive.debian.org`. When a release is no longer hosted on the main
  Debian mirrors, it needs to be added to this list so that the role selects
  the archived mirror instead of the live one.
- The handling of the legacy ``security.debian.org`` mirror and the
  ``<release>/updates`` suite naming, which are only used for older
  releases. If Debian changes how security updates are provided for the
  current release, this part of the role needs to match.

Update the distribution upgrade playbook
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Besides the release map, the :file:`ansible/playbooks/tools/dist-upgrade.yml`
playbook contains a task that fixes the APT sources after an upgrade which
changed the security suite naming. The ``when`` condition of this task is
bound to a specific release transition. When the upgrade path for the new
Stable release involves a similar suite renaming, an analogous task needs to
be added.

Update the container image base
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The :file:`Dockerfile` at the root of the repository builds the Ansible
Controller image on top of the current Debian Stable release. When a new
Stable release is published, move the ``FROM`` instruction to the new
release codename and check that the packages the image installs are still
available there. The change propagates to the stable branch images through
the normal backport flow; the publish workflow rebuilds the affected
branches automatically.

New Ubuntu LTS
--------------

Ubuntu LTS releases require far fewer changes than Debian Stable releases.
Most APT handling in the :ref:`debops.apt` role is generic and derives the
suites from the detected codename, so a new LTS release works out of the box.

The release-dependent code that mentions Ubuntu codenames can be found in
individual role defaults, where specific configurations are applied to a
hardcoded list of Ubuntu releases - for example, in the ``nginx`` and
``resolved`` roles. These lists need the new LTS codename added if the
configuration they select applies to the new release as well.

Note that the Ubuntu part of the release map described above ends at
``yakkety`` (16.10) and has not been extended since. Do not assume that it
matches the current Ubuntu cadence.

Long tail: hardcoded codename lists
-----------------------------------

Searching the codebase for Debian codenames (``stretch``, ``buster``,
``bullseye``, ``bookworm``, ``trixie``) will find a long list of roles with
hardcoded release-dependent conditionals. These are mostly of a different
kind than the ones described above - they typically select a specific default
configuration for *older* releases (for example, "use the backports
repository on this old suite", or "skip this configuration on releases
released before this one").

These lists do not prevent the roles from working on a new Stable release, as
the conditionals fall through to a default for an unknown codename. However,
they drift stale over time, and a new release transition is a good opportunity
to clean them up. Errors in the codename lists are usually subtle - for
example, a configuration applied to a set of releases "up to X" that silently
miscalculates which releases are covered. See for example the
``ansible_distribution_release in [...]`` checks in role defaults.

The role :file:`meta/main.yml` files also declare the OS release versions for
which each role is considered supported. These lists are often not kept
up-to-date either.

Build and CI infrastructure
---------------------------

A few files outside the Ansible roles reference OS releases:

- The :file:`Dockerfile` uses a specific Debian release as the base image of
  the published Ansible Controller image; see
  :ref:`published_container_images` below.
- The :file:`Vagrantfile` defines the default Vagrant box used for
  development, and a handful of compatibility checks reference specific
  releases.
- The GitLab CI configuration (:file:`.gitlab-ci.yml`) pins the Vagrant base
  image used for testing individual roles.

The :file:`Vagrantfile` and the GitLab CI configuration are updated
opportunistically rather than as part of a release transition, but they are
worth checking when the old release they reference becomes unavailable.

.. _published_container_images:

Published container images
--------------------------

The Ansible Controller image built from the :file:`Dockerfile` is published
to the GitHub Container Registry, with a Docker Hub mirror in the upstream
repository, by the :file:`.github/workflows/publish-docker.yml` workflow.
The image is built from the tree of the ref that triggered the workflow:
pushes to the ``master`` branch publish the ``master`` tag, pushes to the
``stable-X.Y`` branches publish the matching branch tags, and version tags
publish the plain version number with the ``latest`` tag. The DebOps
Collection and the Python package inside the image are the ones of that
ref, so the stable branch images track the stable releases of the tooling.

The workflow also rebuilds the ``master`` image on a weekly schedule, so
the Debian security updates released between the code changes land in it
without waiting for a push. The stable branch images are rebuilt when
their branches change, or on demand through the ``workflow_dispatch``
event. Most vulnerability scanner findings on the published images come
from the Debian base image packages: Debian marks a package version as
affected until a fixed revision is published, so the scanners report
findings that have no fix available yet. These clear when Debian ships
the fix and the next rebuild of the image picks it up. There is nothing
to change in the repository for them. The packages installed from PyPI
inside the image are tracked by the scanners as well and are kept current
by the rebuilds.

Verification
------------

After making the changes described above, run the project test suite to
verify that the affected roles still work, and check that the documentation
builds without errors. Refer to the :ref:`testing` page and the
:ref:`contributing_docs` page for the relevant commands.
