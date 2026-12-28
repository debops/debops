# Copyright (C) 2020-2023 Maciej Delmanowski <drybjed@gmail.com>
# Copyright (C) 2020-2023 DebOps <https://debops.org/>
# SPDX-License-Identifier: GPL-3.0-or-later

import getpass
import logging
from dataclasses import dataclass

from ..core.config import Configuration
from .subcommands import Subcommands

logger = logging.getLogger(__name__)


@dataclass
class Interpreter:
    """The configuration and working directory of one CLI invocation."""

    config: Configuration
    cwd: str

    def dispatch(self, parsed: Subcommands):
        logger.debug('Command line interpreter initialized')
        logger.debug('Control user=' + getpass.getuser())

        return parsed.handler(self, parsed.args)
