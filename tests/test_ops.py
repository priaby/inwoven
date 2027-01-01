"""Discovery, verification, safe row edits and offline drafts; stdlib only, run through `python3 -I`."""
import contextlib
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

TREE = Path(__file__).resolve().parents[1]
SCRIPT = TREE / 'skills/inwoven/scripts/inwoven.py'
_SPEC = importlib.util.spec_from_file_location('public_inwoven_ops_test', SCRIPT)
_MOD = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_MOD)
_CLI_SEEN = set()
TODAY = '2026-12-21'
HEAD = '---\ntitle: "Product backlog"\nupdated: 2026-01-01\n---\n# Product Backlog\n\n| Item (PBI) | Core Job | Context | Status | Driver |\n|---|---|---|---|---|\n'
ROWS = ['| K111. Alpha |  | first | In Progress<br>Ready |  |',
        '| K222. Beta |  | second | To Do |  |',
        '| K333. Gamma |  | third |  | Sam |']


def run(*args, cwd=None, stdin=None):
    argv = list(map(str, args))
    cmd = argv[0] if argv else ''
    if cwd is not None or cmd not in _CLI_SEEN:
        _CLI_SEEN.add(cmd)
        return subprocess.run([sys.executable, '-I', str(SCRIPT), *argv], capture_output=True, text=True,
                              encoding='utf-8', cwd=cwd, input=stdin)
    out, err = io.StringIO(), io.StringIO()
    stream = io.StringIO(stdin or '')
    code = 0
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), \
            mock.patch.object(sys, 'argv', ['inwoven.py', *argv]), \
            mock.patch.object(sys, 'stdin', stream):
        try:
            code = _MOD.main() or 0
        except SystemExit as exc:
            code = exc.code if isinstance(exc.code, int) else 1
    return subprocess.CompletedProcess(argv, code, out.getvalue(), err.getvalue())


def git(root, *args):
    return subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@example.invalid', '-C', str(root), *args],
                          check=True, capture_output=True, text=True, encoding='utf-8').stdout


def backlog(eol='\n', last=True):
    text = (HEAD + '\n'.join(ROWS) + '\n').replace('\n', eol)
    return text if last else text[:-len(eol)]


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='inwoven ops ')
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        self.file = self.dir / 'backlog.md'

    def put(self, text):
        self.file.write_bytes(text.encode('utf-8'))

    def edit(self, *args):
        return run(*args, '--file', self.file, '--today', TODAY)

    def text(self):
        return self.file.read_bytes().decode('utf-8')


