# AGENTS.md

Instructions for AI coding agents that work on the DebOps repository.

Human contributors should read `CONTRIBUTING.rst` and `DEVELOPMENT.rst` instead.
Those files cover the same topics in more detail.

More instructions live in `ansible/AGENTS.md`, `docs/AGENTS.md` and
`src/AGENTS.md`. Read the file closest to the code you edit, plus this one.
Both apply.

## What this repository is

DebOps manages Debian and Debian-based infrastructure with Ansible. The
repository contains three codebases:

- `ansible/`: about 200 Ansible roles, site playbooks and the `debops.debops`
  Ansible Collection.
- `src/`: the `debops` Python package, a library and CLI for managing DebOps
  projects.
- `docs/`: Sphinx documentation written in reStructuredText.

Roles target the current Debian Stable release. They do not pin Debian release
numbers. When a role needs newer software than Stable ships, the role installs
it from Debian Backports or from upstream packages.

## Ground rules

The DebOps LLM-Generated Contributions Policy governs AI-generated content.
Read `docs/meta/policy/ai-contributions.rst` before your first contribution.
The policy is authoritative. This file lists only the operational rules:

- A human must review, understand and be able to explain every submitted change.
- A commit that contains LLM-generated content carries a `Generated-By: LLM`
  trailer. Such a commit should be OpenPGP signed, per the policy's signing
  requirements.
- Source files carry copyright comment lines and an `SPDX-License-Identifier`
  comment. The copyright lines credit the human operator who made the change
  and the DebOps project, for example:

      Copyright (C) 2026 Jane Doe <jane@example.org>
      Copyright (C) 2026 DebOps <https://debops.org/>

  An LLM does not hold copyright. Keep the existing headers when you edit a
  file, and add matching headers to new files, in the style of the
  surrounding files. Role and playbook files use `GPL-3.0-only`. Files under
  `lib/`, the `Makefile` and Python code use `GPL-3.0-or-later`.
  `make spdx` checks the headers with REUSE.

## Boundaries

- Do not run playbooks against managed hosts without explicit human approval
  for that exact action. Do not log in to managed hosts without the same
  approval. Managed hosts run production services. Hosts in a test project
  directory with a test inventory are not production infrastructure. Never
  point a test project directory at production hosts.
- Do not create, print or commit credentials, private keys or other secrets.
  Secrets do not live in this repository. They live in the `secret/`
  subdirectory of a project directory, and the `debops.secret` role manages
  that architecture. The `debops` commands provide the infrastructure for
  encrypted secrets in project directories. See "Development environment"
  below.
- The build generates `src/debops/__version__.py`, `VERSION` and `CREDITS`.
  Do not edit them. Git does not track `src/debops/__version__.py` and
  `VERSION`.
- Keep changes scoped to the task. Do not reformat or restructure code outside
  the scope of your change.
- If the code you edit contradicts these instructions, follow the code.
  Note the conflict in your change description.

## Verify before you write

Models remember versions of this project that no longer exist. Do not write
DebOps facts from memory. Look them up in the tree:

- Before you write a role name, verify that the role exists:
  `ls ansible/roles/`.
- Before you describe a role variable, read the variable in the role's
  `defaults/main.yml`.
- Before you report work as done, run the make targets relevant to your
  change.
- Do not state counts, file lists or version numbers from recall. Read or count
  them in the repository.

Role names in these files are examples that illustrate a convention. The role
you edit and its layer neighbors are the source of truth for its own
conventions.

## Repository map

| Path | Contents |
|---|---|
| `ansible/roles/` | The Ansible roles, one service or concern per role |
| `ansible/playbooks/` | Site playbooks such as `site.yml` and `common.yml` |
| `ansible/playbooks/layer/` | Layer playbooks that order the role stack |
| `ansible/playbooks/service/` | One playbook per role, with the roles it depends on |
| `ansible/playbooks/scope/` | One playbook per role, applied on a host independently |
| `ansible/collections/` | The `debops.debops` Ansible Collection packaging |
| `src/debops/` | The `debops` Python library and CLI |
| `src/tests/` | Unit and integration tests for the Python code |
| `docs/` | Sphinx documentation sources |
| `lib/` | Support scripts for development, CI and Docker images |
| `CHANGELOG.rst` | The project changelog, one file at the repository root |

## How the project fits together

These facts are hard to see from any single file:

- The roles and playbooks in the monorepo are read-only by design. Site
  configuration happens in a project directory, through inventory variables,
  override files, task extension files and secrets. The override mechanisms
  exist because the monorepo content does not change per site.
