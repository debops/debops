# Copyright (C) 2026 Maciej Delmanowski <drybjed@gmail.com>
# Copyright (C) 2026 DebOps <https://debops.org/>
# SPDX-License-Identifier: GPL-3.0-or-later

"""Argument parsing and handlers for debops exec, run, check."""

import argparse
import sys
import textwrap

from ..core.ansible.ansibleplaybookrunner import AnsiblePlaybookRunner
from ..core.ansible.ansiblerunner import AnsibleRunner
from ..core.exceptions import NoDefaultViewException, ViewNotFoundError
from ..core.projectdir import ProjectDir
from . import print_error
from .arguments import argument_parser, help_width

# The ansible options the 'run', 'check' and 'exec' subcommands
# recognize as first-class options, in the order they are injected
# into the ansible arguments. Each entry: (dest, short option, long
# option, metavar, group, one-line description used by the
# '--help-ansible' output). The options are hidden from the regular
# '--help' output to keep it readable; '--help-ansible' lists them.
PLAYBOOK_ANSIBLE_OPTIONS = (
    ('check', '-C', '--check', None, 'mode',
     "don't make any changes; predict what would change"),
    ('diff', '-D', '--diff', None, 'mode',
     'show the differences of files and templates when changing'),
    ('syntax_check', None, '--syntax-check', None, 'mode',
     'parse the playbooks and exit; nothing runs'),
    ('step', None, '--step', None, 'mode',
     'one-step-at-a-time; confirm each task before running'),
    ('list_hosts', None, '--list-hosts', None, 'mode',
     'list the affected hosts and exit; nothing runs'),
    ('list_tasks', None, '--list-tasks', None, 'mode',
     'list the tasks and exit; nothing runs'),
    ('list_tags', None, '--list-tags', None, 'mode',
     'list all available tags and exit; nothing runs'),
    ('limit', '-l', '--limit', 'SUBSET', 'shaping',
     'only run plays and tasks whose hosts match the pattern'),
    ('tags', '-t', '--tags', 'TAGS', 'shaping',
     'only run plays and tasks with these tags'),
    ('skip_tags', None, '--skip-tags', 'TAGS', 'shaping',
     'skip plays and tasks with these tags'),
    ('forks', '-f', '--forks', 'N', 'shaping',
     'run this many parallel host processes'),
    ('start_at_task', None, '--start-at-task', 'NAME', 'shaping',
     'start at the task with this name'),
    ('force_handlers', None, '--force-handlers', None, 'shaping',
     'run the notified handlers even if a task fails'),
    ('flush_cache', None, '--flush-cache', None, 'shaping',
     'clear the fact cache for every host'),
    ('user', '-u', '--user', 'NAME', 'connection',
     'connection user'),
    ('become', '-b', '--become', None, 'connection',
     'run operations with become'),
    ('become_user', None, '--become-user', 'NAME', 'connection',
     'user to become (default: root)'),
    ('ask_become_pass', '-K', '--ask-become-pass', None, 'connection',
     'ask for the privilege escalation password'),
    ('ask_pass', '-k', '--ask-pass', None, 'connection',
     'ask for the connection password'),
    ('connection', '-c', '--connection', 'NAME', 'connection',
     'connection type to use'),
    ('timeout', '-T', '--timeout', 'T', 'connection',
     'connection timeout in seconds'),
)

# The 'exec' subcommand runs the ad-hoc 'ansible' command, which
# accepts only the subset below; in particular '-t' is '--tree'
# there, not '--tags'
ADHOC_ANSIBLE_OPTIONS = frozenset((
    'limit', 'forks', 'user', 'become', 'become_user',
    'ask_become_pass', 'ask_pass', 'connection', 'timeout'))


def add_ansible_options(parser, adhoc=False):
    """Add the hidden first-class ansible options to a subcommand
    parser, along with the visible '--help-ansible' option."""
    for dest, short, long_option, metavar, group, option_help in \
            PLAYBOOK_ANSIBLE_OPTIONS:
        if adhoc and dest not in ADHOC_ANSIBLE_OPTIONS:
            continue
        names = [long_option] + ([short] if short else [])
        if metavar is None:
            parser.add_argument(*names, dest=dest,
                                help=argparse.SUPPRESS,
                                action='store_true')
        else:
            parser.add_argument(*names, dest=dest, metavar=metavar,
                                help=argparse.SUPPRESS,
                                action='store')
    parser.add_argument('--help-ansible', action='store_true',
                        help='show the recognized ansible options '
                             'and exit')