class EditTests(Base):
    def test_every_edit_keeps_unrelated_bytes_in_each_line_ending_style(self):
        for eol, last in (('\n', True), ('\r\n', True), ('\r\n', False), ('\n', False)):
            with self.subTest(eol=repr(eol), last=last):
                self.put(backlog(eol, last))
                self.assertEqual(self.edit('start', 'K222').returncode, 0)
                want = backlog(eol, last).replace('To Do', 'In Progress').replace('updated: 2026-01-01', 'updated: ' + TODAY)
                self.assertEqual(self.text(), want)
                self.put(backlog(eol, last))
                self.assertEqual(self.edit('move', 'K111', '--bottom').returncode, 0)
                rows = [ROWS[1], ROWS[2], ROWS[0]]
                moved = (HEAD.replace('2026-01-01', TODAY) + '\n'.join(rows) + '\n').replace('\n', eol)
                self.assertEqual(self.text(), moved if last else moved[:-len(eol)])

    def test_start_block_and_unblock_refuse_done_and_miscased_done(self):
        self.put(backlog())
        self.assertEqual(self.edit('start', 'K333').returncode, 0)
        self.assertIn('| K333. Gamma |  | third | In Progress | Sam |', self.text())
        for status in ('Done<br>Accepted: 2026-01-02 by Sam<br>From: To Do', 'done'):
            self.put(backlog().replace('| To Do |', '| ' + status + ' |'))
            before = self.text()
            for cmd in (('start', 'K222'), ('block', 'K222', '--reason', 'wait'), ('unblock', 'K222')):
                result = self.edit(*cmd)
                self.assertEqual(result.returncode, 1, (status, cmd))
                self.assertEqual(self.text(), before)

    def test_add_accepts_250_char_context(self):
        self.put(backlog())
        ctx = 'c' * 250
        result = self.edit('add', '--title', 'Long context', '--context', ctx)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('|  | ' + ctx + ' |', self.text())

    def test_mutate_never_follows_symlink_temp_file(self):
        self.put(backlog())
        with tempfile.TemporaryDirectory() as outside:
            target = Path(outside) / 'secret.txt'
            target.write_text('keep', encoding='utf-8')
            link = self.dir / '.backlog.md.inwoven-tmp'
            link.symlink_to(target)
            result = self.edit('start', 'K222')
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(target.read_text(encoding='utf-8'), 'keep')
            self.assertTrue(link.is_symlink())

    def test_block_and_unblock_keep_other_tags(self):
        self.put(backlog())
        self.assertEqual(self.edit('block', 'K111', '--reason', 'the design review').returncode, 0)
        self.assertIn('| In Progress<br>Ready<br>Waiting on: the design review |', self.text())
        self.assertEqual(self.edit('unblock', 'K111').returncode, 0)
        self.assertIn('| In Progress<br>Ready |', self.text())
        self.assertEqual(self.edit('block', 'K111', '--reason', 'a | b').returncode, 1)

    def test_add_appends_and_hands_an_unterminated_ending_to_the_new_row(self):
        for eol, last in (('\n', True), ('\r\n', True), ('\r\n', False), ('\n', False)):
            with self.subTest(eol=repr(eol), last=last):
                self.put(backlog(eol, last))
                self.assertEqual(self.edit('add', '--title', 'Delta', '--context', 'why').returncode, 0)
                new = [l for l in self.text().splitlines() if 'Delta' in l][0]
                self.assertRegex(new, r'^\| [A-Z][1-9]\d\d\. Delta \|  \| why \|  \|  \|$')
                want = (HEAD.replace('2026-01-01', TODAY) + '\n'.join(ROWS + [new]) + '\n').replace('\n', eol)
                self.assertEqual(self.text(), want if last else want[:-len(eol)])

    def test_add_positions(self):
        for spec, index in (('top', 0), ('after:K111', 1), ('before:K333', 2), ('2', 1), ('bottom', 3), ('4', 3)):
            self.put(backlog())
            self.assertEqual(self.edit('add', '--title', 'Delta', '--at', spec).returncode, 0, spec)
            rows = self.text().splitlines()[8:]
            self.assertEqual([n for n, line in enumerate(rows) if 'Delta' in line], [index], spec)

    def test_duplicate_title_is_refused_with_the_exact_question(self):
        self.put(backlog())
        before = self.text()
        result = self.edit('add', '--title', '  ALPHA ')
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout.strip(), 'K111 Alpha already exists. Add another ALPHA item anyway?')
        self.assertEqual(self.text(), before)
        self.assertEqual(self.edit('add', '--title', 'alpha', '--allow-duplicate').returncode, 0)

    def test_add_rejects_bad_input(self):
        self.put(backlog())
        for extra in (['--title', 'x' * 81], ['--title', 'a|b'], ['--title', 'ok', '--context', 'y' * 281],
                      ['--title', 'ok', '--status', 'Done'], ['--title', 'ok', '--at', 'before:Z999']):
            self.assertNotEqual(self.edit('add', *extra).returncode, 0, extra)
        self.assertEqual(self.text(), backlog())

    def test_if_match_sha(self):
        self.put(backlog())
        wrong = hashlib.sha256(b'x').hexdigest()
        result = self.edit('start', 'K222', '--if-match-sha', wrong)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(self.text(), backlog())
        right = hashlib.sha256(backlog().encode()).hexdigest()
        self.assertEqual(self.edit('start', 'K222', '--if-match-sha', right).returncode, 0)

    def test_no_updated_line_is_added_and_no_change_writes_nothing(self):
        self.put(backlog().replace('updated: 2026-01-01\n', ''))
        self.assertEqual(self.edit('start', 'K222').returncode, 0)
        self.assertNotIn('updated:', self.text())
        stamp = self.file.stat().st_mtime_ns
        result = self.edit('start', 'K222')
        self.assertIn('no change', result.stdout)
        self.assertEqual(self.file.stat().st_mtime_ns, stamp)

    def test_invalid_result_writes_nothing(self):
        self.put(backlog().replace('K333', 'K111'))
        before = self.text()
        self.assertNotEqual(self.edit('start', 'K222').returncode, 0)
        self.assertEqual(self.text(), before)
        self.assertEqual([p.name for p in self.dir.iterdir()], ['backlog.md'])


