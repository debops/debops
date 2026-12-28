# Copyright (C) 2026 Maciej Delmanowski <drybjed@gmail.com>
# Copyright (C) 2026 DebOps <https://debops.org/>
# SPDX-License-Identifier: GPL-3.0-or-later

"""Argument parsing and handlers for debops project."""

import logging
import os
import subprocess

from ..core.exceptions import (
    InventorySpecError,
    NoDefaultViewException,
    ViewNotFoundError,
)
from ..core.projectdir import ProjectDir
from ..core.projectvenv import ProjectVenv
from ..core.tofu.modules import resolve_modules
from ..core.tofu.providers import resolve_providers
from ..core.tofu.view import create_view
from . import print_error
from .arguments import argument_parser

logger = logging.getLogger(__name__)


def add_bool_argument(parser, name, default=False,
                      required=False, help=None, no_help=None):
    group = parser.add_mutually_exclusive_group(
            required=required)
    option = name.replace('_', '-')
    group.add_argument('--' + option, dest=name,
                       help=help, action='store_true')
    group.add_argument('--no-' + option, dest=name,
                       help=no_help, action='store_false')
    parser.set_defaults(**{name: default})


def parse_project(cli, argv):
    parser = argument_parser(
            description='manage project directory',
            usage='''debops project <command> [<args>]

Commands:
    init    initialize new project directory
    mkview  create a new infrastructure view
    commit  commit current changes in git repository
    refresh refresh existing project directory
    unlock  decrypt secrets in project directory
    lock    encrypt secrets in project directory
    venv    manage Python virtual environment''')
    parser.add_argument('command', help='project command to run')
    return cli.parse_command(parser, argv, {
        'init': parse_project_init,
        'refresh': parse_project_refresh,
        'lock': parse_project_lock,
        'unlock': parse_project_unlock,
        'mkview': parse_project_mkview,
        'commit': parse_project_commit,
        'venv': parse_project_venv,
    })


def add_spec_arguments(parser):
    """Add the options which read and apply an inventory file
    specification. Shared by the 'project' subcommands which can create
    or refresh an Ansible inventory."""
    parser.add_argument('--template', type=str, dest='spec_sources',
                        action='append', metavar='SPEC',
                        help='apply an inventory spec from '
                             'template, file or stdin (multiple)')
    parser.add_argument('-n', '--dry-run', action='store_true',
                        help='only simulate changes from inventory '
                             'spec')
    parser.add_argument('--force', action='store_true',
                        help='overwrite, clear or remove paths which '
                             'already exist')
    parser.add_argument('--allow-io', action='store_true',
                        help='allow commands or file includes in '
                             'inventory spec')
    inspect = parser.add_mutually_exclusive_group()
    inspect.add_argument('--graph', action='store_true',
                         help='display the Ansible inventory graph')
    inspect.add_argument('--list', action='store_true',
                         help='display the Ansible inventory as JSON')
    inspect.add_argument('--host', type=str, metavar='HOST',
                         help='display selected host variables as JSON')


def parse_project_init(cli, argv):
    parser = argument_parser(
            description='initialize new project directory',
            usage='debops project init [<args>] <project_dir>')
    parser.add_argument('-t', '--type', type=str, nargs='?',
                        choices=['legacy', 'modern'],
                        default='legacy',
                        help='select project type (default: %(default)s)')
    parser.add_argument('-V', '--default-view', type=str,
                        default='system',
                        help='name of the default infrastructure view '
                             '(default: %(default)s)')
    add_bool_argument(parser, 'git',
                      help='enable git support (default)',
                      default=True,
                      no_help='disable git support')
    add_bool_argument(parser, 'requirements',
                      help='install Ansible Collections after '
                           'initialization (default)',
                      default=True,
                      no_help="don't install Ansible Collections")
    add_bool_argument(parser, 'venv',
                      help='enable Python virtual environment '
                           '(modern projects only)',
                      default=False,
                      no_help="don't enable Python virtual "
                              "environment")
    add_bool_argument(parser, 'ssh',
                      help='configure the SSH known_hosts store '
                           'of the default view (modern '
                           'projects only)',
                      default=False,
                      no_help="don't configure the SSH "
                              "known_hosts store")
    parser.add_argument('--encrypt', type=str, nargs='?',
                        choices=['encfs', 'git-crypt', 'plain'],
                        help='enable encrypted secrets; plain commits '
                             'the passphrase unencrypted')
    add_bool_argument(parser, 'tofu',
                      help='create the OpenTofu view of the '
                           'default view after the initialization',
                      no_help="don't create the OpenTofu view")
    add_bool_argument(parser, 'pre_commit',
                      help='install the pre-commit hook after '
                           'the initialization',
                      no_help="don't install the pre-commit hook")
    parser.add_argument('--keys', type=str,
                        help='list of GPG recipients with secret access, '
                             'delimited by commas')
    add_spec_arguments(parser)
    parser.add_argument('-v', '--verbose', action="count",
                        help='increase output verbosity '
                             '(e.g., -vv is more than -v)')
    parser.add_argument('project_dir', type=str, nargs='?',
                        default=os.getcwd(),
                        help='path to the project directory')
    args = parser.parse_args(argv)
    return do_project_init, args


