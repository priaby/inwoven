"""Accept, reopen, slice, split, lesson and link; stdlib only, run through `python3 -I`."""
import contextlib
import importlib.util
import io
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

TREE = Path(__file__).resolve().parents[1]
SCRIPT = TREE / 'skills/inwoven/scripts/inwoven.py'
_SPEC = importlib.util.spec_from_file_location('public_inwoven_more_test', SCRIPT)
_MOD = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_MOD)
_CLI_SEEN = set()
TODAY = '2026-12-21'
HEAD = '---\ntitle: "Product backlog"\nupdated: 2026-01-01\n---\n# Product Backlog\n\n| Item (PBI) | Core Job | Context | Status | Driver |\n|---|---|---|---|---|\n'
ROWS = ['| K111. Alpha |  | first | In Progress<br>Ready |  |', '| K222. Beta |  | second | To Do |  |',
        '| K333. Gamma |  | third |  | Sam |']
IMPACT = ('---\ntitle: "Product impact maps"\nupdated: 2026-01-01\n---\n# Impact maps\n\n## Make choices clear\n<!-- goal-1 -->\n'
          '- People\n  - Choose fast\n    - K111\n    - K333 why\n  - Other\n    - K111 why\n')
WARDLEY = ('---\ntitle: "Product landscape"\nupdated: 2026-01-01\n---\n## Users\n| User | Stage | Needs |\n|---|---|---|\n| People | Custom | Context |\n\n'
           '## Components\n| Component | Stage | Row | Moving to | Depends on | Items |\n|---|---|---|---|---|---|\n| Context | Genesis | 1 | Custom |  | K111, K333 |\n')
GOALS = ('---\ntitle: "Product goals"\nupdated: 2026-01-01\n---\n# Product Goal\n\n| Goal | Measure | Horizon | Set | Closed | Outcome | Id |\n'
         '|---|---|---|---|---|---|---|\n| Make choices clear | Fewer | Now | 2026-01-01 |%s|  | goal-1 |\n')
LEARNINGS = '---\ntitle: "Team learnings"\nupdated: 2026-01-01\n---\n# Learnings\n\n| Lesson | Enforced by | Item | Date |\n|---|---|---|---|\n'


def run(*args, env=None):
    argv = [*map(str, args), '--today', TODAY]
    cmd = argv[0] if argv else ''
    if env is not None or cmd not in _CLI_SEEN:
        _CLI_SEEN.add(cmd)
        return subprocess.run([sys.executable, '-I', str(SCRIPT), *argv], capture_output=True, text=True,
                              encoding='utf-8', env=env)
    out, err = io.StringIO(), io.StringIO()
    code = 0
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), \
            mock.patch.object(sys, 'argv', ['inwoven.py', *argv]):
        try:
            code = _MOD.main() or 0
        except SystemExit as exc:
            code = exc.code if isinstance(exc.code, int) else 1
    return subprocess.CompletedProcess(argv, code, out.getvalue(), err.getvalue())


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='inwoven more ')
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def put(self, name, text, eol='\n'):
        (self.dir / name).write_bytes(text.replace('\n', eol).encode('utf-8'))

    def get(self, name):
        return (self.dir / name).read_bytes().decode('utf-8')

    def go(self, *args, env=None):
        result = run(*args, '--root', self.dir, env=env)
        return result.returncode, result.stdout + result.stderr

    def backlog(self, eol='\n'):
        self.put('backlog.md', HEAD + '\n'.join(ROWS) + '\n', eol)


