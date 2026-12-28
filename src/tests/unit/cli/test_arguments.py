# Copyright (C) 2026 Maciej Delmanowski <drybjed@gmail.com>
# Copyright (C) 2026 DebOps <https://debops.org/>
# SPDX-License-Identifier: GPL-3.0-or-later

"""Shared help formatting across command families."""

import pytest

from debops.cli.arguments import argument_parser, help_width


@pytest.mark.parametrize("columns, width", [(50, 48), (80, 78), (160, 78)])
def test_help_width(monkeypatch, columns, width):
    monkeypatch.setenv("COLUMNS", str(columns))
    assert help_width() == width


def test_help_preserves_line_breaks_and_option_names(monkeypatch):
    monkeypatch.setenv("COLUMNS", "24")
    parser = argument_parser(prog="debops", description=(
        "Options:\nUse --project-dir and --help-ansible"))

    assert "Options:\nUse --project-dir and\n--help-ansible" in parser.format_help()