def parse_project_refresh(cli, argv):
    parser = argument_parser(
            description='refresh existing project directory',
            usage='debops project refresh [<args>] <project_dir>')
    parser.add_argument('-V', '--view', type=str,
                        help='select the infrastructure view '
                             'to refresh')
    add_spec_arguments(parser)
    parser.add_argument('-v', '--verbose', action="count",
                        help='increase output verbosity '
                             '(e.g., -vv is more than -v)')
    parser.add_argument('project_dir', type=str, nargs='?',
                        default=os.getcwd(),
                        help='path to the project directory')
    args = parser.parse_args(argv)
    return do_project_refresh, args


def parse_project_lock(cli, argv):
    parser = argument_parser(
            description='encrypt secrets inside project directory',
            usage='debops project lock [<args>] <project_dir>')
    parser.add_argument('-V', '--view', type=str,
                        help='select the infrastructure view '
                             'to lock')
    parser.add_argument('-v', '--verbose', action="count",
                        help='increase output verbosity '
                             '(e.g., -vv is more than -v)')
    parser.add_argument('project_dir', type=str, nargs='?',
                        default=os.getcwd(),
                        help='path to the project directory')
    args = parser.parse_args(argv)
    return do_project_lock, args


def parse_project_unlock(cli, argv):
    parser = argument_parser(
            description='decrypt secrets inside project directory',
            usage='debops project unlock [<args>] <project_dir>')
    parser.add_argument('-V', '--view', type=str,
                        help='select the infrastructure view '
                             'to unlock')
    parser.add_argument('-v', '--verbose', action="count",
                        help='increase output verbosity '
                             '(e.g., -vv is more than -v)')
    parser.add_argument('project_dir', type=str, nargs='?',
                        default=os.getcwd(),
                        help='path to the project directory')
    args = parser.parse_args(argv)
    return do_project_unlock, args


def parse_project_mkview(cli, argv):
    parser = argument_parser(
            parents=[cli.global_parser],
            description='create new infrastructure view',
            usage='debops project mkview [<args>] <new_view>')
    parser.add_argument('--encrypt', type=str, nargs='?',
                        choices=['encfs', 'git-crypt'],
                        help='enable encrypted secrets')
    parser.add_argument('--keys', type=str,
                        help='list of GPG recipients with secret access, '
                             'delimited by commas')
    add_bool_argument(parser, 'ssh',
                      help='configure the SSH known_hosts store '
                           'of the new view',
                      default=False,
                      no_help="don't configure the SSH "
                              "known_hosts store")
    add_spec_arguments(parser)
    parser.add_argument('new_view', type=str, nargs='?',
                        help='name of the new infrastructure view')
    args = parser.parse_args(argv)
    return do_project_mkview, args


def parse_project_commit(cli, argv):
    parser = argument_parser(
            description='commit current changes in git repository',
            usage='debops project commit [<args>] <project_dir>')
    parser.add_argument('-v', '--verbose', action="count",
                        help='increase output verbosity '
                             '(e.g., -vv is more than -v)')
    parser.add_argument('project_dir', type=str, nargs='?',
                        default=os.getcwd(),
                        help='path to the project directory')
    args = parser.parse_args(argv)
    return do_project_commit, args


