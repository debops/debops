# Copyright (C) 2026 Maciej Delmanowski <drybjed@gmail.com>
# Copyright (C) 2026 DebOps <https://debops.org/>
# SPDX-License-Identifier: GPL-3.0-or-later

"""Argument parsing and handlers for debops ssh, scp, sftp."""

import logging
import os
import shlex
import sys

from ..core import ssh
from ..core.exceptions import ViewNotFoundError
from ..core.projectdir import ProjectDir
from ..core.ssh import (
    SCP_OPTIONS_WITH_VALUE,
    SFTP_OPTIONS_WITH_VALUE,
    SSH_OPTIONS_WITH_VALUE,
    split_options_operands,
    value_options_of,
)
from . import print_error
from .arguments import argument_parser

logger = logging.getLogger(__name__)


def parse_ssh(cli, argv):
    # The first token selects the subcommand; anything else -- an
    # option or a host name -- belongs to the connect invocation,
    # whose parser reports its own errors
    token = argv[0] if argv else ''
    if token in ('rescan', 'config'):
        cli.command = token
        if token == 'rescan':
            return parse_ssh_rescan(cli, argv[1:])
        return parse_ssh_config(cli, argv[1:])
    elif token in ('-h', '--help') or not token:
        # The help of the section: the commands and the full option
        # list of the connect invocation, rendered from the connect
        # parser itself
        print("""debops ssh <command|host> [<args>]

Commands:
    rescan  refresh the known_hosts entries of hosts
    config  print or write the SSH client configuration

Connection of a host:""")
        _ssh_connect_parser(cli).print_help()
        sys.exit(0 if token else 2)
    else:
        cli.command = 'connect'
        return parse_ssh_connect(cli, argv)


def _ssh_connect_parser(cli):
    parser = argument_parser(
            parents=[cli.global_parser],
            usage='debops ssh [<args>] <host> [-- <ssh_args>]',
            description='connect to a host over ssh, using the '
                        'connection parameters of the Ansible '
                        'inventory')
    parser.add_argument('-V', '--view', type=str,
                        help='select the infrastructure view')
    parser.add_argument('-u', '--user', type=str, metavar='NAME',
                        help='connect as this user instead of the '
                             'inventory value')
    parser.add_argument('-p', '--port', type=str, metavar='PORT',
                        help='connect to this port instead of the '
                             'inventory value')
    parser.add_argument('-i', '--identity', type=str, metavar='KEY',
                        help='use this private key instead of the '
                             'inventory value')
    parser.add_argument('--accept', default=False,
                        help='accept unseen ssh host keys on first '
                             'contact for this session',
                        action='store_true')
    parser.add_argument('--eval', default=False,
                        help='print the ssh command and exit',
                        action='store_true')
    # The destination and the remote command are split out of the
    # argument list by the getopt-style walk in 'parse_ssh_connect'
    return parser


def parse_ssh_connect(cli, argv):
    parser = _ssh_connect_parser(cli)
    tokens = argv
    marker = tokens.index('--') if '--' in tokens else len(tokens)
    handoff = tokens[marker + 1:] if marker < len(tokens) else None
    value_options, long_value_options = value_options_of(
        parser, passthrough=SSH_OPTIONS_WITH_VALUE)
    try:
        options, operands, tail = split_options_operands(
            tokens[:marker], value_options, long_value_options)
    except ValueError as error:
        parser.error(str(error))
    destination = operands[0] if operands else None
    args, extras = parser.parse_known_args(options)
    if destination is None and handoff is None:
        parser.error('the following arguments are required: '
                     'destination')
    args.handoff = handoff if destination is None else None
    args.host = destination
    args.ssh_args = tail + (handoff or [])
    args.ssh_extra_args = extras
    return do_ssh_connect, args


