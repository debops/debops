# AGENTS.md

Instructions for AI coding agents that edit the Python code under `src/`. The
root `AGENTS.md` applies here too. Read both files.

## Layout

- `src/debops/cli/`: the command line interface. `subcommands.py` selects
  the section, `arguments.py` formats argparse help and `interpreter.py`
  dispatches the parsed command. Each command family has its own module.
- `src/debops/core/`: the library layer. The domain subpackages:
  - `ansible/`: the Ansible process runs, the inventory handling and the
    Ansible secret store.
  - `ssh/`: the `debops ssh`, `debops scp` and `debops sftp` commands, the
    known_hosts store and the DNS-based host discovery.
  - `tofu/`: the OpenTofu integration. See "Project directory views" below.
  - The single modules: `checklists.py` parses the checklist documents,
    `config.py` reads the configuration, `secrets.py` defines the base
    secret store. `exceptions.py` defines every exception type.
- `src/debops/_data/`: the package data. See "Package data" below.
- `src/tests/unit/`: unit tests.
- `src/tests/integration/`: integration tests.

## The CLI layer and the library layer

The `cli/` package parses options and prints the output. The `core/` package
holds the logic. `core/` modules do not import from `cli/`. Keep logic that
a unit test can run without the CLI in `core/`. Register new sections in
`Subcommands` and keep each parser and handler in the same family module.
For example, `checklist.py` uses `parse_checklist()` to select a command.
The command parser returns the handler and the parsed arguments. The
handler receives the configuration and working directory through the
interpreter and decides whether to open or create a project. The integration
tests in `src/tests/integration/` exercise the commands end to end.

## Package data

The package ships `src/debops/_data/` with the installed package.

- `_data/defaults.toml` holds the default configuration options. The code
  renders the file through Jinja before it parses the TOML. The environment
  variable fallbacks use the `{{ env['NAME'] | d('default') }}` syntax.
- `_data/ansible/collections/ansible_collections/debops/debops/` embeds the
  DebOps Collection in the package. In the monorepo, its `roles/`,
  `plugins/` and `playbooks/` entries are symlinks into `ansible/`. Edit
  the originals under `ansible/`. The symlinks follow.
- `_data/checklists/` carries the default checklist documents.
- `_data/templates/` carries the project directory templates and the
  inventory spec templates. The project templates define the
  `override_paths` interface. See below.

## The configuration system

The `Configuration` class in `core/config.py` reads the modern `project.yml`
format and the legacy `.debops.cfg` format. The schema
`_data/debops/config/schema.json` validates the modern format and rejects
unknown options. New options get their defaults in `_data/defaults.toml`
and a schema entry. The `debops config` commands read and write the
options. Read `docs/user-guide/configuration.rst` when an option or its
default changes.

## Project directory views

A project directory carries views. The default view is `system`. An Ansible
view lives in `ansible/views/<view>/` and holds the inventory and the
Ansible secret store. A Tofu view lives in `tofu/views/<view>/` and holds
the OpenTofu root: the local backend, the generated `providers.tf` and
`modules.tf`, and the state. OpenTofu encrypts the state at rest. The view
configuration drop-ins live in `.debops/conf.d/` under the
`view-<view>-<topic>.toml` naming. The `debops tofu` operations are
`mkview`, `update`, `install`, `inventory`, `plans`, `rekey` and `cache`.

## Secrets

The base `SecretStore` lives in `core/secrets.py`. The Ansible store in
`core/ansible/secrets.py` keeps the secrets of an Ansible view encrypted
with EncFS or git-crypt. The Tofu store in `core/tofu/secrets.py` keeps the
state passphrase of a Tofu view. The store type detection prefers a
repository-wide git-crypt setup, then the EncFS marker of the Ansible
views. A project with neither keeps the store plain. The root `AGENTS.md`
states the secrets boundary.

## Commands

The root `AGENTS.md` lists the make targets. Run `make unit` and
`make integration` while you edit. `make coverage` runs all tests with a
combined report and enforces a 94% coverage floor. New code needs tests.

## Test suite

Unit tests mirror the modules. `src/tests/unit/core/test_<module>.py` tests
each module in `core/`, and `src/tests/unit/cli/` tests the CLI. A new
module gets its test file. The test files at the root of `src/tests/unit/`
guard cross-codebase invariants:

- `test_playbook_coverage.py` requires a scope playbook for every service
  playbook.
- `test_collection_manifest.py` compares the Collection manifest with the
  changelog.
- `test_stamp_version.py` tests the version stamp script in `lib/`.

## Language level

The package supports Python 3.11 and newer. `setup.py` records the exact range.
Keep new code compatible with the oldest supported version.

## The override_paths interface

The `override_paths` section is defined in the project templates under
`src/debops/_data/templates/projectdir/`: `modern/project.yml.j2` for
modern projects, `legacy/debops.cfg.j2` for legacy ones. The schema
`src/debops/_data/debops/config/schema.json` validates it. The
Collection lookup plugins `file_src`, `template_src` and `task_src`
read it, and the `debops_config` plugin util re-reads it when the
`debops` module is not installed. The plugins also branch on the
project type value and on the `views.system` view name.

Change the section, its keys or its format only together with all of
its consumers: both templates, the schema, the plugins under
`ansible/plugins/lookup/` and `ansible/plugins/plugin_utils/`.
`docs/developer-guide/configuration-options.rst` states the same rule.

## Documentation

The OpenTofu integration has its own guide at `docs/opentofu-guide/`. The
ssh suite, the checklists, the hooks and the inventory specs have user
guide pages under `docs/user-guide/`. Read the matching page when a
command changes its behavior.

## Testing changes

Install the package in editable mode. CLI and library changes then take
effect immediately. Run `debops` from a project directory to test a change
against real project data. The root `AGENTS.md` describes the setup.

## Backports

Fixes in this codebase are candidates for backport to `stable-x.y` branches.
Keep a fix small when you intend it for backport:

- Fix one problem per change.
- Do not add dependencies to a backportable fix.
- Older stable branches may support older Python releases. Check the target
  branch before you use newer language features.
