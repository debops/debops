# AGENTS.md

Instructions for AI coding agents that edit the Python code under `src/`. The
root `AGENTS.md` applies here too. Read both files.

## Layout

- `src/debops/`: the `debops` package, library modules plus the command line
  interface.
- `src/tests/unit/`: unit tests.
- `src/tests/integration/`: integration tests.

## Commands

The root `AGENTS.md` lists the make targets. Run `make unit` and
`make integration` while you edit. `make coverage` runs all tests with a
combined report and enforces a 94% coverage floor. New code needs tests.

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
