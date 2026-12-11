# Copyright (C) 2026-2027 seven-beep <github@soulintheshell.com>
# Copyright (C) 2017 DebOps <https://debops.org/>
# SPDX-License-Identifier: GPL-3.0-or-later

from __future__ import absolute_import, division, print_function
__metaclass__ = type

import io
import json
import os

from ansible.module_utils.basic import AnsibleModule
from ansible.module_utils.common.text.converters import to_native

DEFAULT_MAX_SCAN_SIZE = 1099511627776  # 1 TiB
DEFAULT_RULES_FILE = "/etc/audit/rules.d/50-privileged.rules"
RULES_FILE_MODE = 0o640
EXCLUDE_MOUNT_OPTIONS = ("noexec", "nosuid")

DOCUMENTATION = r'''
---
module: auditd_privileged_rules
short_description: Find privileged files and generate an audit rule recommendation.
description:
  - Scans eligible mounted filesystems for regular files with setuid or setgid
    permission bits.
  - Writes the recommended rules directly to the target rules.d file (by
    default C(/etc/audit/rules.d/50-privileged.rules)) when its content does
    not exactly match the recommended rules, and reports C(changed=true) in
    that case. The module owns all rules in this file; rules in other files
    are not handled. The file is left untouched when it already matches.
  - Check mode performs the same detection and diff preview but never writes
    the file.
options:
  max_scan_size:
    description:
      - Maximum size, in bytes, of any filesystem scanned during automatic
        filesystem discovery.
      - Set to C(0) to disable the size limit.
    type: int
    default: 1099511627776
    version_added: 1.0.0
  uid_min:
    description:
      - Minimum audit user ID included in the generated rule's C(auid) filter.
    type: int
    default: 1000
    version_added: 1.0.0
  rules_file:
    description:
      - Path of the audit rules.d file managed by this module.
      - The module owns all rules in this file and rewrites it when its active
        rules differ from the recommendation. Other rules.d files are not
        touched.
    type: path
    default: /etc/audit/rules.d/50-privileged.rules
    version_added: 1.0.0
requirements:
  - findmnt
  - find
author:
  - seven-beep (@seven-beep)
'''

RETURN = r'''
changed:
  description: Whether the rules file was written (or would be, in check mode).
  returned: always
  type: bool
  sample: true
scanned_targets:
  description: Directories that were scanned.
  returned: always
  type: list
  elements: path
  sample:
    - /
    - /boot
privileged_paths:
  description:
    - Discovered setuid/setgid regular files, deduplicated and sorted
      lexicographically.
  returned: always
  type: list
  elements: str
  sample:
    - "/usr/bin/sudo"
    - "/usr/bin/passwd"
skipped_paths:
  description:
    - Privileged files that cannot appear in an audit rule because their
      names are not valid UTF-8 or contain control characters such as
      newlines.
  returned: always
  type: list
  elements: str
  sample:
    - "\\udcff\\udc9f/suid"
    - "/opt/bad\nname"
filesystem_count:
  description: Number of filesystems discovered.
  returned: always
  type: int
  sample: 3
file_count:
  description: Number of privileged files found.
  returned: always
  type: int
  sample: 12
rules_file:
  description: Path of the managed rules file.
  returned: always
  type: path
  sample: /etc/audit/rules.d/50-privileged.rules
rules_file_exists:
  description: Whether the rules file existed before this run.
  returned: always
  type: bool
  sample: false
added_rules:
  description: Recommended rules absent from the rules file.
  returned: always
  type: list
  elements: str
  sample:
    - "-a always,exit -F path=/usr/bin/passwd -F perm=x -F auid>=1000 -F auid!=unset -k privileged"
removed_rules:
  description: Rules present in the rules file but not recommended.
  returned: always
  type: list
  elements: str
  sample:
    - "-a always,exit -F path=/usr/bin/old-binary -F perm=x -F auid>=1000 -F auid!=unset -k privileged"
'''


def nodev_filesystem_types():
    """Return filesystem types marked nodev in /proc/filesystems."""
    result = set()
    with io.open("/proc/filesystems", "r", encoding="utf-8") as proc_fs:
        for line in proc_fs:
            fields = line.split()
            if len(fields) == 2 and fields[0] == "nodev":
                result.add(fields[1])
    return result