class GuardTests(Base):
    def pair(self, new):
        old = self.dir / 'old.md'
        old.write_bytes(backlog().encode())
        self.put(new)
        return ['guard', '--before', old, '--after', self.file, '--today', TODAY]

    def test_expect_must_match_exactly(self):
        args = self.pair(backlog().replace('2026-01-01', TODAY) + '| K444. Delta |  |  |  |  |\n')
        self.assertEqual(run(*args).returncode, 1)
        self.assertEqual(run(*args, '--expect', 'added:K444').returncode, 0)
        wrong = run(*args, '--expect', 'added:K555')
        self.assertEqual(wrong.returncode, 1)
        self.assertIn('surplus: added: K444', wrong.stdout)
        self.assertIn('missing: added:K555', wrong.stdout)
        self.assertEqual(run(*args, '--expect', 'none').returncode, 1)

    def test_reorder_and_status_findings(self):
        swapped = HEAD.replace('2026-01-01', TODAY) + '\n'.join([ROWS[1], ROWS[0], ROWS[2]]) + '\n'
        args = self.pair(swapped)
        self.assertEqual(run(*args, '--expect', 'reordered').returncode, 0)
        reversed_rows = HEAD.replace('2026-01-01', TODAY) + '\n'.join([ROWS[2], ROWS[1], ROWS[0]]) + '\n'
        args = self.pair(reversed_rows)
        partial = run(*args, '--expect', 'moved:K333')
        self.assertEqual(partial.returncode, 1)
        self.assertIn('surplus: moved: K222', partial.stdout)
        self.assertEqual(run(*args, '--expect', 'moved:K333', '--expect', 'moved:K222').returncode, 0)
        self.assertEqual(run(*args, '--expect', 'reordered').returncode, 0)
        args = self.pair(backlog().replace('2026-01-01', TODAY).replace('second | To Do |', 'second | Done<br>Accepted: 2026-12-20 by Sam<br>From: To Do |'))
        self.assertEqual(run(*args, '--expect', 'newly-done:K222', '--expect', 'newly-accepted:K222').returncode, 0)

    def test_expect_counts_multiple_lessons(self):
        old = self.dir / 'old-learn.md'
        new = self.dir / 'new-learn.md'
        base = '| Lesson | Enforced by | Item | Date |\n|---|---|---|---|\n'
        old.write_text(base, encoding='utf-8')
        new.write_text(base + '| First rule |  |  | 2026-12-21 |\n| Second rule |  |  | 2026-12-21 |\n', encoding='utf-8')
        args = ['guard', '--before', old, '--after', new, '--kind', 'learnings', '--today', TODAY]
        self.assertEqual(run(*args, '--expect', 'lesson-added').returncode, 1)
        self.assertEqual(run(*args, '--expect', 'lesson-added', '--expect', 'lesson-added').returncode, 0)
        self.assertEqual(run(*args, '--expect', 'lesson-added', 'lesson-added').returncode, 0)
        self.assertEqual(run(*args, '--expect', 'lesson-added:First rule', 'lesson-added:Second rule').returncode, 0)
        bad = run(*args, '--expect', 'lesson-added:First rule', 'lesson-added:Missing rule')
        self.assertEqual(bad.returncode, 1)
        self.assertNotIn('hint:', bad.stdout)

    def test_none_with_other_specs_and_mixed_modes_are_errors(self):
        args = self.pair(backlog().replace('first', 'changed').replace('2026-01-01', TODAY))
        self.assertEqual(run(*args, '--expect', 'none').returncode, 0)
        self.assertEqual(run(*args, '--expect', 'none', '--expect', 'reordered').returncode, 2)
        self.assertNotEqual(run('guard', '--before', self.file, '--base', 'HEAD').returncode, 0)

    def test_unchanged_files_match_none(self):
        args = self.pair(backlog())
        self.assertEqual(run(*args).returncode, 0)


