# AGENTS.md

Instructions for AI coding agents that edit the Python code under `src/`. The
root `AGENTS.md` applies here too. Read both files.

## Layout

- `src/debops/`: the `debops` package, library modules plus the command line
  interface.
- `src/tests/unit/`: unit tests.
- `src/tests/integration/`: integration tests.

## Commands

Run from the repository root:

- `make unit` runs the unit tests with pytest.
- `make integration` runs the integration tests.
- `make pep8` runs pycodestyle over the Python code.
- `make spell` runs codespell over the tree.

## Language level

The package supports Python 3.11 and newer. `setup.py` records the exact range.
Keep new code compatible with the oldest supported version.

## Testing changes

Install the package in editable mode. CLI and library changes then take
effect immediately. Run `debops` from a project directory to test a change
against real project data. The root `AGENTS.md` describes the setup.

## Generated files

The build generates `src/debops/__version__.py` from git history. Git does not
track it. Do not edit or commit it.

## Backports

Fixes in this codebase are candidates for backport to `stable-x.y` branches.
Keep a fix small when you intend it for backport:

- Fix one problem per change.
- Do not add dependencies to a backportable fix.
- Older stable branches may support older Python releases. Check the target
  branch before you use newer language features.