def parse_ssh_rescan(cli, argv):
    parser = argument_parser(
            parents=[cli.global_parser],
            usage='debops ssh rescan [<args>] <pattern> [<pattern>...]',
            description='refresh the known_hosts entries of the '
                        'hosts matching the Ansible inventory '
                        'patterns: remove the stale entries and '
                        'scan the current host keys')
    parser.add_argument('-V', '--view', type=str,
                        help='select the infrastructure view')
    parser.add_argument('--remove', default=False,
                        help='only remove the stale entries',
                        action='store_true')
    parser.add_argument('--scan', default=False,
                        help='only scan and add the current host '
                             'keys',
                        action='store_true')
    parser.add_argument('--eval', default=False,
                        help='print the actions and exit',
                        action='store_true')
    parser.add_argument('-f', '--known-hosts-file', type=str,
                        metavar='FILE',
                        help='known_hosts file to operate on '
                             '(default: the store of the active '
                             'mode)')
    parser.add_argument('-T', '--timeout', type=int, default=10,
                        metavar='SECONDS',
                        help='timeout of each key scan (default: '
                             '10)')
    group = parser.add_mutually_exclusive_group()
    group.add_argument('--dns', dest='dns_mode', action='store_const',
                       const='dns', default=None,
                       help='verify the scanned host keys against '
                            'the SSHFP records of the DNS; '
                            'DNSSEC-validated records are stored '
                            'automatically, unsigned matches follow '
                            'the ssh.rescan.'
                            'trust_unsigned_records option')
    group.add_argument('--no-dns', dest='dns_mode',
                       action='store_const', const='no-dns',
                       help='do not check the SSH host keys against '
                            'DNS')
    group.add_argument('--dns-verify', dest='dns_mode',
                       action='store_const', const='dns-verify',
                       help='store keys automatically only when a '
                            'DNSSEC-validating resolver '
                            'authenticated the SSHFP records')
    # Without one of the options the mode comes from the
    # 'ssh.rescan.resolver_mode' option of the configuration
    confirm_group = parser.add_mutually_exclusive_group()
    confirm_group.add_argument('-c', '--confirm', dest='confirm',
                               default=None, action='store_true',
                               help='show the scanned fingerprints '
                                    'and ask for each host before '
                                    'storing them; without the '
                                    'option the prompting follows '
                                    'the ssh.rescan.confirm option '
                                    'of the configuration')
    confirm_group.add_argument('--no-confirm', dest='confirm',
                               default=None, action='store_false',
                               help='do not ask for the scanned '
                                    'fingerprints before storing '
                                    'them')
    parser.add_argument('hosts', nargs='+', metavar='pattern',
                        help='hosts, groups or the other Ansible '
                             'inventory patterns to refresh the '
                             'known_hosts entries of')
    args = parser.parse_args(argv)
    return do_ssh_rescan, args


def parse_ssh_config(cli, argv):
    parser = argument_parser(
            parents=[cli.global_parser],
            usage='debops ssh config [<args>]',
            description='print or write the SSH client configuration '
                        'of the active known_hosts mode')
    parser.add_argument('-V', '--view', type=str,
                        help='select the infrastructure view')
    parser.add_argument('--write', default=False,
                        help='write the managed block into the '
                             '~/.ssh/config file',
                        action='store_true')
    args = parser.parse_args(argv)
    return do_ssh_config, args


def parse_scp(cli, argv):
    parser = argument_parser(
            parents=[cli.global_parser],
            usage='debops scp [<args>] [<scp options>] <source> '
                  '<destination>',
            description='copy files to and from hosts over ssh, '
                        'using the connection parameters of the '
                        'Ansible inventory',
            epilog='Note: the composed ssh options apply to both '
                   'connections. Operands whose inventory entries '
                   'define different jump hosts or other connection '
                   'options will not both work; use the '
                   '\'~/.ssh/config\' file for them.')
    parser.add_argument('-V', '--view', type=str,
                        help='select the infrastructure view')
    parser.add_argument('-i', '--identity', type=str, metavar='KEY',
                        help='use this private key for both sides')
    parser.add_argument('--accept', default=False,
                        help='accept unseen ssh host keys on first '
                             'contact for this invocation',
                        action='store_true')
    parser.add_argument('--eval', default=False,
                        help='print the scp command and exit',
                        action='store_true')
    # The source and the destination operands are split out of the
    # argument list by the getopt-style walk in 'parse_scp'; the
    # tokens after the '--' marker are the operands as well, the
    # way scp ends its option parsing there
    # The scp options which DebOps does not interpret are gathered
    # as unrecognized arguments and passed to scp unchanged
    tokens = argv
    marker = tokens.index('--') if '--' in tokens else len(tokens)
    value_options, long_value_options = value_options_of(
        parser, passthrough=SCP_OPTIONS_WITH_VALUE)
    try:
        options, operands, _ = split_options_operands(
            tokens[:marker], value_options, long_value_options,
            stop_at_operand=False)
    except ValueError as error:
        parser.error(str(error))
    operands.extend(tokens[marker + 1:])
    args, extras = parser.parse_known_args(options)
    if len(operands) < 2:
        parser.error('at least two operands are required: one or '
                     'more sources and a destination')
    args.sources = operands[:-1]
    args.destination = operands[-1]
    args.scp_extra_args = extras
    return do_scp, args