def mount_option_set(raw_options):
    """Return mount options as a set, tolerating str or list input."""
    if isinstance(raw_options, list):
        return set(raw_options)
    return set(str(raw_options or "").split(","))


def discover_filesystems(module, exclude_mount_options):
    command = [
        "findmnt",
        "--noheadings",
        "--kernel",
        "--json",
        "--df",
        "--bytes",
        "--output",
        "fstype,size,target,options",
    ]
    rc, stdout, stderr = module.run_command(command, check_rc=True)

    filesystems = json.loads(stdout).get("filesystems", [])

    nodev_types = nodev_filesystem_types()
    eligible = []

    for fs in filesystems:
        options = mount_option_set(fs.get("options", ""))
        if fs.get("fstype") in nodev_types:
            continue
        if options.intersection(exclude_mount_options):
            continue
        eligible.append(fs)

    return eligible


def find_privileged_files(module, targets):
    """Return setuid/setgid regular files below any of targets.

    All targets are passed to a single find invocation. NUL delimiters keep
    spaces in paths intact. find exits 1 when some entries could not be
    traversed (for example permission denied) while still reporting
    everything it did find; that case is tolerated and surfaced as a
    warning instead of aborting the scan. Paths that are not valid UTF-8
    or contain control characters are skipped because they cannot appear
    in an audit rule.
    """
    command = [
        "find",
    ]
    command.extend(targets)
    command.extend(
        [
            "-xdev",
            "-perm",
            "/6000",
            "-type",
            "f",
            "-print0",
        ]
    )
    rc, stdout, stderr = module.run_command(command, check_rc=False)

    if rc not in (0, 1):
        module.fail_json(
            msg="find command failed on {}".format(
                ", ".join(str(t) for t in targets)
            ),
            command=command,
            rc=rc,
            stdout=stdout,
            stderr=stderr,
        )

    if rc == 1 and stderr:
        module.warn("find reported errors: {}".format(stderr.strip()))

    paths = []
    skipped = []
    for raw in stdout.split("\0"):
        if not raw:
            continue
        if any("\ud800" <= char <= "\udfff" for char in raw):
            skipped.append(raw)
            continue
        if any(ord(char) < 32 or ord(char) == 127 for char in raw):
            skipped.append(raw)
            continue
        paths.append(raw)
    return paths, skipped


def render_rule_lines(paths, uid_min):
    """Render one canonical auditctl rule line per privileged path.

    Canonical format:
      -a always,exit -F path=... -F perm=x -F auid>=N -F auid!=unset -k privileged
    """
    lines = []
    for path in paths:
        parts = [
            "-a", "always,exit",
            "-F", "path={}".format(path),
            "-F", "perm=x",
            "-F", "auid>={}".format(uid_min),
            "-F", "auid!=unset",
            "-k", "privileged",
        ]
        lines.append(" ".join(parts))
    return lines


def read_existing_rule_lines(rules_file):
    """Return the active (non-comment, non-empty) lines of the rules file.

    A missing file counts as an empty rule set.
    """
    if not os.path.exists(rules_file):
        return []

    lines = []
    with io.open(rules_file, "r", encoding="utf-8", errors="replace") as handle:
        for line in handle:
            stripped = line.strip()
            if stripped and not stripped.startswith("#"):
                lines.append(stripped)
    return lines


def read_file_content(rules_file):
    """Return the raw content of the rules file, or None if it does not exist."""
    if not os.path.exists(rules_file):
        return None
    with io.open(rules_file, "r", encoding="utf-8", errors="replace") as handle:
        return handle.read()


def render_rule_file_content(rule_lines):
    """Build the full content of the managed rules file."""
    header = [
        "# This file is managed by the auditd_privileged_rules module.",
        "# Manual changes will be overwritten.",
        "",
    ]
    return "\n".join(header + rule_lines) + "\n"


def write_rule_file(module, rules_file, content):
    """Write the rules file atomically via AnsibleModule.atomic_move.

    atomic_move preserves the mode of an existing destination but applies
    the current umask to a new one, so the canonical 0640 is enforced after
    the move when the file is being created here.
    """
    directory = os.path.dirname(rules_file) or "."
    if not os.path.isdir(directory):
        module.fail_json(
            msg="Rules directory does not exist: {}".format(directory)
        )
    tmp_path = os.path.join(
        directory, ".auditd_privileged_rules.{}.tmp".format(os.getpid())
    )
    existed = os.path.lexists(rules_file)
    try:
        with io.open(tmp_path, "w", encoding="utf-8") as handle:
            handle.write(content)
    except OSError as exc:
        raise OSError(
            "Cannot write to the directory of {}: {}".format(rules_file, exc)
        )
    module.atomic_move(tmp_path, rules_file)
    if not existed:
        module.set_mode_if_different(rules_file, RULES_FILE_MODE, False)


