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

## Registration and build

New pages must be registered in the role `index.rst` toctree, and new roles
in `docs/ansible/role-index.rst`. The build is strict: a missing
registration or a broken cross-reference fails `make docs`. Use the Sphinx
roles the neighboring pages use: `:ref:` for labeled cross-references,
`:file:`, `:command:` and `:envvar:` for inline markup.