class DiscoveryTests(Base):
    def repo(self):
        git(self.dir, 'init', '-q')
        (self.dir / 'docs/product').mkdir(parents=True)
        (self.dir / 'docs/product/backlog.md').write_bytes(backlog().encode())
        (self.dir / 'AGENTS.md').write_text('a\n')
        (self.dir / 'AGENTS.override.md').write_text('o\n')
        (self.dir / 'docs/CLAUDE.md').write_text('c\n')
        git(self.dir, 'add', '-A')
        git(self.dir, 'commit', '--date', TODAY + 'T12:00:00+00:00', '-qm', 'feat: K111 first')
        return self.dir / 'docs/product'

    def test_locate_prefers_root_then_cwd_then_repo(self):
        product = self.repo()
        out = run('locate', cwd=self.dir / 'docs').stdout
        self.assertIn('product folder: ' + str(product.resolve()), out)
        lines = out.splitlines()
        self.assertEqual([l.strip() for l in lines[lines.index('instructions (read in this order):') + 1:]],
                         ['AGENTS.override.md', 'docs/CLAUDE.md'])
        other = self.dir / 'elsewhere'
        other.mkdir()
        (other / 'backlog.md').write_bytes(backlog().encode())
        self.assertIn('product folder: ' + str(other.resolve()), run('locate', '--root', other, cwd=self.dir).stdout)

    def test_locate_reports_two_candidates(self):
        self.repo()
        (self.dir / 'other').mkdir()
        (self.dir / 'other/backlog.md').write_bytes(backlog().encode())
        git(self.dir, 'rm', '-q', '--cached', 'docs/product/backlog.md')
        (self.dir / 'docs/product/backlog.md').unlink()
        (self.dir / 'more').mkdir()
        (self.dir / 'more/backlog.md').write_bytes(backlog().encode())
        git(self.dir, 'add', '-A')
        result = run('locate', cwd=self.dir)
        self.assertEqual(result.returncode, 1)
        self.assertIn('more than one backlog.md', result.stderr)

    def test_locate_handles_spaces_in_tracked_path(self):
        git(self.dir, 'init', '-q')
        spaced = self.dir / 'product files'
        spaced.mkdir()
        (spaced / 'backlog.md').write_bytes(backlog().encode())
        git(self.dir, 'add', '-A')
        git(self.dir, 'commit', '-qm', 'init')
        out = run('locate', cwd=self.dir)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn('product folder: ' + str(spaced.resolve()), out.stdout)

    def test_next_skips_waiting_and_brief_defaults_to_next(self):
        product = self.repo()
        run('block', 'K111', '--reason', 'review', '--root', product, '--today', TODAY)
        self.assertEqual(run('next', '--root', product).stdout, 'No eligible In Progress item.\n')
        run('unblock', 'K111', '--root', product, '--today', TODAY)
        self.assertTrue(run('next', '--root', product).stdout.startswith('K111. Alpha\n'))
        out = run('brief', '--root', product, '--today', TODAY).stdout
        self.assertIn('K111. Alpha', out)
        self.assertIn(TODAY + ' feat: K111 first', out)

    def test_brief_without_git_says_so(self):
        self.put(backlog())
        out = run('brief', 'K111', '--root', self.dir, '--today', TODAY)
        self.assertIn('skipped: no git repository', out.stdout)

    def test_verify_prints_a_fixed_receipt(self):
        product = self.repo()
        self.assertEqual(run('verify', '--root', product, '--today', TODAY).stdout.splitlines()[-3:],
                         ['check: exit 0', 'guard: exit 0', 'verify: ok'])
        run('add', '--title', 'Delta', '--root', product, '--today', TODAY)
        failed = run('verify', '--root', product, '--today', TODAY)
        self.assertEqual(failed.returncode, 1)
        self.assertIn('guard: exit 1', failed.stdout)
        ids = [l for l in (product / 'backlog.md').read_text().splitlines() if 'Delta' in l]
        new = ids[0].split('.')[0][2:]
        self.assertEqual(run('verify', '--root', product, '--today', TODAY, '--expect', 'added:' + new).returncode, 0)


