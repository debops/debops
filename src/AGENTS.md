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