def parse_sftp(cli, argv):
    parser = argument_parser(
            parents=[cli.global_parser],
            usage='debops sftp [<args>] [<sftp options>] '
                  '<[user@]host[:path]>',
            description='run an interactive file transfer session '
                        'over ssh, using the connection parameters '
                        'of the Ansible inventory')
    parser.add_argument('-V', '--view', type=str,
                        help='select the infrastructure view')
    parser.add_argument('-i', '--identity', type=str, metavar='KEY',
                        help='use this private key for the session')
    parser.add_argument('--accept', default=False,
                        help='accept unseen ssh host keys on first '
                             'contact for this session',
                        action='store_true')
    parser.add_argument('--eval', default=False,
                        help='print the sftp command and exit',
                        action='store_true')
    # The destination is split out of the argument list by the
    # getopt-style walk in 'parse_sftp'
    # The sftp options which DebOps does not interpret are split
    # into the ones before the destination and the ones after it,
    # and passed to sftp in their places
    tokens = argv
    marker = tokens.index('--') if '--' in tokens else len(tokens)
    handoff = tokens[marker + 1:] if marker < len(tokens) else None
    value_options, long_value_options = value_options_of(
        parser, passthrough=SFTP_OPTIONS_WITH_VALUE)
    try:
        options, operands, tail = split_options_operands(
            tokens[:marker], value_options, long_value_options)
    except ValueError as error:
        parser.error(str(error))
    destination = operands[0] if operands else None
    args, extras = parser.parse_known_args(options)
    if destination is None and handoff is None:
        parser.error('the following arguments are required: '
                     'destination')
    args.handoff = handoff if destination is None else None
    args.destination = destination
    args.sftp_head_args = extras
    args.sftp_tail_args = tail + (handoff or [])
    return do_sftp, args


def do_scp(context, args):
    try:
        project = ProjectDir(path=args.project_dir, config=context.config,
                             cwd=context.cwd, view=args.view)
    except (IsADirectoryError, NotADirectoryError,
            ViewNotFoundError) as errmsg:
        print_error(errmsg)
        sys.exit(1)

    if not args.sources or args.destination is None:
        print_error('At least two operands are required: one or '
                    'more sources and a destination; see '
                    '\'debops scp --help\'')
        sys.exit(2)

    try:
        command = ssh.build_scp_command(
            project, args.sources, args.destination,
            identity=args.identity, accept=args.accept,
            scp_args=args.scp_extra_args)
    except (ValueError, ChildProcessError) as errmsg:
        print_error(errmsg)
        sys.exit(1)

    if args.eval:
        print(shlex.join(command))
        sys.exit(0)

    logger.debug('Copying "' + '", "'.join(args.sources) + '" to "'
                 + args.destination + '"',
                 extra={'allow': 'stderr'})
    try:
        os.execvp(command[0], command)
    except (FileNotFoundError, PermissionError) as errmsg:
        print_error(errmsg)
        sys.exit(1)


