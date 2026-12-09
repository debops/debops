# Copyright (C) 2026 Maciej Delmanowski <drybjed@gmail.com>
# Copyright (C) 2026 DebOps <https://debops.org/>
# SPDX-License-Identifier: GPL-3.0-or-later

"""Tests for the CREDITS file generator (lib/credits/generate-credits).

Written with 'unittest' so that the suite runs under pytest without extra
dependencies. The generator runs against a fixture repository in a
temporary directory, with a fake but real git history.
"""

import os
import shutil
import subprocess
import tempfile
import unittest

REPO_ROOT = os.path.realpath(os.path.join(
        os.path.dirname(__file__), '..', '..', '..'))
SCRIPT = os.path.join('lib', 'credits', 'generate-credits')

BOT_NAME = 'dependabot[bot]'
BOT_EMAIL = '49699333+dependabot[bot]@users.noreply.github.com'
HUMAN_NAME = 'Test Human'
HUMAN_EMAIL = 'human@example.org'

GIT_ENV = dict(os.environ,
               GIT_COMMITTER_NAME='DebOps Tests',
               GIT_COMMITTER_EMAIL='debops-tests@example.org',
               GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL='/dev/null')

CONFIG = """\
credits:
  width: 80
  main_authors:
    title: "Main authors"
    count: 20
  contributors:
    title: "Contributors"
  since: 2026
automation:
  title: "Automation"
  description: "Automated dependency and CI management"
  contributors:
    - name: "{bot_name}"
      email: "{bot_email}"
llm_assistance:
  title: "LLM assistance"
  description: "Developed with assistance from LLMs"
  contributors: []
"""


class GenerateCreditsTestCase(unittest.TestCase):

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp(prefix='debops-credits-')
        self.addCleanup(shutil.rmtree, self.tmpdir, ignore_errors=True)

        # The generator locates its tree from the working directory, so
        # the fixture mirrors the repository layout
        script_dir = os.path.join(self.tmpdir, 'lib', 'credits')
        os.makedirs(script_dir)
        shutil.copy2(os.path.join(REPO_ROOT, SCRIPT), script_dir)
        shutil.copy2(os.path.join(REPO_ROOT, 'lib', 'credits',
                                  'debops-logo.txt'), script_dir)
        with open(os.path.join(script_dir, 'credits.yml'), 'w') as fp:
            fp.write(CONFIG.format(bot_name=BOT_NAME, bot_email=BOT_EMAIL))

        self.git('init', '-q')
        # Human commits: two manual, one LLM-assisted
        self.commit(HUMAN_NAME, HUMAN_EMAIL, 'manual one')
        self.commit(HUMAN_NAME, HUMAN_EMAIL, 'manual two')
        self.commit(HUMAN_NAME, HUMAN_EMAIL, 'assisted one',
                    'Generated-By: LLM')
        # Bot commits: acknowledged, but outside the human tally
        self.commit(BOT_NAME, BOT_EMAIL, 'bot one')
        self.commit(BOT_NAME, BOT_EMAIL, 'bot two')

    def git(self, *args):
        subprocess.run(['git'] + list(args), cwd=self.tmpdir,
                       check=True, capture_output=True, env=GIT_ENV)

    def commit(self, name, email, message, *trailers):
        args = ['-c', 'user.name=' + name, '-c', 'user.email=' + email,
                'commit', '-q', '--allow-empty', '-m', message]
        for trailer in trailers:
            args.extend(['--trailer', trailer])
        self.git(*args)

    def run_generator(self):
        subprocess.run(
                [os.path.join(self.tmpdir, SCRIPT)],
                check=True, capture_output=True, text=True, env=GIT_ENV,
                cwd=self.tmpdir)
        with open(os.path.join(self.tmpdir, 'CREDITS')) as fp:
            return fp.read()

    def test_bot_commits_land_in_the_automation_section(self):
        credits = self.run_generator()
        # The bot is acknowledged once, with its full commit count
        self.assertEqual(credits.count(BOT_NAME), 1)
        self.assertIn(BOT_NAME + ' (2)', credits)
        # ...and does not enter the human contributor tally
        self.assertIn('(1 contributors, 3 commits)', credits)

    def test_human_sections_keep_their_counts(self):
        credits = self.run_generator()
        self.assertIn(HUMAN_NAME + ' (2)', credits)
        self.assertIn(HUMAN_NAME + ' [LLM] (1)', credits)

    def test_automation_section_precedes_llm_assistance(self):
        credits = self.run_generator()
        self.assertLess(credits.index('AUTOMATION'),
                        credits.index('LLM ASSISTANCE'))

    def test_generator_without_the_automation_block(self):
        # Without the block the bot counts as a human contributor, as
        # before the classification existed
        config_path = os.path.join(self.tmpdir, 'lib', 'credits',
                                   'credits.yml')
        with open(config_path) as fp:
            config = fp.read()
        with open(config_path, 'w') as fp:
            fp.write(config.replace('automation:', '_automation:'))
        credits = self.run_generator()
        self.assertNotIn('AUTOMATION', credits)
        self.assertIn(BOT_NAME + ' (2)', credits)
        self.assertIn('(2 contributors, 5 commits)', credits)


if __name__ == '__main__':
    unittest.main()
