# Copyright (C) 2020-2026 Maciej Delmanowski <drybjed@gmail.com>
# Copyright (C) 2020-2026 DebOps <https://debops.org/>
# SPDX-License-Identifier: GPL-3.0-or-later

import os
import sys

# Detect the DebOps version from the Python module. If the version is not
# available, we are in a development environment in which case we use a stub
# version number to avoid errors.
try:
    from ..__version__ import __version__
except ModuleNotFoundError:
    __version__ = "0.0.0"

from . import ansible, checklist, config, environment, print_error, project, ssh, tofu
from .arguments import argument_parser


class Subcommands:
    """Parse a command line and select its handler without running it."""

    def __init__(self, args=None):
        self.global_parser = argument_parser(add_help=False)
        self.global_parser.add_argument('-v', '--verbose', action="count",
                                        default=0,
                                        help='increase output verbosity '
                                             '(e.g., -vv is more than -v)')
        self.global_parser.add_argument('--project-dir', type=str,
                                        nargs='?', default=os.getcwd(),
                                        help='path to the project directory')

        parser = argument_parser(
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
            'project': project.parse_project,
            'exec': ansible.parse_exec,
            'run': ansible.parse_run,
            'check': ansible.parse_check,
            'env': environment.parse_env,
            'config': config.parse_config,
            'tofu': tofu.parse_tofu,
            'ssh': ssh.parse_ssh,
            'scp': ssh.parse_scp,
            'sftp': ssh.parse_sftp,
            'checklist': checklist.parse_checklist,
        }
        if self.section not in sections:
            print_error('unrecognized section: ' + self.section)
            parser.print_help()
            sys.exit(1)
        self.handler, self.args = sections[self.section](self, args[2:])

    def parse_command(self, parser, argv, commands):
        """Select a command before parsing its remaining arguments."""
        self.command = parser.parse_args(argv[:1]).command
        if self.command not in commands:
            print_error('unrecognized command: ' + self.command)
            parser.print_help()
            sys.exit(1)
        return commands[self.command](self, argv[1:])