def parse_project_venv(cli, argv):
    parser = argument_parser(
            description='manage Python virtual environment in project '
                        'directory',
            usage='''debops project venv <action> [<args>] [<project_dir>]

Actions:
    enable    activate the environment in an existing project
    install   create the environment and install requirements
    upgrade   upgrade the seed Python packages and Ansible Collections
    recreate  destroy the environment and install it from scratch
    freeze    write the installed package versions to the requirements file''')
    parser.add_argument('action', type=str,
                        choices=['enable', 'install', 'upgrade',
                                 'recreate', 'freeze'],
                        help='action to perform on the environment')
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument('--python', dest='scope', action='store_const',
                       const='python',
                       help='manage only the Python packages')
    scope.add_argument('--collections', dest='scope',
                       action='store_const', const='collections',
                       help='manage only the Ansible Collections')
    scope.add_argument('--all', dest='scope', action='store_const',
                       const='all',
                       help='manage everything (default)')
    parser.set_defaults(scope='all')
    parser.add_argument('-v', '--verbose', action="count",
                        help='increase output verbosity '
                             '(e.g., -vv is more than -v)')
    parser.add_argument('project_dir', type=str, nargs='?',
                        default=os.getcwd(),
                        help='path to the project directory')
    # The 'action' and 'project_dir' positionals need to be matched
    # around the options, which parse_args() cannot do on its own
    args = parser.parse_intermixed_args(argv)
    return do_project_venv, args


def _inspect_mode(args):
    """The inventory inspection mode selected on the command line.

    The '--graph', '--list' and '--host' options are mutually exclusive;
    this collapses them into the mode string the library methods take.
    """
    if args.graph:
        return 'graph'
    if args.list:
        return 'list'
    if args.host:
        return 'host'
    return None


def do_project_init(context, args):
    try:
        project = ProjectDir(path=args.project_dir, config=context.config,
                             cwd=context.cwd,
                             project_type=args.type, create=True,
                             encrypt=args.encrypt, keys=args.keys)
        output = project.create(
            git_repo=args.git, venv=args.venv,
            requirements=args.requirements,
            default_view=args.default_view,
            spec_sources=args.spec_sources,
            allow_io=args.allow_io, dry_run=args.dry_run,
            force=args.force, inspect_mode=_inspect_mode(args),
            inspect_host=args.host, ssh=args.ssh)
        if args.venv and args.requirements:
            venv = ProjectVenv(project)
            venv.install()
    except (IsADirectoryError, NotADirectoryError,
            PermissionError, InventorySpecError, FileNotFoundError,
            ChildProcessError, ValueError) as errmsg:
        print_error(errmsg)
        return 1
    if output:
        print(output)
    if args.tofu:
        status = _init_tofu_view(context, args)
        if status:
            return status
    if args.pre_commit:
        _install_pre_commit(args)
    return 0


def _init_tofu_view(context, args):
    """Create the OpenTofu view of the default view after the
    project initialization.

    The '--encrypt' decision of the initialization carries over:
    'git-crypt' joins the repository-wide store, 'encfs' mounts
    the view's own volume keyed by the '--keys' recipients, and
    without the option the view's store stays plain -- the choice
    belongs to the operator at init; the refusals belong to the
    existing projects and 'debops tofu mkview'."""
    try:
        project = ProjectDir(path=args.project_dir, config=context.config,
                             cwd=context.cwd, view=args.default_view)
        create_view(project, args.default_view,
                    providers=resolve_providers(project),
                    modules=resolve_modules(project),
                    encrypt=args.encrypt or 'plain',
                    keys=args.keys)
    except (NoDefaultViewException, ValueError, ChildProcessError,
            FileNotFoundError) as errmsg:
        print_error(errmsg)
        return 1
    return 0


