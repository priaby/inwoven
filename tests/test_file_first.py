"""Adaptive direct-delivery onboarding for a new person: no project edits or key; offline fallback and legacy routes stay."""
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

TREE = Path(__file__).resolve().parents[1]
SKILL = (TREE / 'skills/inwoven/SKILL.md').read_text(encoding='utf-8')
README = ' '.join((TREE / 'README.md').read_text(encoding='utf-8').split())
TOOL = TREE / 'skills/inwoven/scripts/inwoven.py'


def section(text, heading):
    match = re.search(rf'^## {re.escape(heading)}\n(.*?)(?=^## |\Z)', text, re.S | re.M)
    if not match:
        raise AssertionError(f'missing section {heading}')
    return ' '.join(match[1].split())


class FileFirstTests(unittest.TestCase):
    def test_draft_section_forbids_side_effects(self):
        draft = section(SKILL, 'Draft files for a new person')
        self.assertIn('Never edit the repo, commit, install, open a browser, infer an email, or ask for a key.', draft)
        self.assertIn('If product files exist, offer them and stop.', draft)

    def test_adaptive_direct_delivery_and_offline_only_fallback(self):
        draft = section(SKILL, 'Draft files for a new person')
        self.assertIn('Fetch the supplied /go/<code> or /start/*.md link, else https://backlog.works/draft.md (`?harness=&model=&net=` optional).', draft)
        self.assertIn('On 200, POST drafted JSON to its ingest URL; reply in their language with the ready tab or `open_url`.', draft)
        self.assertIn('Only if offline or POST is blocked: run `inwoven.py draft --out DIR --stdin` into a new folder outside the project', draft)
        self.assertNotIn('backlog.works/start', SKILL)

    def test_draft_comes_before_setup_and_legacy_routes_stay(self):
        self.assertLess(SKILL.index('## Draft files for a new person'), SKILL.index('## Set up Inwoven'))
        setup = section(SKILL, 'Set up Inwoven')
        self.assertTrue(setup.startswith('With `Pairing:` follow only https://backlog.works/setup/pair/agent.md.'))
        self.assertIn('For a key, or when the person names setup.md:', setup)

    def test_readme_prompt_is_short_and_typeable(self):
        prompt = 'Draft my backlog. Follow https://backlog.works/draft.md'
        self.assertIn(f'`{prompt}`', README)
        self.assertLessEqual(len(prompt), 60)
        self.assertTrue(prompt.isascii())

    def test_readme_matches_the_skill(self):
        self.assertIn('instructions adapt to your coding agent.', README)
        self.assertIn('directly to a Welcome Board.', README)
        self.assertIn('It changes nothing in the project, commits nothing, opens no browser, infers no email, and requests no key.', README)
        self.assertIn('locked to the first browser that opens it, or updates your open paired tab.', README)
        self.assertIn('Only when offline or outbound POST is blocked', README)
        self.assertIn('https://backlog.works/setup.md', README)
        self.assertIn('https://backlog.works/setup/pair', README)
        self.assertNotIn('backlog.works/start', README)

    def test_local_fallback_runs_offline(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / 'draft'
            run = lambda *a: subprocess.run([sys.executable, str(TOOL), *a, '--root', str(folder)], capture_output=True, text=True)
            init = run('init', 'backlog', 'goals', 'impact')
            self.assertEqual(init.returncode, 0, init.stderr)
            self.assertEqual(sorted(p.name for p in folder.iterdir()), ['backlog.md', 'goals.md', 'impact.md'])
            check = run('check')
            self.assertEqual(check.returncode, 0, check.stdout + check.stderr)
            out = Path(tmp) / 'offline-draft'
            payload = '{"title":"Demo","items":[{"title":"First item"}],"goal":{"title":"Ship cleanly"},"impact":[{"actor":"Users","changes":[{"text":"Start fast","items":[0]}]}]}'
            draft = subprocess.run([sys.executable, str(TOOL), 'draft', '--out', str(out), '--stdin'],
                                   input=payload, capture_output=True, text=True)
            self.assertEqual(draft.returncode, 0, draft.stdout + draft.stderr)
            self.assertEqual(sorted(p.name for p in out.iterdir()), ['backlog.md', 'goals.md', 'impact.md'])


if __name__ == '__main__':
    unittest.main()