class BacklogTests(Base):
    def test_accept_and_reopen_round_trip_in_each_line_ending(self):
        for eol in ('\n', '\r\n'):
            with self.subTest(eol=repr(eol)):
                self.backlog(eol)
                before = self.get('backlog.md')
                code, out = self.go('accept', 'K111', '--requested', '--by', 'Sam')
                self.assertEqual(code, 0, out)
                self.assertIn('| Done<br>Accepted: ' + TODAY + ' by Sam<br>From: In Progress<br>Ready |', self.get('backlog.md'))
                self.assertIn('guard: newly Done: K111', out)
                self.assertEqual(self.go('accept', 'K111', '--requested', '--by', 'Sam')[0], 1)
                code, out = self.go('reopen', 'K111', '--requested')
                self.assertEqual(code, 0, out)
                self.assertIn('| In Progress<br>Reopened<br>Ready |', self.get('backlog.md'))
                self.assertEqual(self.go('accept', 'K111', '--requested', '--by', 'Sam')[0], 0)
                code, out = self.go('reopen', 'K111', '--requested', '--status', 'To Do')
                self.assertEqual(code, 1, out)
                self.assertIn('From: In Progress', out)
                self.assertEqual(self.go('reopen', 'K111', '--requested', '--status', 'In Progress')[0], 0)
                self.assertEqual(self.get('backlog.md').count('\n'), before.count('\n'))
                self.assertNotIn('\r\n' if eol == '\n' else '\n\n', self.get('backlog.md').replace('\r\n', '') if eol == '\r\n' else self.get('backlog.md'))

    def test_accept_and_reopen_need_the_request_and_a_name(self):
        self.backlog()
        self.assertEqual(self.go('accept', 'K111', '--by', 'Sam')[0], 2)
        self.assertEqual(self.go('reopen', 'K111')[0], 2)
        env = dict(os.environ, GIT_CONFIG_GLOBAL='/dev/null', GIT_CONFIG_SYSTEM='/dev/null', HOME=str(self.dir))
        code, out = self.go('accept', 'K111', '--requested', env=env)
        self.assertEqual(code, 2)
        self.assertIn('Ask the person for their name, then pass --by <name> (or --unnamed if they gave none).', out)
        self.assertEqual(self.go('accept', 'K111', '--requested', '--by', 'a|b')[0], 1)
        self.assertEqual(self.go('accept', 'K111', '--requested', '--by', 'Sam<BR>x')[0], 1)
        self.assertEqual(self.go('accept', 'K111', '--requested', '--unnamed', env=env)[0], 0)
        self.assertIn('by unnamed user', self.get('backlog.md'))
        self.assertEqual(self.go('reopen', 'K222', '--requested')[0], 1)

    def test_slice_adds_one_row_and_leaves_the_original(self):
        self.backlog()
        code, out = self.go('slice', 'K222', '--title', 'Piece')
        self.assertEqual(code, 0, out)
        rows = [x for x in self.get('backlog.md').splitlines() if x.startswith('| ') and 'Piece' in x]
        self.assertEqual(len(rows), 1)
        self.assertTrue(rows[0].endswith('. Piece |  |  |  |  |'))
        self.assertIn('subject: backlog: slice ' + rows[0][2:6] + ' off K222', out)
        self.assertIn(ROWS[1], self.get('backlog.md'))

    def test_split_rewrites_the_maps_and_skips_annotated_leaves(self):
        self.backlog()
        self.put('impact.md', IMPACT)
        self.put('wardley.md', WARDLEY)
        code, out = self.go('split', 'K111', '--title', 'One', '--title', 'Two')
        self.assertEqual(code, 0, out)
        new = [x[2:6] for x in self.get('backlog.md').splitlines() if x[2:6] != 'K222' and ('. One' in x or '. Two' in x)]
        self.assertEqual(len(new), 2)
        self.assertEqual(self.get('impact.md').count('K111'), 1)
        self.assertIn('    - K111 why\n', self.get('impact.md'))
        self.assertIn('impact.md: skipped: leaf_text', out)
        self.assertEqual(self.get('impact.md').count('    - ' + new[0] + '\n    - ' + new[1] + '\n'), 1)
        self.assertIn('K333 why', self.get('impact.md'))
        self.assertIn(', '.join(new) + ', K333 |', self.get('wardley.md'))
        self.assertIn('subject: backlog: split K111 into ' + ', '.join(new), out)
        self.assertEqual(self.go('split', 'K222', '--title', 'Only')[0], 1)

    def test_split_leaves_a_closed_goal_map_alone(self):
        self.backlog()
        self.put('impact.md', IMPACT)
        self.put('goals.md', GOALS % ' 2026-12-01 ')
        self.assertEqual(self.go('split', 'K111', '--title', 'One', '--title', 'Two')[0], 0)
        self.assertEqual(self.get('impact.md'), IMPACT)

    def test_split_handles_wardley_row_without_leading_pipe(self):
        self.backlog()
        no_lead = WARDLEY.replace('| Context | Genesis | 1 | Custom |  | K111, K333 |',
                                  'Context | Genesis | 1 | Custom |  | K111, K333 |')
        self.put('wardley.md', no_lead)
        code, out = self.go('split', 'K111', '--title', 'One', '--title', 'Two')
        self.assertEqual(code, 0, out)
        self.assertNotIn('K111', self.get('wardley.md'))
        self.assertIn(', K333 |', self.get('wardley.md'))

    def test_a_failed_check_writes_nothing(self):
        self.backlog()
        self.put('impact.md', IMPACT.replace('- K333 why', '- K333 why'))
        before = self.get('backlog.md')
        code, out = self.go('split', 'K111', '--title', 'x' * 90, '--title', 'Two')
        self.assertNotEqual(code, 0, out)
        self.assertEqual(self.get('backlog.md'), before)