- The layer playbooks in `ansible/playbooks/layer/` import other playbooks and
  roles in a fixed order. A role's layer is the playbook tree that reaches the
  role. Some roles belong to more than one layer.
- Roles do not declare dependencies in `meta/main.yml`. Playbook order and
  Ansible local facts connect roles. Details in `ansible/AGENTS.md`.
- Roles integrate with each other through variables named
  `<role>__<base>__dependent_*` in `defaults/main.yml`. `<base>` names the
  role that consumes the variables. The segment may be absent when the role
  declares variables for its own needs, for example
  `keyring__dependent_gpg_user`.
- The documentation build renders RST comments from `defaults/main.yml` into
  the role reference pages. Role pages also live under
  `docs/ansible/roles/<role>/`.
- `master` is the rolling development branch. Stable releases cut `stable-x.y`
  branches. `docs/news/releases.rst` documents the release model.

## Development environment

DebOps uses project directories for deployment and for development. A project
directory holds one managed environment: its inventory, secrets and
configuration.

- Install the package from the monorepo in editable mode, for example
  `pipx install -e /path/to/debops`. Editable mode matters for development:
  the installed package points at the monorepo's Ansible Collection, so every
  project directory sees the monorepo's roles and playbooks directly.
- Develop Ansible content in the monorepo. Test it in a separate project
  directory with its own test environment. Do not test against production
  infrastructure.
- Under editable mode, changes to `src/debops/` take effect on the next
  command. Test CLI and library changes directly in a project directory.
- Project directories support encrypted secrets through EncFS or git-crypt.
  Project directory creation selects the mechanism with
  `debops project init --encrypt encfs` or `debops project init --encrypt
  git-crypt`. Without the option, the secret store stays plain. The GPG
  recipients come from the `--keys` option. The GPG keys and the encryption
  commands must be available beforehand, and EncFS needs FUSE support.
- `docs/user-guide/project-directories.rst` documents the project directory
  structure and function.

## Commands

Run the make targets from the repository root. Split the work into phases.
Run the fast targets while you write code. Run the slow targets once, before
you report the work as done. Do not run slow targets after every file change.

Fast targets, seconds to a few minutes:

- `make yaml` runs yamllint over the YAML files.
- `make pep8` runs pycodestyle over the Python code.
- `make shell` runs shellcheck over shell scripts.
- `make spell` runs codespell over the tree.
- `make syntax` checks the playbook syntax.
- `make unit` and `make integration` run the pytest suites for `src/debops/`.

The `make lint` and `make syntax` targets generate `ansible.cfg` and install
collection dependencies on first run, which needs network access.
`make check` fails on a dirty git tree.

Slow targets, run once at the end:

- `make lint` runs ansible-lint over the roles. It walks the whole Ansible
  codebase and takes a long time.
- `make docs` and `make man` build the Sphinx HTML and manual pages.
  Rebuilds are faster than clean builds. These builds are strict: warnings
  fail the build.
- `make links` runs the Sphinx linkcheck over the documentation. It may also
  take a long time.
- `make test` runs the full suite, including the slow targets. It does not
  run the linkcheck or the Docker build.

Enable the pre-commit checks with `git config core.hooksPath lib/git-hooks`.
CI runs the same checks over the whole tree.

## Branches and backports

- Work on feature branches created from `master`. Rebase on `upstream/master`
  before you open a pull request. `DEVELOPMENT.rst` describes the fork
  workflow.
- Do not squash or rewrite commit history. Bisecting depends on it. A new role
  is the exception: one commit is an acceptable start.
- Changelog entries in `CHANGELOG.rst` are welcome but not required.
  Maintainers update the changelog before a merge when needed.
- Backport rules differ by codebase:
  - Python fixes under `src/` are candidates for backport to `stable-x.y`
    branches. Keep them small and free of new dependencies.
  - Ansible content moves to stable branches only when it needs no changes to
    the Ansible inventory or the managed environment.

## Where to learn more

- `docs/user-guide/universal-configuration.rst`: the Universal Configuration
  format that many roles use to generate service configuration.
- `docs/user-guide/project-directories.rst`: project directory structure and
  function.
- `docs/developer-guide/`: developer documentation, including testing and the
  contribution workflow.
- `docs/user-guide/playbooks.rst`: playbook layers, service playbooks and
  scope playbooks.
- `docs/meta/policy/`: project policies, including AI contributions and code
  signing.
- `docs/news/releases.rst`: release model, branches and backport rules.
- `docs/ansible/role-index.rst`: the index of all roles, grouped by category.

## Changes to these instructions

Git tracks these files. Read the git history to see what changed since
your last session.
