# Copyright (C) 2026 Maciej Delmanowski <drybjed@gmail.com>
# Copyright (C) 2026 DebOps <https://debops.org/>
# SPDX-License-Identifier: GPL-3.0-or-later

"""Shared argparse formatting for the DebOps CLI."""

import argparse
import shutil
import textwrap


# argparse wraps the help at the terminal width minus two; the full
# width of a modern terminal is a strain to read, so cap it at the
# width an 80-column terminal would get. A narrower terminal still
# wins
HELP_WIDTH = 78


def help_width():
    """The width the help output wraps at: the terminal width minus
    two, capped at :data:`HELP_WIDTH`."""
    return min(shutil.get_terminal_size().columns - 2, HELP_WIDTH)


class HelpFormatter(argparse.HelpFormatter):
    """The help formatter of the subcommands: the capped wrap width
    and no mid-word breaks."""

    def __init__(self, prog, indent_increment=2, max_help_position=24,
                 width=None):
        if width is None:
            width = help_width()
        super().__init__(prog, indent_increment=indent_increment,
                         max_help_position=max_help_position,
                         width=width)

    def _fill_text(self, text, width, indent):
        # Wrap without breaking the option names at the hyphens; a
        # '--skip-tags' split in the middle would confuse an
        # unfamiliar user
        wrapped = []
        for line in text.split('\n'):
            wrapped.append(textwrap.fill(
                    line, width=width,
                    initial_indent=indent, subsequent_indent=indent,
                    break_long_words=False, break_on_hyphens=False))
        return '\n'.join(wrapped)

    def _split_lines(self, text, width):
        text = self._whitespace_matcher.sub(' ', text).strip()
        return textwrap.wrap(text, width=width,
                             break_long_words=False,
                             break_on_hyphens=False)


def argument_parser(**kwargs):
    """The subcommand parsers share the comfortable help width."""
    return argparse.ArgumentParser(formatter_class=HelpFormatter,
                                   **kwargs)
