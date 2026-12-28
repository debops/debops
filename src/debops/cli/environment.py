# Copyright (C) 2026 Maciej Delmanowski <drybjed@gmail.com>
# Copyright (C) 2026 DebOps <https://debops.org/>
# SPDX-License-Identifier: GPL-3.0-or-later

"""Argument parsing and handlers for debops env."""

import argparse
import sys

from ..core.envrunner import EnvRunner
from ..core.exceptions import NoDefaultViewException, ViewNotFoundError
from ..core.projectdir import ProjectDir
from . import print_error
from .arguments import argument_parser


def parse_env(cli, argv):
    parser = argument_parser(
            parents=[cli.global_parser],
            usage='debops env [<args>] [command_args]',
            description='run shell commands in project environment')
    parser.add_argument('-V', '--view', type=str,
                        help='select the infrastructure view '
                             'to use for the command')
    parser.add_argument('--scope', type=str, nargs='?',
                        choices=['full', 'local'],
                        default='local',
                        help='specify which environment '
                             'variables to show (default: %(default)s)')
    parser.add_argument('command_args', type=str, nargs=argparse.REMAINDER,
                        help='command and arguments to execute')
    args = parser.parse_args(argv)
    return do_env, args


def do_env(context, args):
    try:
        project = ProjectDir(path=args.project_dir, config=context.config,
                             cwd=context.cwd,
                             view=args.view)
    except (IsADirectoryError, NotADirectoryError,
            ViewNotFoundError) as errmsg:
        print_error(errmsg)
        sys.exit(1)

    try:
        runner = EnvRunner(project, command_args=args.command_args)
    except (NoDefaultViewException, ValueError,
            FileNotFoundError) as errmsg:
        print_error(errmsg)
        sys.exit(1)

    if args.command_args:
        try:
            sys.exit(runner.execute())
        except ChildProcessError as errmsg:
            print_error(errmsg)
            sys.exit(1)
    else:
        for line in runner.show_env(scope=args.scope):
            print(line)
        sys.exit(0)
