# AGENTS.md

Instructions for AI coding agents that edit Ansible content: the roles under
`ansible/roles/`, the playbooks under `ansible/playbooks/` and the Collection
under `ansible/collections/`. The root `AGENTS.md` applies here too. Read both
files.

## Role anatomy

Each role lives in `ansible/roles/<name>/`. The common paths:

- `defaults/main.yml`: role variables, with RST documentation comments.
- `tasks/main.yml`: the task logic.
- `handlers/main.yml`: service handlers.
- `templates/` and `files/`: Jinja2 templates and static files.
- `meta/main.yml`: role metadata.

## Variable documentation in defaults

The documentation build renders RST comments in `defaults/main.yml` into the
role reference pages. Keep this structure intact when you edit defaults:

- Documentation blocks open with a `[[[` fold marker and close with `]]]`.
  A modeline at the top of the file enables the Vim fold markers.
- A `# ]]]` marker written inside a YAML text block becomes part of that text.
  End block scalars with the next parameter line instead, often a `state:`
  parameter such as `state: 'present'`, `state: 'comment'` or `state: 'init'`.
- Outside text blocks, follow the fold structure already present in the file.

## Conventions

- Roles do not declare dependencies in `meta/main.yml`. Playbook order and
  Ansible local facts connect roles. Do not add `dependencies:` entries.
- Integration variables follow the pattern `<role>__<base>__dependent_*` in
  `defaults/main.yml`. Use this pattern when one role feeds another.
- Roles target the current Debian Stable release. Do not pin Debian release
  numbers. Install newer software from Debian Backports or upstream packages.
- Role enablement differs between roles. Some roles separate `<role>__enabled`
  from `<role>__deploy_state`. In some roles, `<role>__enabled: False` removes
  the configuration. Some roles have no enablement variable. Read the role's
  defaults before you change its behavior.
- Local fact scripts run regardless of `<role>__enabled` because other roles
  consume the facts they write. Do not gate fact scripts on the enablement
  variable.
- Many roles generate service configuration through the Universal
  Configuration format. Read `docs/user-guide/universal-configuration.rst`
  before you change defaults or templates that feed it.

## Secrets

Secrets do not live in this repository. They live in the `secret/` subdirectory
of a project directory. The `debops.secret` role manages that directory and
the conventions around it.

A role that needs secrets imports `debops.secret` at the top of its
`tasks/main.yml`:

    - name: Import DebOps secret role
      ansible.builtin.import_role:
        name: 'secret'

The import brings in the `secret` variable. By default it resolves to the
`secret/` directory next to the inventory. Use it in `password` lookup paths
in defaults and tasks. Do not define or override the `secret` variables in
other roles. Study `debops.netbox`, `debops.postgresql` and `debops.filebeat`
for the actual usage patterns.

Do not write secret values into role defaults, templates or inventory files.
Read `docs/ansible/roles/secret/` before you add a secret path to a role.

## GPG keys

The `debops.keyring` role manages GPG keys for UNIX accounts and APT
repositories. A role declares its key needs as `<role>__keyring__dependent_*`
variables in `defaults/main.yml`. The service playbook runs the `keyring`
role before the service role and passes those variables to it. Do not
implement GPG key handling inside a role. This keeps the code centralized
and auditable.

The `debops.apt` role is the exception. APT keyrings are its own concern, so
it manages them directly.

## Checks

Run the fast targets while you edit. Run `make lint` once, at the end of your
work. It takes about 20 minutes over the whole codebase.

- `make lint` runs ansible-lint over the roles.
- `make yaml` runs yamllint over the YAML files.
- `make syntax` checks playbook syntax.

## Testing changes

A project directory is the development environment for Ansible content. With
the monorepo installed in editable mode, a project directory sees the
monorepo's roles and playbooks directly. Create a test project directory with
its own test environment and run the affected playbooks there. The root
`AGENTS.md` describes the setup.

## Role documentation

The documentation build renders the variable reference pages from the
`defaults/main.yml` comments. Narrative pages live under
`docs/ansible/roles/<role>/`. Check both when a change affects role behavior or
variables.

## Backports

Only changes that require no modifications to the Ansible inventory or the
managed environment move from `master` to a `stable-x.y` branch. See
`docs/news/releases.rst`. If you want a change backported, keep it within that
rule.