def ansible_options_to_args(options, adhoc=False):
    """The recognized ansible options given on the command line,
    as ansible arguments to prepend to the pass-through arguments."""
    result = []
    for dest, _short, long_option, metavar, _group, _option_help in \
            PLAYBOOK_ANSIBLE_OPTIONS:
        if adhoc and dest not in ADHOC_ANSIBLE_OPTIONS:
            continue
        value = options.get(dest)
        if not value:
            continue
        if metavar is None:
            result.append(long_option)
        else:
            result.extend([long_option, value])
    return result


def print_ansible_help(command, adhoc=False):
    """Print the recognized ansible options; the '--help-ansible'
    output."""
    binary = 'ansible' if adhoc else 'ansible-playbook'
    width = help_width()
    print('debops {} recognizes these ansible options directly:'
          .format(command))
    print()
    for group, title in (('mode', 'execution mode:'),
                         ('shaping', 'run shaping:'),
                         ('connection', 'connection:')):
        spellings = []
        for dest, short, long_option, metavar, option_group, _help in \
                PLAYBOOK_ANSIBLE_OPTIONS:
            if option_group != group:
                continue
            if adhoc and dest not in ADHOC_ANSIBLE_OPTIONS:
                continue
            spelling = short + ', ' + long_option if short else long_option
            if metavar:
                spelling += ' ' + metavar
            spellings.append(spelling)
        if not spellings:
            continue
        print('  ' + title)
        print(textwrap.fill(', '.join(spellings), width=width,
                            initial_indent='    ',
                            subsequent_indent='    ',
                            break_long_words=False,
                            break_on_hyphens=False) + '\n')
    print(textwrap.fill(
        'Everything after the playbook name(s) is passed to '
        + binary + ' unchanged; see \'' + binary
        + ' --help\' for its full option set.', width=width,
        break_long_words=False, break_on_hyphens=False))


def parse_exec(cli, argv):
    parser = argument_parser(
            parents=[cli.global_parser],
            usage='debops exec [<args>] [--] <[ansible_args]>',
            description='run Ansible commands directly against hosts',
            epilog='A subset of the ansible options is recognized '
                   'directly; run \'debops exec --help-ansible\' for '
                   'the list. Any other options must be specified '
                   'after the command arguments.')
    parser.add_argument('-V', '--view', type=str,
                        help='select the infrastructure view '
                             'to use for the "ansible" command')
    parser.add_argument('-E', '--bell', default=False,
                        help='notify the user at the end '
                             'of Ansible execution',
                        action='store_true')
    parser.add_argument('--accept', default=False,
                        help='accept unseen ssh host keys on first '
                             'contact for this invocation',
                        action='store_true')
    parser.add_argument('--eval', default=False,
                        help='print the Ansible command '
                             'generated by DebOps',
                        action='store_true')
    add_ansible_options(parser, adhoc=True)
    parser.add_argument('ansible_args', type=str, nargs=argparse.REMAINDER,
                        help='arguments for the '
                             '"ansible" command')
    args = parser.parse_args(argv)

    if args.help_ansible:
        print_ansible_help('exec', adhoc=True)
        sys.exit(0)

    args.ansible_args = (ansible_options_to_args(
                                  vars(args), adhoc=True)
                         + args.ansible_args)
    return do_exec, args


def parse_run(cli, argv):
    parser = argument_parser(
            parents=[cli.global_parser],
            usage='debops run [<args>] [--] <[<namespace>.<collection>/]'
                  'playbook> [playbook] ... [ansible_args]',
            description='run Ansible playbook(s) against hosts',
            epilog='A subset of the ansible-playbook options is '
                   'recognized directly; run \'debops run '
                   '--help-ansible\' for the list. Any other options '
                   'must be specified after the playbook name(s).')
    parser.add_argument('-V', '--view', type=str,
                        help='select the infrastructure view '
                             'to use for the "ansible-playbook" command')
    parser.add_argument('-E', '--bell', default=False,
                        help='notify the user at the end '
                             'of Ansible execution',
                        action='store_true')
    parser.add_argument('--eval', default=False,
                        help='print the Ansible command '
                             'generated by DebOps',
                        action='store_true')
    parser.add_argument('--debug', default=False,
                        help='run with debugging output: -vv, '
                             'ANSIBLE_DEBUG, the remote module '
                             'files kept on the hosts',
                        action='store_true')
    parser.add_argument('--accept', default=False,
                        help='accept unseen ssh host keys on first '
                             'contact for this invocation',
                        action='store_true')
    add_ansible_options(parser)
    parser.add_argument('ansible_args', type=str, nargs=argparse.REMAINDER,
                        help='arguments for the '
                             '"ansible-playbook" command')
    args = parser.parse_args(argv)

    if args.help_ansible:
        print_ansible_help('run')
        sys.exit(0)

    args.ansible_args = (ansible_options_to_args(
                                  vars(args))
                         + args.ansible_args)
    return do_run, args