class DraftTests(Base):
    def setUp(self):
        super().setUp()
        self.work = Path(self.tmp.name) / 'work'
        self.work.mkdir()

    DATA = {'title': 'Shop', 'items': [{'title': 'Pay', 'context': 'checkout'}, {'title': 'Ship', 'status': 'To Do'}],
            'goal': {'title': 'Sell more', 'measure': 'orders a week'},
            'impact': [{'actor': 'Buyer', 'changes': [{'text': 'Pays fast', 'items': [0], 'gaps': ['No wallet']}]}]}

    def test_draft_writes_a_valid_folder_outside_the_repo(self):
        out = self.dir / 'draft'
        result = run('draft', '--out', out, '--stdin', '--today', TODAY, stdin=json.dumps(self.DATA), cwd=self.work)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('backlog.md: 2 items', result.stdout)
        self.assertIn('impact.md: 1 actor, 1 change', result.stdout)
        self.assertEqual(sorted(p.name for p in out.iterdir()), ['backlog.md', 'goals.md', 'impact.md'])
        self.assertEqual(run('check', '--root', out, '--today', TODAY).returncode, 0)
        ids = [l.split('.')[0][2:] for l in (out / 'backlog.md').read_text().splitlines() if l.startswith('| ') and '.' in l.split('|')[1]]
        self.assertEqual(len(set(ids)), 2)
        self.assertNotIn('K417', ids)
        self.assertEqual(run('draft', '--out', out, '--stdin', stdin=json.dumps(self.DATA), cwd=self.work).returncode, 1)

    def test_without_a_goal_only_the_backlog_is_written(self):
        out = self.dir / 'plain'
        data = {'title': 'Shop', 'items': [{'title': 'Pay'}]}
        self.assertEqual(run('draft', '--out', out, '--stdin', stdin=json.dumps(data), cwd=self.work).returncode, 0)
        self.assertEqual([p.name for p in out.iterdir()], ['backlog.md'])

    def test_draft_refuses_the_working_folder_and_git_repositories(self):
        cwd = self.work
        data = json.dumps(self.DATA)
        self.assertEqual(run('draft', '--out', cwd / 'inside', '--stdin', stdin=data, cwd=cwd).returncode, 1)
        git(self.dir, 'init', '-q')
        repo_out = self.dir / 'elsewhere'
        with tempfile.TemporaryDirectory() as far:
            self.assertEqual(run('draft', '--out', repo_out, '--stdin', stdin=data, cwd=far).returncode, 1)
            self.assertFalse(repo_out.exists())

    def test_draft_rejects_bad_input(self):
        out = self.dir / 'bad'
        bad_shapes = (
            {'title': 'S', 'items': [{'title': 'a|b'}]},
            {'title': 'S', 'items': [{'title': 'a', 'status': 'Done'}]},
            {'title': 'S', 'items': ['not-a-dict']},
            {'title': 'S', 'goal': 'not-a-dict'},
            {'title': 'S', 'goal': {'title': 'G'}, 'impact': 'not-a-list'},
            {'title': 'S', 'goal': {'title': 'G'}, 'impact': [{'actor': 'B', 'changes': 'not-a-list'}]},
            dict(self.DATA, impact=[{'actor': 'B', 'changes': [{'text': 'c', 'items': [9]}]}]),
        )
        for data in bad_shapes:
            result = run('draft', '--out', out, '--stdin', stdin=json.dumps(data), cwd=self.work)
            self.assertEqual(result.returncode, 1, data)
            self.assertNotIn('Traceback', result.stderr, data)
            self.assertFalse(out.exists() and any(out.iterdir()))

    def test_draft_refuses_dangling_symlink(self):
        out = self.dir / 'dangling'
        out.mkdir()
        with tempfile.TemporaryDirectory() as outside:
            target = Path(outside) / 'created.md'
            (out / 'backlog.md').symlink_to(target)
            result = run('draft', '--out', out, '--stdin', stdin=json.dumps(self.DATA), cwd=self.work)
            self.assertEqual(result.returncode, 1)
            self.assertFalse(target.exists())


if __name__ == '__main__':
    unittest.main()