def detect_changes(rule_lines, existing_lines):
    """Return (added, removed) comparing recommended rules to the file.

    Reporting only: the actual changed decision is the exact content diff in
    main(). Recommended rules absent from the file and file rules not
    recommended are reported separately. Rules in other files are not
    handled.
    """
    existing = set(existing_lines)
    recommended = set(rule_lines)
    added = [line for line in rule_lines if line not in existing]
    removed = [line for line in existing_lines if line not in recommended]
    return added, removed


def main():
    module = AnsibleModule(
        argument_spec={
            "max_scan_size": {
                "type": "int",
                "default": DEFAULT_MAX_SCAN_SIZE,
            },
            "uid_min": {
                "type": "int",
                "default": 1000,
            },
            "rules_file": {
                "type": "path",
                "default": DEFAULT_RULES_FILE,
            },
        },
        supports_check_mode=True,
    )

    params = module.params
    max_scan_size = params["max_scan_size"]
    uid_min = params["uid_min"]
    rules_file = params["rules_file"]

    if max_scan_size < 0:
        module.fail_json(msg="max_scan_size must be 0 or greater")
    if uid_min < 0:
        module.fail_json(msg="uid_min must be 0 or greater")

    try:
        filesystems = discover_filesystems(
            module,
            EXCLUDE_MOUNT_OPTIONS,
        )
        targets = [fs["target"] for fs in filesystems]

        if not filesystems:
            module.warn(
                "Filesystem discovery found no eligible filesystems; "
                "the recommended rule set is empty"
            )

        if max_scan_size > 0:
            oversized = []
            for fs in filesystems:
                size = fs.get("size")
                if size is None:
                    continue
                if int(size) > max_scan_size:
                    oversized.append(
                        {
                            "target": fs["target"],
                            "size_bytes": int(size),
                        }
                    )
            if oversized:
                module.fail_json(
                    msg="One or more filesystems exceed max_scan_size",
                    oversized_filesystems=oversized,
                )

        privileged_paths = []
        skipped_paths = []
        if targets:
            paths, skipped = find_privileged_files(module, targets)
            privileged_paths.extend(paths)
            skipped_paths.extend(skipped)

        # Deduplicate, then sort for a deterministic, fleet-identical file.
        privileged_paths = sorted(set(privileged_paths))
        skipped_paths = list(dict.fromkeys(skipped_paths))
        if skipped_paths:
            module.warn(
                "Skipped {} privileged file(s) that cannot appear in an audit"                 " rule (invalid UTF-8 or control characters): {}".format(
                    len(skipped_paths),
                    ", ".join(ascii(path) for path in skipped_paths),
                )
            )

        rule_lines = render_rule_lines(privileged_paths, uid_min)
        existing_lines = read_existing_rule_lines(rules_file)
        # Change is detected by diffing the exact rendered content against the
        # destination file: the module owns the whole file, so any difference
        # (added/removed rules, duplicates, ordering, header) requires
        # a rewrite.
        new_content = render_rule_file_content(rule_lines)
        existing_content = read_file_content(rules_file)
        changed = new_content != existing_content

        added_rules, removed_rules = detect_changes(rule_lines, existing_lines)

        result = dict(
            changed=changed,
            scanned_targets=targets,
            privileged_paths=privileged_paths,
            skipped_paths=skipped_paths,
            filesystem_count=len(filesystems),
            file_count=len(privileged_paths),
            rules_file=rules_file,
            rules_file_exists=os.path.exists(rules_file),
            added_rules=added_rules,
            removed_rules=removed_rules,
        )

        if module._diff:
            result["diff"] = {
                "before": existing_content or "",
                "after": new_content,
            }

        if changed and not module.check_mode:
            write_rule_file(module, rules_file, new_content)
            result["changed"] = True

        module.exit_json(**result)

    except (OSError, ValueError, KeyError) as exc:
        module.fail_json(msg=to_native(exc))


if __name__ == "__main__":
    main()
