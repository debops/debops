# Copyright (C) 2020-2026 Maciej Delmanowski <drybjed@gmail.com>
# Copyright (C) 2020-2026 DebOps <https://debops.org/>
# SPDX-License-Identifier: GPL-3.0-or-later

import argparse
import os
import sys

# Detect the DebOps version from the Python module. If the version is not
# available, we are in a development environment in which case we use a stub
# version number to avoid errors.
try:
    from ..__version__ import __version__
except ModuleNotFoundError:
    __version__ = "0.0.0"

from . import checklist
from . import project
from . import config
from . import environment
from . import ansible
from . import ssh
from . import print_error
from .arguments import argument_parser as _argument_parser


class Subcommands(object):

    def __init__(self, args=None):
        self.args = args
        self.handler = None

        self.global_parser = _argument_parser(add_help=False)
        self.global_parser.add_argument('-v', '--verbose', action="count",
                                        default=0,
                                        help='increase output verbosity '
                                             '(e.g., -vv is more than -v)')
        self.global_parser.add_argument('--project-dir', type=str,
                                        nargs='?', default=os.getcwd(),
                                        help='path to the project directory')

        parser = _argument_parser(
                description="DebOps CLI",
                usage='''debops <section> [<args>]

Sections:
    project  manage project directories
    exec     run Ansible commands directly against hosts
    run      run Ansible playbook(s) against hosts
    check    run Ansible playbook(s) in check mode
    env      run shell commands in project environment
    config   manage DebOps configuration options
    tofu     manage OpenTofu views, state and inventory

SSH connections:
    ssh      connect to hosts over ssh and manage known_hosts
    scp      copy files to and from hosts over ssh
    sftp     transfer files interactively over ssh

Misc operations:
    checklist  manage operational checklists''')

        parser.add_argument('section', help='Section to run')
        parser.add_argument('--version', action='version',
                            version='%(prog)s {version}'
                                    .format(version=__version__))

        self.section = parser.parse_args(args[1:2]).section
        sections = {
            'ssh': ssh.parse_ssh,
            'scp': ssh.parse_scp,
            'sftp': ssh.parse_sftp,
            'exec': ansible.parse_exec,
            'run': ansible.parse_run,
            'check': ansible.parse_check,
            'env': environment.parse_env,
            'config': config.parse_config,
            'project': project.parse_project,
            'checklist': checklist.parse_checklist,
        }
        if self.section in sections:
            self.handler, self.args = sections[self.section](self, args[2:])
            return
        if not hasattr(self, 'do_' + self.section):
            print_error('unrecognized section: ' + self.section)
            parser.print_help()
            sys.exit(1)
        getattr(self, 'do_' + self.section)()

    def parse_command(self, parser, argv, commands):
        """Select a command before parsing its remaining arguments."""
        self.command = parser.parse_args(argv[:1]).command
        if self.command not in commands:
            print_error('unrecognized command: ' + self.command)
            parser.print_help()
            sys.exit(1)
        return commands[self.command](self, argv[1:])

    def do_tofu(self):
        parser = _argument_parser(
                parents=[self.global_parser], add_help=False,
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
        self.args = parser.parse_args(self.args[2:])
        self._parse_tofu_operation()
        if self.args.help:
            self.args.help_body = self._tofu_help_body(parser)

    def _tofu_help_body(self, parser):
        """The help of the wrapper without the usage synopsis: the
        composed help screen prints the OpenTofu help first, whose
        rewritten usage line stands in for ours."""
        return parser.format_help().split('\n', 1)[1]

    def _parse_tofu_operation(self):
        """Parse the options of the DebOps-level tofu operations: the
        operations which the wrapper does not pass to the 'tofu'
        command carry their own options and their own help screens."""
        if self.args.tofu_args and self.args.tofu_args[0] == '--':
            # The '--' separator the usage line promises between the
            # wrapper options and the operation: a leading one must
            # not turn the DebOps-level operations into raw
            # passthrough
            self.args.tofu_args.pop(0)
        if (not self.args.tofu_args
                or self.args.tofu_args[0] not in ('mkview', 'update',
                                                  'install', 'inventory',
                                                  'plans', 'rekey',
                                                  'cache')):
            return
        if self.args.tofu_args[0] == 'mkview':
            parser = _argument_parser(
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
            self.args = parser.parse_args(self.args.tofu_args[1:],
                                          namespace=self.args)
            return
        if self.args.tofu_args[0] == 'inventory':
            parser = _argument_parser(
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
            self.args = parser.parse_args(self.args.tofu_args[1:],
                                          namespace=self.args)
            return
        if self.args.tofu_args[0] == 'plans':
            parser = _argument_parser(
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
            self.args = parser.parse_args(self.args.tofu_args[1:],
                                          namespace=self.args)
            if self.args.json and self.args.verb != 'show':
                parser.error("'--json' renders a plan: it needs the "
                             "'show' verb")
            if self.args.verb and not self.args.plan_id:
                parser.error("The '{}' verb needs the id of the "
                             'saved plan'.format(self.args.verb))
            return
        if self.args.tofu_args[0] == 'rekey':
            parser = _argument_parser(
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
            self.args = parser.parse_args(self.args.tofu_args[1:],
                                          namespace=self.args)
            return
        if self.args.tofu_args[0] == 'cache':
            parser = _argument_parser(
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
            self.args = parser.parse_args(self.args.tofu_args[1:],
                                          namespace=self.args)
            if self.args.reset and (self.args.project
                                    or self.args.plugins):
                parser.error("'--reset' cleans the whole cache root: "
                             "it does not combine with '--project' "
                             "or '--plugins'")
            if self.args.project and self.args.plugins:
                parser.error("'--project' and '--plugins' are separate "
                             'scopes: choose one')
            if ((self.args.project or self.args.plugins or self.args.reset)
                    and not self.args.clean):
                parser.error("'--project', '--plugins' and '--reset' are "
                             "scopes of '--clean': give both options")
            return
        if self.args.tofu_args[0] == 'update':
            parser = _argument_parser(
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
            parser = _argument_parser(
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
        self.args = parser.parse_args(self.args.tofu_args[1:],
                                      namespace=self.args)
