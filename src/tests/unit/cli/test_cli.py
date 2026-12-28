# Copyright (C) 2026 Maciej Delmanowski <drybjed@gmail.com>
# Copyright (C) 2026 DebOps <https://debops.org/>
# SPDX-License-Identifier: GPL-3.0-or-later

"""Shared CLI error reporting."""

from debops.cli import print_error


def test_print_error_renders_multiline_reports(capsys):
    print_error("first line\nsecond line")

    err = capsys.readouterr().err
    assert err.startswith("Error: first line\n")
    assert "second line" in err


def test_print_error_strips_control_characters(capsys):
    print_error("bad \x1b]0;pwned\x07 name")

    err = capsys.readouterr().err
    assert "bad ]0;pwned name" in err
    assert "\x1b" not in err
    assert "\x07" not in err