def parse_check(cli, argv):
    parser = argument_parser(
            parents=[cli.global_parser],
            usage='debops check [<args>] [--] <[<namespace>.<collection>/]'
                  'playbook> [playbook] ... [ansible_args]',
            description='run Ansible playbook(s) in check mode',
            epilog='Check mode with diff output is enabled '
                   'automatically. A subset of the ansible-playbook '
                   'options is recognized directly; run \'debops check '
                   '--help-ansible\' for the list. Any other options '
                   'must be specified after the playbook name(s).')
    parser.add_argument('-V', '--view', type=str,
                        help='select the infrastructure view '
                             'to use for the "ansible-playbook" command')
    parser.add_argument('-E', '--bell', default=False,
                        help='notify the user at the end '
                             'of Ansible execution',
                        action='store_true')
    parser.add_argument('--eval', default=False,
                        help='print the Ansible command '
                             'generated by DebOps',
                        action='store_true')
    parser.add_argument('--debug', default=False,
                        help='run with debugging output: -vv, '
                             'ANSIBLE_DEBUG, the remote module '
                             'files kept on the hosts',
                        action='store_true')
    parser.add_argument('--accept', default=False,
                        help='accept unseen ssh host keys on first '
                             'contact for this invocation',
                        action='store_true')
    add_ansible_options(parser)
    parser.add_argument('ansible_args', type=str,
                        nargs=argparse.REMAINDER,
                        help='arguments for the '
                             '"ansible-playbook" command')
    args = parser.parse_args(argv)

    if args.help_ansible:
        print_ansible_help('check')
        sys.exit(0)

    # Run in check mode with diff output; the flags are added only
    # if the user did not already choose them, as first-class
    # options on either side of the playbook name(s), or as
    # pass-through options after them
    ansible_args = (ansible_options_to_args(vars(args))
                    + args.ansible_args)
    if '--diff' not in ansible_args and '-D' not in ansible_args:
        ansible_args.append('--diff')
    if '--check' not in ansible_args and '-C' not in ansible_args:
        ansible_args.append('--check')
    args.ansible_args = ansible_args
    return do_run, args


def do_exec(context, args):
    try:
        project = ProjectDir(path=args.project_dir, config=context.config,
                             cwd=context.cwd,
                             view=args.view)
    except (IsADirectoryError, NotADirectoryError,
            ViewNotFoundError) as errmsg:
        print_error(errmsg)
        sys.exit(1)

    try:
        runner = AnsibleRunner(project, ansible_args=args.ansible_args,
                               bell=args.bell, accept=args.accept)
    except (NoDefaultViewException, ValueError,
            FileNotFoundError) as errmsg:
        print_error(errmsg)
        sys.exit(1)

    if args.eval:
        print(runner.eval())
        sys.exit(0)
    else:
        try:
            sys.exit(runner.execute())
        except ChildProcessError as errmsg:
            print_error(errmsg)
            sys.exit(1)


def do_run(context, args):
    try:
        project = ProjectDir(path=args.project_dir, config=context.config,
                             cwd=context.cwd,
                             view=args.view)
    except (IsADirectoryError, NotADirectoryError, ViewNotFoundError,
            ChildProcessError) as errmsg:
        print_error(errmsg)
        sys.exit(1)

    try:
        runner = AnsiblePlaybookRunner(
            project, ansible_args=args.ansible_args, bell=args.bell,
            debug=args.debug, accept=args.accept)
    except (NoDefaultViewException, ValueError,
            FileNotFoundError, ChildProcessError) as errmsg:
        print_error(errmsg)
        sys.exit(1)

    if args.eval:
        print(runner.eval())
        sys.exit(0)
    else:
        try:
            sys.exit(runner.execute())
        except (ChildProcessError, ValueError) as errmsg:
            print_error(errmsg)
            sys.exit(1)