def do_sftp(context, args):
    try:
        project = ProjectDir(path=args.project_dir, config=context.config,
                             cwd=context.cwd, view=args.view)
    except (IsADirectoryError, NotADirectoryError,
            ViewNotFoundError) as errmsg:
        print_error(errmsg)
        sys.exit(1)

    if args.handoff is not None:
        try:
            command = ssh.build_handoff_command(
                project, 'sftp', args.handoff,
                identity=args.identity, accept=args.accept,
                passthrough=args.sftp_head_args)
        except (ValueError, ChildProcessError) as errmsg:
            print_error(errmsg)
            sys.exit(1)
    else:
        try:
            command = ssh.build_sftp_command(
                project, args.destination,
                identity=args.identity, accept=args.accept,
                sftp_args=args.sftp_tail_args,
                sftp_head_args=args.sftp_head_args)
        except (ValueError, ChildProcessError) as errmsg:
            print_error(errmsg)
            sys.exit(1)

    if args.eval:
        print(shlex.join(command))
        sys.exit(0)

    if args.handoff is None:
        logger.debug('Starting the sftp session with "'
                     + args.destination + '"',
                     extra={'allow': 'stderr'})
    try:
        os.execvp(command[0], command)
    except (FileNotFoundError, PermissionError) as errmsg:
        print_error(errmsg)
        sys.exit(1)


def do_ssh_connect(context, args):
    try:
        project = ProjectDir(path=args.project_dir, config=context.config,
                             cwd=context.cwd, view=args.view)
    except (IsADirectoryError, NotADirectoryError,
            ViewNotFoundError) as errmsg:
        print_error(errmsg)
        sys.exit(1)

    if args.handoff is not None:
        try:
            command = ssh.build_handoff_command(
                project, 'ssh', args.handoff,
                identity=args.identity, accept=args.accept,
                passthrough=args.ssh_extra_args,
                user=args.user, port=args.port)
        except (ValueError, ChildProcessError) as errmsg:
            print_error(errmsg)
            sys.exit(1)
    else:
        user, host, port = ssh.split_destination(args.host)
        user = user or args.user
        port = port or args.port

        try:
            parameters = ssh.resolve_destination(project, host)
        except (ValueError, ChildProcessError) as errmsg:
            print_error(errmsg)
            sys.exit(1)

        try:
            command = ssh.build_ssh_command(
                project, host, parameters,
                user=user, port=port, identity=args.identity,
                accept=args.accept, ssh_args=args.ssh_args,
                options=args.ssh_extra_args)
        except ValueError as errmsg:
            print_error(errmsg)
            sys.exit(1)

    if args.eval:
        print(shlex.join(command))
        sys.exit(0)

    if args.handoff is None:
        logger.debug('Connecting to the host "' + host + '"',
                     extra={'allow': 'stderr'})
    try:
        os.execvp(command[0], command)
    except (FileNotFoundError, PermissionError) as errmsg:
        print_error(errmsg)
        sys.exit(1)