class LessonAndLinkTests(Base):
    def test_lesson_add_needs_approval_and_refuses_duplicates(self):
        self.put('learnings.md', LEARNINGS)
        self.assertEqual(self.go('lesson', 'add', '--text', 'Check twice')[0], 2)
        code, out = self.go('lesson', 'add', '--text', 'Check twice', '--item', 'K111', '--approved')
        self.assertEqual(code, 0, out)
        self.assertIn('| Check twice |  | K111 | ' + TODAY + ' |\n', self.get('learnings.md'))
        self.assertIn('guard: lesson added: Check twice', out)
        code, out = self.go('lesson', 'add', '--text', 'check TWICE', '--approved')
        self.assertEqual(code, 2)
        self.assertIn('lesson renew', out)

    def test_lesson_file_is_created_from_the_template_and_crlf_is_kept(self):
        self.assertEqual(self.go('lesson', 'add', '--text', 'First', '--approved')[0], 0)
        self.assertIn('| First |  |  | ' + TODAY + ' |', self.get('learnings.md'))
        self.put('learnings.md', LEARNINGS, '\r\n')
        self.assertEqual(self.go('lesson', 'add', '--text', 'Second', '--approved')[0], 0)
        self.assertEqual(self.get('learnings.md').replace('\r\n', '').count('\n'), 0)

    def test_thirty_live_lessons_need_a_retirement_and_renew_changes_only_the_date(self):
        rows = ''.join('| Lesson %02d |  |  | 2026-12-%02d |\n' % (n, n % 20 + 1) for n in range(30))
        self.put('learnings.md', LEARNINGS + rows)
        code, out = self.go('lesson', 'add', '--text', 'One more', '--approved')
        self.assertEqual(code, 2)
        self.assertIn('Lesson 00', out)
        self.assertEqual(self.go('lesson', 'add', '--text', 'One more', '--retire', 'Lesson 0', '--approved')[0], 1)
        self.assertEqual(self.go('lesson', 'add', '--text', 'One more', '--retire', 'Lesson 00', '--approved')[0], 0)
        self.assertNotIn('Lesson 00', self.get('learnings.md'))
        self.assertEqual(self.go('lesson', 'add', '--approved')[0], 1)
        self.assertEqual(self.go('lesson', 'renew', '--approved')[0], 1)
        self.assertEqual(self.go('lesson', 'renew', '--match', 'lesson 05')[0], 2)
        code, out = self.go('lesson', 'renew', '--match', 'lesson 05', '--approved')
        self.assertEqual(code, 0, out)
        self.assertIn('| Lesson 05 |  |  | ' + TODAY + ' |', self.get('learnings.md'))
        self.assertIn('guard: lesson renewed: Lesson 05', out)
        # Renewing an expired lesson when 30 are already live returns exit 2 until --retire is passed.
        self.put('learnings.md', LEARNINGS + rows + '| Old rule |  |  | 2025-01-01 |\n')
        code, out = self.go('lesson', 'renew', '--match', 'Old rule', '--approved')
        self.assertEqual(code, 2, out)
        self.assertIn('Lesson 00', out)
        self.assertEqual(self.go('lesson', 'renew', '--match', 'Old rule', '--retire', 'Old rule', '--approved')[0], 1)
        code, out = self.go('lesson', 'renew', '--match', 'Old rule', '--retire', 'Lesson 00', '--approved')
        self.assertEqual(code, 0, out)
        self.assertNotIn('Lesson 00', self.get('learnings.md'))
        self.assertIn('| Old rule |  |  | ' + TODAY + ' |', self.get('learnings.md'))
        # Both lesson and link accept --file PATH for API text edits.
        other = self.dir / 'api-learnings.md'
        other.write_text(LEARNINGS, encoding='utf-8')
        code, out = self.go('lesson', 'add', '--file', str(other), '--text', 'Via file', '--approved')
        self.assertEqual(code, 0, out)
        self.assertIn('| Via file |  |  | ' + TODAY + ' |', other.read_text(encoding='utf-8'))

    def test_link_appends_under_an_existing_change_only(self):
        self.backlog()
        self.put('impact.md', IMPACT)
        args = ('link', 'K222', '--goal', 'goal-1', '--actor', 'People', '--impact', 'Choose fast')
        code, out = self.go(*args)
        self.assertEqual(code, 0, out)
        self.assertIn('    - K333 why\n    - K222\n  - Other', self.get('impact.md'))
        self.assertEqual(self.go(*args)[0], 1)
        self.assertEqual(self.go('link', 'K222', '--goal', 'Make choices clear', '--actor', 'People', '--impact', 'Other')[0], 0)
        self.assertEqual(self.go('link', 'K222', '--goal', 'goal-1', '--actor', 'People', '--impact', 'Invented')[0], 1)
        self.assertEqual(self.go('link', 'K999', '--goal', 'goal-1', '--actor', 'People', '--impact', 'Other')[0], 1)
        (self.dir / 'backlog.md').unlink()
        self.assertEqual(self.go('link', 'K111\n## Evil', '--goal', 'goal-1', '--actor', 'People', '--impact', 'Other')[0], 1)

    def test_link_refuses_a_closed_goal_and_keeps_an_unterminated_end(self):
        self.backlog()
        self.put('impact.md', IMPACT[:-1])
        self.put('goals.md', GOALS % ' 2026-12-01 ')
        code, out = self.go('link', 'K222', '--goal', 'goal-1', '--actor', 'People', '--impact', 'Other')
        self.assertEqual(code, 1)
        self.assertIn('Closed goal: its map is frozen; do not edit it', out)
        self.put('goals.md', GOALS % '  ')
        self.assertEqual(self.go('link', 'K222', '--goal', 'goal-1', '--actor', 'People', '--impact', 'Other')[0], 0)
        self.assertTrue(self.get('impact.md').endswith('    - K111 why\n    - K222'))
        api_impact = self.dir / 'api-impact.md'
        api_impact.write_text(IMPACT, encoding='utf-8')
        code, out = self.go('link', 'K222', '--file', str(api_impact), '--goal', 'goal-1', '--actor', 'People', '--impact', 'Other')
        self.assertEqual(code, 0, out)
        self.assertIn('    - K222\n', api_impact.read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
