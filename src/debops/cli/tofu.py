# Copyright (C) 2026 Maciej Delmanowski <drybjed@gmail.com>
# Copyright (C) 2026 DebOps <https://debops.org/>
# SPDX-License-Identifier: GPL-3.0-or-later

"""Argument parsing and handlers for debops tofu."""

import argparse
import logging
import os
import sys
import time

from ..core.exceptions import NoDefaultViewException, ViewNotFoundError
from ..core.projectdir import ProjectDir
from ..core.tofu import cache
from ..core.tofu import plans as plans_module
from ..core.tofu.binary import reconcile_binaries
from ..core.tofu.inventory import render_view_inventory
from ..core.tofu.modules import resolve_modules
from ..core.tofu.plans import plan_rows, resolve_plan_file
from ..core.tofu.providers import resolve_providers
from ..core.tofu.registry import view_tofu_root
from ..core.tofu.rekey import rekey_view
from ..core.tofu.runner import TofuOperationFailed, TofuRunner
from ..core.tofu.view import create_view, reconcile_view
from ..core.utils import remove_file, unexpanduser
from . import print_error
from .arguments import argument_parser

logger = logging.getLogger(__name__)


def parse_tofu(cli, argv):
    parser = argument_parser(
            parents=[cli.global_parser], add_help=False,
            usage='''debops tofu [<args>] [--] <operation> [<operation args>]

DebOps-level operations (not passed to the 'tofu' command):
  mkview     create a new view with its store and the environment file
  update     reconcile the files DebOps owns in the view and run
             'tofu init' through the wrapper
  install    install the OpenTofu binaries which the views pin
  inventory  render the inventory outputs of the view into the
             Ansible view's inventory
  plans      list the plan files the wrapper saves for the view and
             show, apply or delete one of them by its id
  rekey      rotate the state passphrase of the view through the
             fallback key provider of the OpenTofu encryption
  cache      list and clean the OpenTofu cache of the project''',
            epilog="The operation and its arguments are passed to "
                   "the 'tofu' command; the DebOps options come "
                   'before the operation, the options of the '
                   'operation after it.')
    # The options of the section and the ones inherited from the
    # global parser share the 'DebOps options' section of the
    # composed help screen
    parser._optionals.title = 'DebOps options'
    parser.add_argument(
            '-h', '--help', action='store_true',
            help='show the OpenTofu help followed by the options '
                 'of the wrapper')
    parser.add_argument('-V', '--view', type=str,
                        help='select the infrastructure view '
                             'to use for the "tofu" command')
    parser.add_argument('-E', '--bell', default=False,
                        help='notify the user at the end '
                             'of the OpenTofu operation',
                        action='store_true')
    parser.add_argument('--no-color', default=False,
                        help='strip the ANSI color codes '
                             'from the operation output',
                        action='store_true')
    parser.add_argument('-w', '--workspace', type=str,
                        help='run the operation against the '
                             'named workspace of the view, '
                             'overriding the workspace '
                             'configured for the view')
    parser.add_argument('-M', '--allow-missing-state',
                        default=False, action='store_true',
                        help='proceed with the state-touching '
                             'operations on a view whose state '
                             'file is missing: for the '
                             'deliberate wipe-and-rebuild')
    parser.add_argument('--eval', default=False,
                        help='print the OpenTofu command '
                             'and exit',
                        action='store_true')
    parser.add_argument('tofu_args', type=str, nargs=argparse.REMAINDER,
                        help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    _parse_tofu_operation(args)
    if args.help:
        args.help_body = _tofu_help_body(parser)
    return do_tofu, args


def _tofu_help_body(parser):
    """The help of the wrapper without the usage synopsis: the
    composed help screen prints the OpenTofu help first, whose
    rewritten usage line stands in for ours."""
    return parser.format_help().split('\n', 1)[1]


def _parse_tofu_operation(args):
    """Parse the options of the DebOps-level tofu operations: the
    operations which the wrapper does not pass to the 'tofu'
    command carry their own options and their own help screens."""
    if args.tofu_args and args.tofu_args[0] == '--':
        # The '--' separator the usage line promises between the
        # wrapper options and the operation: a leading one must
        # not turn the DebOps-level operations into raw
        # passthrough
        args.tofu_args.pop(0)
    if (not args.tofu_args
        or args.tofu_args[0] not in ('mkview', 'update',
                                     'install', 'inventory',
                                     'plans', 'rekey',
                                     'cache')):
        return
    if args.tofu_args[0] == 'mkview':
        parser = argument_parser(
                usage='debops tofu mkview [<options>] <new_view>',
                description='create a new OpenTofu view with its '
                            'encrypted store and the environment '
                            'key file of the view')
        parser.add_argument('-v', '--verbose', action='count',
                            help='increase output verbosity '
                                 '(e.g., -vv is more than -v)')
        parser.add_argument('-e', '--encrypt', type=str, nargs='?',
                            choices=['encfs', 'git-crypt', 'plain'],
                            help="the encryption of the view's "
                                 'secret store: the mechanism '
                                 'detected in the project is the '
                                 "default -- 'git-crypt' for the "
                                 'repository-wide setup, '
                                 "'encfs' where the Ansible views "
                                 'carry EncFS volumes; required '
                                 'when the project carries no '
                                 "store yet, and 'plain' commits "
                                 'the passphrase unencrypted')
        parser.add_argument('--keys', type=str,
                            help='list of GPG recipients with '
                                 'secret access, delimited by '
                                 'commas; required for EncFS')
        mkview_options = parser.add_argument_group(
                "the 'debops tofu mkview' options")
        mkview_options.add_argument('-p', '--provider', type=str,
                                    action='append', default=None,
                                    help='require the OpenTofu provider '
                                         'in the created view, as a '
                                         'registry source address; '
                                         'repeatable')
        mkview_options.add_argument('-m', '--module', type=str,
                                    action='append', default=None,
                                    help='instantiate the OpenTofu module '
                                         'in the created view, as a '
                                         'registry source address; '
                                         'repeatable')
        parser.add_argument('new_view', type=str,
                            help='name of the view to create')
        parser.parse_args(args.tofu_args[1:],
                          namespace=args)
        return
    if args.tofu_args[0] == 'inventory':
        parser = argument_parser(
                usage='debops tofu inventory [<options>]',
                description="render the inventory outputs of the "
                            "view into the Ansible view's "
                            'inventory: the hosts file in the '
                            'configured format, the variables '
                            'files of the hosts and groups, and '
                            'the sensitive values into the '
                            "view's secret store")
        parser.add_argument('-v', '--verbose', action='count',
                            help='increase output verbosity '
                                 '(e.g., -vv is more than -v)')
        parser.add_argument('-f', '--force', action='store_true',
                            help='refresh the state of the view '
                                 'before the render: in-place '
                                 'changes and late DHCP leases '
                                 'land in the inventory')
        parser.add_argument('-n', '--dry-run', action='store_true',
                            help='only simulate the render: '
                                 'report the changes without '
                                 'applying them')
        parser.add_argument('-t', '--to-view', type=str,
                            help="render into the named Ansible "
                                 "view's inventory and store "
                                 'instead of the mirror view of '
                                 'the same name')
        parser.add_argument('--diff', action='store_true',
                            help='print the unified diffs of the '
                                 'changes instead of the paths')
        parser.parse_args(args.tofu_args[1:],
                          namespace=args)
        return
    if args.tofu_args[0] == 'plans':
        parser = argument_parser(
                usage='debops tofu plans [<verb> [<id>]]',
                description="list the plan files the wrapper "
                            "saves for the view -- the sequence "
                            'id, the stamp, the size and the '
                            'age -- and show, apply or delete '
                            'one of them by its id. The ids are '
                            'stable while the retention prunes '
                            'the oldest files; the plan files '
                            'are OpenTofu-encrypted')
        parser.add_argument('-v', '--verbose', action='count',
                            help='increase output verbosity '
                                 '(e.g., -vv is more than -v)')
        parser.add_argument('--json', action='store_true',
                            help='render the plan as JSON')
        parser.add_argument('verb', nargs='?',
                            choices=['show', 'apply', 'delete'],
                            help='the operation on one saved '
                                 'plan; the bare operation '
                                 'lists them')
        parser.add_argument('plan_id', nargs='?',
                            help='the sequence id of the saved '
                                 'plan, or the unique prefix of '
                                 'its file name')
        parser.parse_args(args.tofu_args[1:],
                          namespace=args)
        if args.json and args.verb != 'show':
            parser.error("'--json' renders a plan: it needs the "
                         "'show' verb")
        if args.verb and not args.plan_id:
            parser.error("The '{}' verb needs the id of the "
                         'saved plan'.format(args.verb))
        return
    if args.tofu_args[0] == 'rekey':
        parser = argument_parser(
                usage='debops tofu rekey',
                description="rotate the state passphrase of the "
                            "view: the new passphrase is "
                            'generated, the state is '
                            're-encrypted through the fallback '
                            'key provider of the OpenTofu '
                            'encryption, the saved plan files '
                            'encrypted under the retired key '
                            'are removed. An interrupted '
                            'rotation resumes on a re-run')
        parser.add_argument('-v', '--verbose', action='count',
                            help='increase output verbosity '
                                 '(e.g., -vv is more than -v)')
        parser.parse_args(args.tofu_args[1:],
                          namespace=args)
        return
    if args.tofu_args[0] == 'cache':
        parser = argument_parser(
                usage='debops tofu cache [<options>]',
                description="list and clean the OpenTofu cache of "
                            'the project: the data directories of '
                            'its views, the in-tree '
                            "'.terraform/ leftovers of the views "
                            'which predate the data dir relocation, '
                            'and the shared plugin cache. The '
                            'cleaned data is re-derivable: the '
                            'state is tracked in the view tree, '
                            'the next init rebuilds the rest')
        parser.add_argument('-v', '--verbose', action='count',
                            help='increase output verbosity '
                                 '(e.g., -vv is more than -v)')
        parser.add_argument('--clean', action='store_true',
                            help='remove the cache entries of the '
                                 'selected scope: the resolved '
                                 "view's data dir by default")
        parser.add_argument('--project', action='store_true',
                            help="scope the clean to the data "
                                 'dirs of all the views of the '
                                 'project')
        parser.add_argument('--plugins', action='store_true',
                            help='scope the clean to the shared '
                                 'plugin cache of all views and '
                                 'projects')
        parser.add_argument('--reset', action='store_true',
                            help='clean the whole cache root: '
                                 'the data dirs of all projects, '
                                 'the shared plugin cache and the '
                                 'stale entries of the projects '
                                 'which moved away')
        parser.epilog = (
            'The scopes rank from the narrow to the whole: '
            "'--clean' cleans the resolved view, '--project' the "
            'views of the project, \'--plugins\' the shared '
            'provider cache, and \'--reset\' the entire cache '
            'root. Provider binaries live in the shared cache and '
            're-download on the next init; the module state lives '
            'in the data dirs.')
        parser.parse_args(args.tofu_args[1:],
                          namespace=args)
        if args.reset and (args.project or args.plugins):
            parser.error("'--reset' cleans the whole cache root: "
                         "it does not combine with '--project' "
                         "or '--plugins'")
        if args.project and args.plugins:
            parser.error("'--project' and '--plugins' are separate "
                         'scopes: choose one')
        if (args.project or args.plugins or args.reset) and not args.clean:
            parser.error("'--project', '--plugins' and '--reset' are "
                         "scopes of '--clean': give both options")
        return
    if args.tofu_args[0] == 'update':
        parser = argument_parser(
                usage='debops tofu update [<options>]',
                description="reconcile the files DebOps owns in the "
                            "view: the generated 'providers.tf' and "
                            "'modules.tf' files follow the "
                            'dependency sets recorded in the view '
                            "configuration drop-in, and 'tofu init' "
                            'runs through the wrapper to apply the '
                            'changed requirement files')
        parser.add_argument('-v', '--verbose', action='count',
                            help='increase output verbosity '
                                 '(e.g., -vv is more than -v)')
        parser.add_argument('-n', '--dry-run', action='store_true',
                            help='only simulate the reconcile: '
                                 'report the changes without '
                                 'applying them')
        parser.add_argument('--diff', action='store_true',
                            help='print the unified diffs of the '
                                 'changes instead of the paths')
        parser.add_argument('--force', action='store_true',
                            help='overwrite, clear or remove paths '
                                 'which already exist')
    else:
        parser = argument_parser(
                usage='debops tofu install [<options>]',
                description='install the OpenTofu binaries which '
                            'the views of the project pin, '
                            'version-keyed in the DebOps data '
                            'directory; the release archives are '
                            'verified against the release '
                            'checksums, whose signature the '
                            'DebOps-managed keyring authenticates')
        parser.add_argument('-v', '--verbose', action='count',
                            help='increase output verbosity '
                                 '(e.g., -vv is more than -v)')
        parser.add_argument('--force', action='store_true',
                            help='reinstall the binaries which are '
                                 'installed already: the download, '
                                 'the verification and the install '
                                 'run again')
    parser.parse_args(args.tofu_args[1:],
                      namespace=args)


def human_age(then):
    """The age of a modification time, human-sized: the seconds,
    the minutes, the hours or the days."""
    seconds = max(int(time.time()) - int(then), 0)
    if seconds < 60:
        return '{} second{} ago'.format(
            seconds, 's' if seconds != 1 else '')
    for span, unit in ((86400, 'day'), (3600, 'hour'),
                       (60, 'minute')):
        if seconds >= span:
            count = seconds // span
            return '{} {}{} ago'.format(
                count, unit, 's' if count != 1 else '')
    return '0 seconds ago'


def do_tofu(context, args):
    if not args.tofu_args and not args.help:
        print_error('At least one operand is required: the OpenTofu '
                    'operation to run; see \'debops tofu --help\'')
        return 2

    try:
        project = ProjectDir(path=args.project_dir, config=context.config,
                             cwd=context.cwd, view=args.view)
    except (IsADirectoryError, NotADirectoryError,
            ViewNotFoundError) as errmsg:
        print_error(errmsg)
        return 1

    # The '--help' option composes the help screen: the OpenTofu
    # help -- its usage lines name the wrapper -- followed by the
    # options of the wrapper
    if args.help:
        runner = TofuRunner(project, ['help'], no_color=args.no_color,
                            workspace=args.workspace)
        runner.execute()
        sys.stdout.write(args.help_body)
        return 0

    # The 'mkview' operation is a DebOps-level command: it creates
    # the view tree, its encrypted store and the environment key
    # file, with the store cycled around the key material
    if args.tofu_args[0] == 'mkview':
        return _do_tofu_mkview(args, project)

    # The 'update' operation is a DebOps-level command: it
    # reconciles the files DebOps owns in the view and runs 'tofu
    # init' through the wrapper
    if args.tofu_args[0] == 'update':
        return _do_tofu_update(args, project)

    # The 'install' operation is a DebOps-level command: it
    # reconciles the OpenTofu binaries which the project's views
    # pin with the installed ones
    if args.tofu_args[0] == 'install':
        return _do_tofu_install(args, project)

    # The 'cache' operation is a DebOps-level command: it lists
    # and cleans the OpenTofu cache of the project. It runs no
    # 'tofu' command, so no hooks fire around it.
    if args.tofu_args[0] == 'cache':
        return _do_tofu_cache(args, project)

    # The 'inventory' operation is a DebOps-level command: it
    # collects the inventory outputs of the view through the
    # wrapper and renders them into the Ansible view's inventory
    if args.tofu_args[0] == 'inventory':
        return _do_tofu_inventory(args, project)

    # The 'plans' operation is a DebOps-level command: it lists
    # the plan files the wrapper saves for the view and shows,
    # applies or deletes one of them by its id
    if args.tofu_args[0] == 'plans':
        return _do_tofu_plans(args, project)

    # The 'rekey' operation is a DebOps-level command: it
    # rotates the state passphrase of the view through the
    # fallback key provider of the OpenTofu encryption
    if args.tofu_args[0] == 'rekey':
        return _do_tofu_rekey(args, project)

    return _run_wrapped_operation(args, project, args.tofu_args,
                                  eval_first=args.eval)


def _note_pending_view_creation(project):
    """Note on stderr when '--eval' would run before the view tree
    is created: the printed command is the one which runs after the
    template application."""
    if os.path.exists(os.path.join(view_tofu_root(project,
                                                  project.view),
                                   'main.tf')):
        return
    logger.warning(
        "The view tree of the view '{}' does not exist yet; the "
        'printed command runs after the template is applied to '
        'it.'.format(project.view),
        extra={'allow': ['stderr', 'syslog']})


def _do_tofu_mkview(args, project):
    """Run the 'debops tofu mkview' operation: create the view
    tree, its encrypted store and the environment key file, with
    the store cycled around the key material."""
    try:
        create_view(project, args.new_view,
                    providers=resolve_providers(project,
                                                args.provider),
                    modules=resolve_modules(project,
                                            args.module),
                    encrypt=args.encrypt, keys=args.keys)
    except (NoDefaultViewException, ValueError,
            ChildProcessError, FileNotFoundError) as errmsg:
        print_error(errmsg)
        return 1
    return 0


def _do_tofu_update(args, project):
    """Run the 'debops tofu update' operation: reconcile the files
    DebOps owns in the view, then run 'tofu init' through the
    wrapper."""
    # The '--eval' option implies the dry-run behavior: the
    # reconcile shows its changes and the printed command is the
    # one which runs after them
    try:
        changes = reconcile_view(project, project.view,
                                 force=args.force,
                                 dry_run=(args.dry_run or args.eval))
    except ValueError as errmsg:
        print_error(errmsg)
        return 1
    _render_tofu_changes(changes, diff=args.diff,
                         dry_run=(args.dry_run or args.eval),
                         color=(sys.stdout.isatty()
                                and not args.no_color))
    if args.dry_run:
        return 0

    return _run_wrapped_operation(args, project, ['init'],
                                  eval_first=args.eval)


def _do_tofu_install(args, project):
    """Run the 'debops tofu install' operation: reconcile the
    OpenTofu binaries which the project's views pin with the
    installed ones. The '--eval' option reports the install
    instead of running it."""
    try:
        installed = reconcile_binaries(project, force=args.force,
                                       dry_run=args.eval)
    except ValueError as errmsg:
        print_error(errmsg)
        return 1
    if args.eval:
        if installed:
            for version in installed:
                print("Would install the pinned OpenTofu binary "
                      "'{}'".format(version))
        else:
            print("The pinned binaries of the views of the project "
                  "{!r} are installed".format(project.name))
        return 0
    if not installed:
        logger.notice(
            'The pinned binaries of the views of the project {!r} '
            'are installed'.format(project.name),
            extra={'allow': ['stderr', 'syslog']})
    return 0


def _do_tofu_cache(args, project):
    """Run the 'debops tofu cache' operation: list the cache
    entries of the project, or remove the ones of the selected
    scope and print the removed paths."""
    if args.reset:
        removed = [cache.reset_cache()]
    elif args.clean:
        if args.project:
            removed = cache.clean_project(project)
        elif args.plugins:
            removed = [cache.clean_plugins()]
        else:
            removed = [cache.clean_data_dir(project)]
    else:
        removed = None
    if removed is not None:
        for path in removed:
            if path:
                print(path)
        return 0
    rows = [(unexpanduser(path), size, note)
            for path, size, note in cache.cache_rows(project)]
    width = max(len(path) for path, _, _ in rows) if rows else 0
    for path, size, note in rows:
        print('{}  {:>7}  {}'.format(path.ljust(width),
                                     cache.human_size(size),
                                     note))
    return 0


def _do_tofu_inventory(args, project):
    """Run the 'debops tofu inventory' operation through the
    core machinery and print the changes it applies."""
    try:
        changes = render_view_inventory(
            project, project.view, force=args.force,
            dry_run=args.dry_run,
            allow_missing_state=args.allow_missing_state,
            bell=args.bell, to_view=args.to_view)
    except TofuOperationFailed as errmsg:
        print_error(errmsg)
        return errmsg.return_code
    except (NoDefaultViewException, ValueError, FileNotFoundError,
            ChildProcessError) as errmsg:
        print_error(errmsg)
        return 1

    _render_tofu_changes(
        changes, diff=args.diff, dry_run=args.dry_run,
        color=(sys.stdout.isatty() and not args.no_color))
    return 0


def _run_wrapped_operation(args, project, tofu_args,
                           eval_first=False):
    """Construct the runner, run the operation, map the failures
    to the exit codes -- the boilerplate the tofu operations
    share. With 'eval_first' the printed command replaces the
    execution: the '--eval' dry-run of the update."""
    try:
        runner = TofuRunner(project, tofu_args, bell=args.bell,
                            no_color=args.no_color,
                            workspace=args.workspace,
                            allow_missing_state=(
                                args.allow_missing_state))
    except (NoDefaultViewException, ValueError,
            FileNotFoundError) as errmsg:
        print_error(errmsg)
        return 1

    if eval_first:
        _note_pending_view_creation(project)
        print(runner.eval())
        return 0

    try:
        return runner.execute()
    except (ChildProcessError, ValueError) as errmsg:
        print_error(errmsg)
        return 1


def _do_tofu_rekey(args, project):
    """Run the 'debops tofu rekey' operation: rotate the state
    passphrase of the view through the fallback key provider of
    the OpenTofu encryption, printing the change records the
    rotation applies."""
    try:
        changes = rekey_view(project, project.view,
                             workspace=args.workspace)
    except (NoDefaultViewException, ValueError, FileNotFoundError,
            ChildProcessError) as errmsg:
        print_error(errmsg)
        return 1
    _render_tofu_changes(changes)
    return 0


def _do_tofu_plans(args, project):
    """Run the 'debops tofu plans' operation: list the plan files
    the wrapper saves for the view, or show, apply or delete one
    of them by its id.

    The listing reads the view's plans directory -- the names
    and the metadata are plaintext-side, no store cycle. The
    show and the apply run through the runner machinery: the
    plan files are OpenTofu-encrypted and the passphrase comes
    from the store's environment file, which the cycle unlocks.
    The delete is a file removal with the id resolved; it
    reports the removed path, the reconcile convention."""
    view_root = view_tofu_root(project, project.view)
    try:
        if args.verb is None:
            rows = plan_rows(view_root)
            for sequence, name, size, mtime in rows:
                print('{:>4}  {}  {:>7}  {}'.format(
                    sequence, plans_module.plan_stamp(name),
                    cache.human_size(size), human_age(mtime)))
            return 0
        plan_file = resolve_plan_file(view_root, args.plan_id)
    except ValueError as errmsg:
        print_error(errmsg)
        return 1
    if args.verb == 'delete':
        remove_file(os.path.join(view_root, plan_file),
                    project=view_root)
        print(plan_file)
        return 0
    return _run_wrapped_operation(
        args, project,
        [args.verb] + (['-json'] if args.json else []) + [plan_file])


def _render_tofu_changes(changes, diff=False, dry_run=False,
                         color=False):
    """Print the changes which the operation applies: the paths
    and the actions, or the unified diffs with '--diff'. A change
    without a diff -- the sensitive files of the inventory render
    -- prints its action line in both modes: the values must not
    reach the terminal."""
    for change in changes:
        if diff and change.get('diff') is not None:
            _print_colored_diff(change['diff'], color=color)
            continue
        action = change['action']
        if dry_run:
            action = 'Would ' + action
        else:
            action = action.capitalize()
        print('{} {}'.format(action, change['path']))


def _print_colored_diff(diff_text, color=False):
    """Print a unified diff, coloring the '+' and '-' lines when
    the output is a terminal."""
    if not color:
        print(diff_text, end='')
        return
    for line in diff_text.splitlines():
        if line.startswith('+') and not line.startswith('+++'):
            print('\033[32m' + line + '\033[0m')
        elif line.startswith('-') and not line.startswith('---'):
            print('\033[31m' + line + '\033[0m')
        else:
            print(line)
