# Copyright (C) 2026 Maciej Delmanowski <drybjed@gmail.com>
# Copyright (C) 2026 DebOps <https://debops.org/>
# SPDX-License-Identifier: GPL-3.0-or-later

from unittest import mock

from debops.cli.interpreter import Interpreter


def make_interpreter(config=None):
    """Keep the caller's working directory distinct from the project path."""
    return Interpreter(config if config is not None else mock.Mock(),
                       cwd="/shell/cwd")