def _install_pre_commit(args):
    """Install the pre-commit hook of the fresh project.

    The configuration file ships with the project; the hook
    engages after 'pre-commit install'. The tool is optional at
    initialization: a missing binary, a missing git repository
    and a failed install notice and skip -- the initialization
    does not fail over the optional development tool."""
    if not args.git:
        logger.notice(
            "The '--no-git' option left the project without a git "
            'repository: run \'pre-commit install\' after '
            "'git init'.",
            extra={'allow': ['stderr', 'syslog']})
        return
    try:
        result = subprocess.run(['pre-commit', 'install'],
                                cwd=args.project_dir,
                                capture_output=True, text=True)
    except FileNotFoundError:
        logger.notice(
            "The 'pre-commit' tool is not on the PATH: install it "
            "and run 'pre-commit install' in the project to engage "
            'the hook.',
            extra={'allow': ['stderr', 'syslog']})
        return
    if result.returncode != 0:
        logger.notice(
            'The pre-commit hook install failed: {}'.format(
                (result.stderr or result.stdout).strip()),
            extra={'allow': ['stderr', 'syslog']})
        return
    if result.stdout.strip():
        print(result.stdout.strip())
    logger.notice(
        'The pre-commit hook is installed.',
        extra={'allow': ['stderr', 'syslog']})


def do_project_refresh(context, args):
    try:
        project = ProjectDir(path=args.project_dir, config=context.config,
                             cwd=context.cwd,
                             view=args.view)
        output = project.refresh(
            spec_sources=args.spec_sources,
            allow_io=args.allow_io, dry_run=args.dry_run,
            force=args.force, inspect_mode=_inspect_mode(args),
            inspect_host=args.host)
    except (IsADirectoryError, NotADirectoryError, ViewNotFoundError,
            PermissionError, InventorySpecError,
            ChildProcessError, ValueError) as errmsg:
        print_error(errmsg)
        return 1
    if output:
        print(output)
    return 0


def do_project_lock(context, args):
    try:
        project = ProjectDir(path=args.project_dir, config=context.config,
                             cwd=context.cwd,
                             view=args.view)
        try:
            project.lock()
        except (NoDefaultViewException) as errmsg:
            print_error(errmsg)
            return 1
    except (IsADirectoryError, NotADirectoryError, ViewNotFoundError,
            PermissionError, ChildProcessError) as errmsg:
        print_error(errmsg)
        return 1
    return 0


def do_project_unlock(context, args):
    try:
        project = ProjectDir(path=args.project_dir, config=context.config,
                             cwd=context.cwd,
                             view=args.view)
        try:
            project.unlock()
        except (NoDefaultViewException) as errmsg:
            print_error(errmsg)
            return 1
    except (IsADirectoryError, NotADirectoryError, ViewNotFoundError,
            PermissionError, ChildProcessError) as errmsg:
        print_error(errmsg)
        return 1
    return 0


def do_project_mkview(context, args):
    try:
        project = ProjectDir(path=args.project_dir, config=context.config,
                             cwd=context.cwd, encrypt=args.encrypt,
                             keys=args.keys)
        project.mkview(view=args.new_view, ssh=args.ssh)
    except (IsADirectoryError, NotADirectoryError,
            InventorySpecError, ChildProcessError,
            ValueError) as errmsg:
        print_error(errmsg)
        return 1
    return 0


def do_project_commit(context, args):
    try:
        project = ProjectDir(path=args.project_dir, config=context.config,
                             cwd=context.cwd)
        project.commit(interactive=True)
    except (IsADirectoryError, NotADirectoryError,
            PermissionError, ViewNotFoundError) as errmsg:
        print_error(errmsg)
        return 1
    return 0


def do_project_venv(context, args):
    try:
        project = ProjectDir(path=args.project_dir, config=context.config,
                             cwd=context.cwd)
        if args.action == 'enable':
            project.enable_venv(scope=args.scope)
            return 0
        venv = ProjectVenv(project)
        if args.action == 'install':
            venv.install(scope=args.scope)
        elif args.action == 'upgrade':
            venv.upgrade(scope=args.scope)
        elif args.action == 'recreate':
            venv.recreate(scope=args.scope)
        elif args.action == 'freeze':
            venv.freeze(scope=args.scope)
    except (IsADirectoryError, NotADirectoryError,
            PermissionError, FileNotFoundError,
            ChildProcessError, ValueError,
            ViewNotFoundError) as errmsg:
        print_error(errmsg)
        return 1
    return 0
