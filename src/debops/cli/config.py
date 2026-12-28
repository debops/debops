# Copyright (C) 2026 Maciej Delmanowski <drybjed@gmail.com>
# Copyright (C) 2026 DebOps <https://debops.org/>
# SPDX-License-Identifier: GPL-3.0-or-later

"""Argument parsing and handlers for debops config."""

import logging
import os
import sys

from xdg.BaseDirectory import xdg_config_home

from ..core.config import shadowing_file
from ..core.exceptions import OptionNotFoundError, OptionRefused, ViewNotFoundError
from ..core.projectdir import ProjectDir
from ..core.utils import unexpanduser
from . import print_error
from .arguments import argument_parser

logger = logging.getLogger(__name__)


def parse_config(cli, argv):
    parser = argument_parser(
            description='manage DebOps configuration state',
            usage='''debops config <command> [<args>]

Commands:
    check   check the configuration for errors
    get     return value of a specific configuration option
    list    list configuration files parsed by DebOps
    set     set or remove a configuration option''')
    parser.add_argument('command', help='config command to run')
    return cli.parse_command(parser, argv, {
        'list': parse_config_list,
        'get': parse_config_get,
        'set': parse_config_set,
        'check': parse_config_check,
    })


def parse_config_list(cli, argv):
    parser = argument_parser(
            usage='debops config list [<args>] <project_dir>',
            description='list configuration files parsed by DebOps')
    parser.add_argument('-v', '--verbose', action="count",
                        help='increase output verbosity '
                             '(e.g., -vv is more than -v)')
    parser.add_argument('project_dir', type=str, nargs='?',
                        default=os.getcwd(),
                        help='path to the project directory')
    args = parser.parse_args(argv)
    return do_config_list, args


def parse_config_get(cli, argv):
    parser = argument_parser(
            parents=[cli.global_parser],
            usage='debops config get [<args>] [--] <key>',
            description='return value of specific DebOps option',
            epilog="The keys are processed left to right: each key "
                   "adds its subtree to the rendered document, a "
                   "key prefixed with '!' removes its subtree from "
                   "it. Several keys render as one document, with "
                   "every subtree nested under its full path from "
                   "the root of the configuration tree; for "
                   "example: debops config get views "
                   "'!views.system' renders the 'views' subtree "
                   "without the 'system' view. Quote the negated "
                   "key: the interactive shells expand an unquoted "
                   "exclamation mark as history substitution.")
    parser.add_argument('-f', '--format', type=str, nargs='?',
                        choices=['json', 'toml', 'unix', 'yaml'],
                        default=None,
                        help="output format (default: from the "
                             "'config.default_output' option, 'yaml')")
    parser.add_argument('-k', '--keys', default=False,
                        help='list configuration keys '
                             'at the specified level',
                        action='store_true')
    parser.add_argument('-r', '--root', default=False,
                        help='print the option nested under its '
                             'full path in the configuration tree',
                        action='store_true')
    parser.add_argument('--show-origin', default=False,
                        help='show the source which last set each '
                             'option',
                        action='store_true')
    parser.add_argument('--show-scope', default=False,
                        help='show the configuration layer which '
                             'last set each option',
                        action='store_true')
    parser.add_argument('--raw', default=False,
                        help="render the configuration as written, "
                             "with the '*' wildcard keys unexpanded",
                        action='store_true')
    parser.add_argument('key', type=str,
                        nargs='*',
                        help="name of the configuration option; a "
                             "key prefixed with '!' removes its "
                             'subtree from the rendered document')
    args = parser.parse_args(argv)
    return do_config_get, args


def parse_config_set(cli, argv):
    parser = argument_parser(
            parents=[cli.global_parser],
            usage='debops config set [<args>] [--] <key> '
                  '[<values>...]',
            description='set or remove a DebOps configuration '
                        'option in the configuration files')
    parser.add_argument('-u', '--user', default=False,
                        help='set the option in the user '
                             'configuration instead of the project '
                             'configuration',
                        action='store_true')
    parser.add_argument('-d', '--delete', default=False,
                        help='remove the option from the '
                             'configuration file; with values, '
                             'remove the values from a list option',
                        action='store_true')
    parser.add_argument('-t', '--type', default=None,
                        choices=['bool', 'list', 'str', 'int',
                                 'dict'],
                        help='the type of the option: with no '
                             'values, the option is created with '
                             "the empty value of the type "
                             "('bool' options need a value)")
    parser.add_argument('key', type=str,
                        help='path of the configuration option')
    parser.add_argument('values', type=str, nargs='*',
                        help='the values of the option: multiple '
                             'values are appended to a list '
                             'option')
    args = parser.parse_args(argv)
    return do_config_set, args


def parse_config_check(cli, argv):
    parser = argument_parser(
            parents=[cli.global_parser],
            usage='debops config check [<args>]',
            description='check the DebOps configuration for errors')
    parser.add_argument('--strict', default=False,
                        help='report unknown configuration options '
                             'as errors',
                        action='store_true')
    args = parser.parse_args(argv)
    return do_config_check, args


