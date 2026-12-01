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
- `COPYRIGHT`: the role's copyright and license information.

## Role task prologue

Some roles use the DebOps filter and lookup plugins. Such roles import the
`ansible_plugins` role at the top of `tasks/main.yml`. That role carries copies
of the DebOps plugins for use outside the Collection. Not all roles import
it. Read the prologue of the role you are editing and follow it.

A role that needs secrets imports the `secret` role in `tasks/main.yml`. The
import position varies between roles. See "Secrets" below.

Some roles ship default `pre_main.yml` and `post_main.yml` extension files in
`tasks/<role>/`, included through the `task_src` lookup. A play extends such a
role by placing its own `pre_main.yml` or `post_main.yml` file in a project
directory, under `ansible/overrides/tasks/<role>/` or under another path
configured as `override_paths.tasks_path`. The project files take precedence
over the role's own files.

The `file_src` and `template_src` lookups resolve file and template paths
through the same override mechanism. A project directory provides its own
version of a rigid file or template shipped by a role, under
`ansible/overrides/files/` or `ansible/overrides/templates/`. Universal
Configuration templates rarely need this, because their variables already
make them configurable. The lookups exist for the rigid files and templates
a role ships.

## Variable documentation in defaults

The documentation build renders RST comments in `defaults/main.yml` into the
role reference pages. Keep this structure intact when you edit defaults:

- Documentation blocks open with a `[[[` fold marker and close with `]]]`.
  A modeline at the top of the file enables the Vim fold markers.
- A `# ]]]` marker inside a YAML text block becomes part of that text. Let
  the fold close after the text ends. The fold closes either on the last
  parameter line of the item, for example `weight: 1  # ]]]`, or on a
  following comment line at the fold level.
- Outside text blocks, follow the fold structure already present in the file.

The build renders the variable reference pages from these comments. Narrative
role pages live under `docs/ansible/roles/<role>/`. Check both when a change
affects role behavior or variables.

## Conventions

- Roles do not declare dependencies in `meta/main.yml`. Playbook order and
  Ansible local facts connect roles. Do not add `dependencies:` entries.
- Integration variables follow the pattern `<role>__<base>__dependent_*` in
  `defaults/main.yml`. `<base>` names the role that consumes the variables,
  and it may be absent when the role declares variables for its own needs,
  for example `keyring__dependent_gpg_user`. Use this pattern when one role
  feeds another.
- Roles target the current Debian Stable release. Do not pin Debian release
  numbers. Install newer software from Debian Backports or upstream packages.
- Role enablement differs between roles. Some roles separate `<role>__enabled`
  from `<role>__deploy_state`. In some roles, `<role>__enabled: False` removes
  the configuration. Some roles have no enablement variable. Read the role's
  defaults before you change its behavior.
- Local fact scripts generally run regardless of `<role>__enabled`, because
  other roles consume the facts they write. Do not gate fact scripts on the
  enablement variable in new code. A few older roles gate theirs. Leave that
  alone unless the task is yours.
- Many roles generate service configuration through the Universal
  Configuration format. Read `docs/user-guide/universal-configuration.rst`
  before you change defaults or templates that feed it.
- Role variable lists follow a cascade. A role defines `default`, `dependent`
  and user-facing lists, and tasks combine them with
  `q("flattened", ...)`. When you add a variable, extend the existing list
  structure instead of starting a new one.
- Roles keep user-facing variables in `defaults/main.yml`, where the
  inventory can override them. Most roles define no `vars/main.yml`. The few
  that do use it for internal data, not for user configuration. Put new
  user-facing variables in `defaults/main.yml`.
- Role `meta/main.yml` files declare `collections: [ 'debops.debops' ]` so
  role tasks can use bare role and module names. New scope and service plays
  declare the keyword at play level.

## DebOps Ansible plugins

The Collection ships the DebOps filter, lookup and module plugins under
`ansible/plugins/`, in the `filter/`, `lookup/` and `modules/`
subdirectories. The `ansible_plugins` role carries copies under
`filter_plugins/`, `lookup_plugins/` and `library/` for use outside the
Collection, in project directories.

Keep both copies of a plugin in sync when you edit it. The Collection
copy is the primary target and takes precedence. The role copies may be
phased out at some point. `make test` diffs the main filter copy
(`debops_filter_plugins.py`) only. Diff the plugin you edit against its
role copy:

    diff ansible/plugins/lookup/<name>.py \
        ansible/roles/ansible_plugins/lookup_plugins/<name>.py

Apply your change to both copies. Port the change into the role copy
instead of copying the whole file over it. Role copies may keep code
that the Collection copy drops, for example support for old Ansible
releases.

## Secrets

The root `AGENTS.md` states the secrets boundary. A role that needs secrets
imports `debops.secret` in `tasks/main.yml`:

    - name: Import DebOps secret role
      ansible.builtin.import_role:
        name: 'secret'

The import brings in the `secret` variable. By default it resolves to the
`secret/` directory next to the inventory. Use it in `password` lookup paths
in defaults and tasks. Do not define or override the `secret` variables in
other roles. To see the pattern in real roles, search
`ansible/roles/*/tasks/main.yml` for the secret import and study a role close
to the one you edit.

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

The root `AGENTS.md` lists the make targets and the fast/slow split. Run the
fast targets while you edit. Run `make lint` once, at the end of your work.

## Testing changes

A project directory is the development environment for Ansible content. With
the monorepo installed in editable mode, a project directory sees the
monorepo's roles and playbooks directly. Create a test project directory with
its own test environment and run the affected playbooks there. The root
`AGENTS.md` describes the setup.

Run one role on a host with its scope playbook:

    debops run scope/<role> -l <host>

DebOps recognizes a subset of Ansible options before the playbook name, for
example `-l <host>`. `debops run --help-ansible` lists them. Any other
options go after the playbook name.

Scope playbooks live in `ansible/playbooks/scope/`, one per role.
`docs/user-guide/playbooks.rst` documents them. A scope playbook imports the
`global_handlers` role and the role itself, tagged `role::<name>` and
`skip::<name>`. Some scope playbooks run an alternative role entry point
through `tasks_from` on already configured hosts, for example
`scope/apt/update.yml` runs the `apt` role with `main_update.yml` to update
the APT cache.

## Backports

Only changes that require no modifications to the Ansible inventory or the
managed environment are candidates for `stable-x.y` branches. The root
`AGENTS.md` states the backport rules. `docs/news/releases.rst` documents
the release model.