def do_ssh_rescan(context, args):
    try:
        project = ProjectDir(path=args.project_dir, config=context.config,
                             cwd=context.cwd, view=args.view)
    except (IsADirectoryError, NotADirectoryError,
            ViewNotFoundError) as errmsg:
        print_error(errmsg)
        sys.exit(1)

    # The defaults of the DNS mode and the confirmation come from
    # the configuration; the options of the command line override
    # them
    rescan_config = project.config.raw.get('ssh', {}).get(
        'rescan', {})
    dns_mode = args.dns_mode or rescan_config.get('resolver_mode',
                                                  'dns')
    if dns_mode not in ('dns', 'no-dns', 'dns-verify'):
        print_error('The ssh.rescan.resolver_mode option of the '
                    'configuration carries an unknown DNS '
                    'verification mode: ' + str(dns_mode))
        sys.exit(1)
    confirm = args.confirm
    if confirm is None:
        confirm = rescan_config.get('confirm', False)

    phases = ('remove', 'scan')
    if args.remove and not args.scan:
        phases = ('remove',)
    elif args.scan and not args.remove:
        phases = ('scan',)

    try:
        hosts, unmatched, variables = ssh.resolve_patterns(
            project, args.hosts)
    except (ValueError, ChildProcessError) as errmsg:
        print_error(errmsg)
        sys.exit(1)
    for pattern in unmatched:
        logger.notice('The pattern "' + pattern + '" matched no '
                      'hosts', extra={'allow': 'stderr'})
    if not hosts:
        print_error('No hosts matched the given patterns: '
                    + ' '.join(args.hosts))
        sys.exit(1)

    # A scan of a few hosts is fast enough for interactive
    # operation; the estimate is only shown when the worst case
    # takes three minutes or longer.
    # A reachable host scans in about two seconds including the
    # startup of the command; hosts which do not respond wait for
    # the full key scan timeout, so the real time can be longer.
    estimate = len(hosts) * 2
    if estimate >= 180:
        if estimate >= 3600:
            estimate_text = '{:.1f} hours'.format(estimate / 3600.0)
        else:
            estimate_text = '{} minutes'.format(estimate // 60)
        print('Scanning {} hosts, estimated time: {} (hosts which '
              'do not respond take longer).'.format(len(hosts),
                                                    estimate_text))

    if args.eval:
        if args.known_hosts_file:
            store = args.known_hosts_file
        else:
            try:
                store, _ = ssh.require_store(project)
            except ValueError as errmsg:
                print_error(errmsg)
                sys.exit(1)
        for host in hosts:
            # The variables of the pattern expansion resolve the
            # host without a second invocation; a host whose
            # resolution fails is reported like a failed scan and
            # the remaining hosts continue
            try:
                parameters = None if host not in variables else \
                    ssh.resolve_host(project, host,
                                     variables=variables[host])
            except (ValueError, ChildProcessError) as errmsg:
                print_error('Cannot refresh the known_hosts entries '
                            'of the host "' + host + '": '
                            + str(errmsg))
                continue
            actions, _ = ssh.rescan_actions(
                project, host, store, phases, args.timeout,
                parameters=parameters)
            for phase, argv in actions:
                print(shlex.join(argv))
        sys.exit(0)

    def confirm_host(host, offered):
        """Show the scanned fingerprints and ask for the host."""
        print('The SSH host keys of "' + host + '" were scanned:')
        for fingerprint, key_type in offered:
            print('  ' + fingerprint + '  ' + key_type)
        try:
            answer = input('  Accept these keys and store them? '
                           '[y=yes, Enter=no, Ctrl-C=abort] ')
        except EOFError:
            # The input ended; without an answer the keys are not
            # stored
            print('  The input ended; the keys were not stored')
            return False
        # Only an explicit affirmative answer stores the keys: a
        # bare Enter, a typo or an unknown word declines, the way
        # a trust prompt should behave -- the keys of a host are
        # worth their two characters
        return answer.strip().lower() in ('y', 'yes')

    try:
        results = ssh.rescan_hosts(
            project, hosts, store=args.known_hosts_file,
            phases=phases, timeout=args.timeout,
            dns_mode=dns_mode, variables=variables,
            confirm=confirm_host if confirm else None)
    except (ValueError, OSError) as errmsg:
        print_error(errmsg)
        sys.exit(1)
    except KeyboardInterrupt:
        print('Rescan aborted; the hosts processed so far keep '
              'their state')
        sys.exit(130)

    failed = [(host, message) for host, ok, message in results
              if not ok]
    for host, message in failed:
        print_error('Cannot refresh the known_hosts entries of the '
                    'host "' + host + '": ' + message)
    sys.exit(1 if failed else 0)


def do_ssh_config(context, args):
    try:
        project = ProjectDir(path=args.project_dir, config=context.config,
                             cwd=context.cwd, view=args.view)
    except (IsADirectoryError, NotADirectoryError,
            ViewNotFoundError) as errmsg:
        print_error(errmsg)
        sys.exit(1)

    if args.write:
        config_path = os.path.expanduser('~/.ssh/config')
        try:
            changed = ssh.write_config_snippet(project, config_path)
        except (OSError, ValueError) as errmsg:
            print_error(errmsg)
            sys.exit(1)
        if changed:
            logger.notice('Wrote the managed debops ssh block into '
                          + config_path,
                          extra={'allow': ['stderr', 'syslog']})
        else:
            logger.notice('The managed debops ssh block in '
                          + config_path + ' is up to date',
                          extra={'allow': ['stderr', 'syslog']})
        sys.exit(0)

    try:
        for line in ssh.render_config_snippet(project):
            print(line)
    except ValueError as errmsg:
        print_error(errmsg)
        sys.exit(1)