def do_config_list(context, args):
    try:
        project = ProjectDir(path=args.project_dir, config=context.config,
                             cwd=context.cwd)
    except (IsADirectoryError, NotADirectoryError) as errmsg:
        # This is not a project directory, so no project-dependent
        # configuration is included
        pass
    except ViewNotFoundError as errmsg:
        print_error(errmsg)
        sys.exit(1)

    for line in context.config.config_list():
        print(line)


def do_config_get(context, args):
    try:
        project = ProjectDir(path=args.project_dir, config=context.config,
                             cwd=context.cwd)
    except (IsADirectoryError, NotADirectoryError) as errmsg:
        # This is not a project directory, so no project-dependent
        # configuration is included
        pass
    except ViewNotFoundError as errmsg:
        print_error(errmsg)
        sys.exit(1)

    if args.key:
        if len(args.key) > 1 or any(name.startswith('!')
                                    for name in args.key):
            def report_absent(errmsg):
                # An undefined option is reported as an empty JSON
                # object and a non-zero exit code; the other
                # formats name the option -- a silent exit would
                # hide a mistyped key or an option consumed as one
                if args.format == 'json':
                    print('{}')
                else:
                    print_error(errmsg)
                sys.exit(1)

            try:
                output = context.config.config_get_tree(
                    args.key, format=args.format, keys=args.keys,
                    root=args.root, show_origin=args.show_origin,
                    show_scope=args.show_scope, raw=args.raw)
            except OptionNotFoundError as errmsg:
                report_absent(errmsg)
            except ValueError as errmsg:
                print_error(errmsg)
                sys.exit(1)
            if output is not None:
                print(output)
        else:
            def report_absent():
                if args.format == 'json':
                    print('{}')
                else:
                    print_error(
                        "The option '{}' is not defined in the "
                        'configuration'.format(args.key[0]))
                sys.exit(1)

            try:
                output = context.config.config_get(
                    args.key[0], format=args.format, keys=args.keys,
                    root=args.root, show_origin=args.show_origin,
                    show_scope=args.show_scope, raw=args.raw)
            except OptionNotFoundError:
                report_absent()
            except ValueError as errmsg:
                print_error(errmsg)
                sys.exit(1)
            if output is not None:
                print(output)
    else:
        try:
            output = context.config.config_get(
                '.', format=args.format, keys=args.keys,
                root=args.root, show_origin=args.show_origin,
                show_scope=args.show_scope, raw=args.raw)
        except ValueError as errmsg:
            print_error(errmsg)
            sys.exit(1)
        if output is not None:
            print(output)


def do_config_set(context, args):
    directory = None
    if not args.user:
        try:
            project = ProjectDir(path=args.project_dir,
                                 config=context.config,
                                 cwd=context.cwd)
            directory = os.path.join(project.path, '.debops',
                                     'conf.d')
        except (IsADirectoryError, NotADirectoryError):
            # Outside of a project directory, the options are set
            # in the user configuration
            directory = None
        except ViewNotFoundError as errmsg:
            print_error(errmsg)
            sys.exit(1)
    if directory is None:
        directory = os.path.join(xdg_config_home, 'debops', 'conf.d')

    try:
        option_file = context.config.option_file(directory)
        action = context.config.write_option(
            option_file, args.key, values=args.values,
            delete=args.delete, option_type=args.type)
    except OptionRefused:
        # The refusal is reported through the log
        sys.exit(1)
    except (ValueError, OSError) as errmsg:
        print_error(errmsg)
        sys.exit(1)

    if action == 'set':
        logger.info("Set '%s' to '%s' in %s", args.key,
                    ' '.join(args.values), option_file,
                    extra={'allow': ['stderr', 'syslog']})
    elif action == 'create':
        logger.info("Created the '%s' option in %s", args.key,
                    option_file,
                    extra={'allow': ['stderr', 'syslog']})
    elif action == 'append':
        logger.info("Added the values to the '%s' list in %s",
                    args.key, option_file,
                    extra={'allow': ['stderr', 'syslog']})

    shadow = shadowing_file(option_file, args.key)
    if shadow:
        shadow_path, shadow_value = shadow
        logger.warning(
            "The value of '%s' set in '%s' is shadowed by '%s', "
            'which loads after it: its value %r wins', args.key,
            unexpanduser(option_file), unexpanduser(shadow_path),
            shadow_value,
            extra={'allow': ['stderr', 'syslog']})


def do_config_check(context, args):
    try:
        ProjectDir(path=args.project_dir, config=context.config,
                   cwd=context.cwd)
    except (IsADirectoryError, NotADirectoryError):
        # The configuration is checked without the project's files
        # when there is no project directory to work on
        pass
    except ViewNotFoundError as errmsg:
        print_error(errmsg)
        sys.exit(1)

    failures = [violation for violation in context.config._violations
                if violation['dropped']]
    if args.strict:
        failures += [violation for violation in context.config._violations
                     if not violation['dropped']]
    if failures:
        sys.exit(1)
    logger.notice('The DebOps configuration is valid',
                  extra={'allow': ['stderr', 'syslog']})
