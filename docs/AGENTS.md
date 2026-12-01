# AGENTS.md

Instructions for AI coding agents that edit the documentation under `docs/`.
The root `AGENTS.md` applies here too. Read both files.

## Prose style

Documentation prose follows Simplified Technical English: short sentences,
active voice, one term per concept. The `asd-ste100` and `humanizer` skills
encode the standards when your harness provides them. The upstream sources
are https://www.asd-ste100.org/ and
https://en.wikipedia.org/wiki/Wikipedia:Signs_of_AI_writing.

Documentation in role variables follows the same stylistic rules. The
documentation build renders the RST comments in
`ansible/roles/<role>/defaults/main.yml` into the role reference pages.
Write them as documentation, not as code comments. The fold marker rules
live in `ansible/AGENTS.md`.

The build disables smart quotes through `docs/docutils.conf`. Use straight
quotes everywhere.

## Layout

The documentation set is one Sphinx project rooted at `docs/` and
configured by `docs/conf.py`. The sections:

- `introduction/`: the first pages a new user reads: quick start, install,
  getting started, configuration, FAQ.
- `user-guide/`: the manual. `user-guide/scripts/` documents the `debops`
  command line.
- `admin-guide/`: recipes for specific administration tasks.
- `ansible/`: the role index and the per-role pages. See "Role
  documentation structure" below.
- `opentofu-guide/`: the OpenTofu integration guide.
- `developer-guide/`: contribution workflow, testing, CI and the DEP
  process.
- `meta/`: project information. `meta/policy/` carries the project
  policies, including the AI Contributions Policy.
- `news/`: the release model, the changelog and the upgrade notes.

New pages register in the captioned toctrees of `docs/index.rst`. The
`user-guide/` and `admin-guide/` sections have no index files of their own.
The shared link targets and substitutions live in
`docs/includes/global.rst`. Pages pull them in with
`.. include:: includes/global.rst`. The build never renders `includes/` on
its own.

## Role documentation structure

Each role's documentation lives in `docs/ansible/roles/<role>/`, with a
structure that supports the manual page build:

- `man_description.rst`, `man_synopsis.rst` and `man_index.rst`: the manual
  page fragments. Keep them intact when you edit a page.
- `index.rst`: the role index page with the toctree and the role COPYRIGHT.
- `getting-started.rst` and topic pages: the narrative documentation.
- `defaults/`: the variable reference pages, generated during the build from
  the role defaults. Do not edit them. Edit the role defaults instead.

Roles with complex behavior carry separate topic pages that explain the
variables in detail. See `docs/ansible/roles/ldap/`,
`docs/ansible/roles/slapd/` and `docs/ansible/roles/pki/` for examples. When
a role needs more extensive documentation, provide it: write a topic page
instead of widening a variable comment.

The man page build registers each role automatically: `man_index.rst` when
it exists, `index.rst` otherwise. The man page name is `debops.<role>`, and
the synopsis and authors come from the role's `COPYRIGHT` file.
`docs/developer-guide/contributing-docs.rst` describes the section order
of a role's pages.

## CLI manual pages

The `debops` commands have their documentation in `user-guide/scripts/`: a
shared `index.rst` with the toctree, and a directory per command with its
man page fragments (`man_description.rst`, `man_synopsis.rst`,
`man_index.rst`) and its narrative page. Unlike the role man pages, each
CLI command needs a fixed entry in the `man_pages` list of `docs/conf.py`.
`debops-check` shares the `debops-run` fragments and gets its own entry
with a different name. A new command registers in the
`user-guide/scripts/index.rst` toctree and in `conf.py`.

## Enhancement proposals

The `dep/` directory carries the DebOps Enhancement Proposals. The toctree
uses a glob, so a new `dep-NNNN.rst` file registers itself. `dep-0000.rst`
tracks the DEP numbers. A DEP opens with the header fields the
existing proposals use: `:DPG:`, `:Title:`, `:Author:`, `:Status:`,
`:Type:`, `:Created:` and `:Post-History:`.

## Changelog

`docs/news/changelog.rst` includes the root `CHANGELOG.rst` and nothing
else. Write changelog entries at the root. The root `AGENTS.md` states
when an entry is welcome. `docs/news/releases.rst` documents the release
model, `docs/news/upgrades.rst` the upgrade notes.

## Registration and build

Register new pages in the toctree that matches their section. Role pages
go in the role `index.rst` toctree, and new roles in
`docs/ansible/role-index.rst`. The build is strict (`-n -W`): a missing
registration or a broken cross-reference fails `make docs`. Use the
Sphinx roles the neighboring pages use: `:ref:` for labeled
cross-references, `:file:`, `:command:` and `:envvar:` for inline markup.

The sources are reStructuredText only. The build is not a black box:
`docs/conf.py` generates content on every run.

- The role defaults pages under `docs/ansible/roles/<role>/defaults/` are
  converted from the role YAML by the vendored `_lib/yaml2rst` converter,
  which strips the `[[[` and `]]]` fold markers. Do not edit the generated
  files. Edit the role defaults instead. The conversion caches on file
  mtimes.
- The credits page reads the root `CREDITS` file. When the file is
  missing, the build inserts a placeholder that says to run `make credits`.
- The copyright year range updates itself from the git history. Do not
  edit it in `conf.py`.

The manual page build (`sphinx-build -t manpages -b man`) includes the
`man_*` files that the HTML build excludes. The custom Sphinx extensions
live in `docs/_lib/`: `autolink`, `edit_url`, `manpages` (a custom man
page translator) and the vendored `yaml2rst`. They load through
`docs/conf.py`.

## Testing changes

Build the documentation before you report the work as done:

    make docs
    make man

Both builds are strict. A warning fails the build. The root `AGENTS.md`
lists the target details.

## Backports

Documentation changes move to `stable-x.y` branches like the other
codebases. Check the target branch before you reference features that
exist only on `master`.
