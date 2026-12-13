.. Copyright (C) 2021-2023 Maciej Delmanowski <drybjed@gmail.com>
.. Copyright (C) 2021-2023 DebOps <https://debops.org/>
.. SPDX-License-Identifier: GPL-3.0-only

Synopsis
========

``debops config get``  [-h|--help] [--project-dir <project_dir>] [-f|--format json|toml|unix|yaml] [-k|--keys] [-r|--root] [--show-origin] [--show-scope] [--raw] [-v|--verbose] [<key>] [key] ...

``debops config list`` [-h|--help] [-v|--verbose] [<project_dir>]

``debops config set``  [-h|--help] [--project-dir <project_dir>] [-u|--user] [-d|--delete] [-t|--type bool|list|str|int|dict] [-v|--verbose] [--] <key> [<values>...]

``debops config check``  [-h|--help] [--project-dir <project_dir>] [--strict] [-v|--verbose]
