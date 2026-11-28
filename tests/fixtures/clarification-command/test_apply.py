"""Disposable command and publication tests for FARM-31."""

import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import os
import tempfile
import unittest
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[3] / '.agents/skills/speckit-clarify/scripts/apply-clarification.py'
MODULE = importlib.util.spec_from_file_location('clarification', SCRIPT)
cli = importlib.util.module_from_spec(MODULE)
MODULE.loader.exec_module(cli)


class ClarificationTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        previous = Path.cwd()
        os.chdir(self.root)
        self.addCleanup(os.chdir, previous)
        self.git('init', '-q')
        self.git('-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid',
                 'commit', '--allow-empty', '-qm', 'Test fixture')
        self.relative = 'specs/001-example'
        self.feature = self.root / self.relative
        (self.feature / 'checklists').mkdir(parents=True)
        self.paths = cli.paths_for(self.feature)
        self.write('spec.md', b'# Specification\n\nHeaders are unresolved.\n')
        self.write('request.md', b'# Request\n\nExisting context.\n')
        self.write('checklists/requirements.md', b'# Checklist\r\n\r\n- [ ] Headers are defined\r\n')
        self.request_path = self.root / 'input.json'
        self.journal = self.root / '.git/farmboy-clarification.json'
        self.original = cli.inspect(self.paths)
        self.request = dict(
            version=1, expected_head=self.git('rev-parse', 'HEAD'),
            artifacts={name: hashlib.sha256(state[0]).hexdigest() for name, state in self.original.items()},
            spec_edits=[dict(kind='replace', expected='Headers are unresolved.',
                             text='Headers are required. Literal `$(false)`.')],
            records=[dict(question='Include headers?', answer='Yes.\nInclude on every export.', provenance='TEST ONLY input')],
            checklist_edits=[dict(item='Headers are defined', expected=False, checked=True)],
        )

    def git(self, *args):
        return subprocess.check_output(['git', *args], text=True).strip()

    def write(self, path, data):
        self.paths[path].write_bytes(data)

    def command(self, mode='apply'):
        args = [str(SCRIPT), mode, '--feature-dir', self.relative]
        if mode == 'apply':
            self.request_path.write_text(json.dumps(self.request))
            args.extend(['--input', str(self.request_path)])
        return subprocess.run(['python3', *args], check=False, capture_output=True, text=True)

    def assert_rejected_without_writes(self, expected):
        with patch.object(cli, 'replace_file') as replace:
            with self.assertRaisesRegex(cli.Invalid, expected):
                cli.apply(self.paths, self.journal, self.relative, self.request)
            replace.assert_not_called()
        self.assertEqual(self.original, cli.inspect(self.paths))
        self.assertFalse(self.journal.exists())

    def test_cli_three_artifacts_and_replay(self):
        result = self.command()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        output = json.loads(result.stdout)
        self.assertEqual(output['status'], 'applied')
        self.assertEqual(output['changed'], list(cli.ARTIFACTS))
        for line in ('+Headers are required. Literal `$(false)`.', '+- Q: Include headers?',
                     '+- [x] Headers are defined'):
            self.assertIn(line, output['diff'])
        self.assertEqual(self.paths['checklists/requirements.md'].read_bytes(),
                         b'# Checklist\r\n\r\n- [x] Headers are defined\r\n')
        self.assertIn(b'Yes.\n  Include on every export.\n  Provenance: TEST ONLY input', self.paths['request.md'].read_bytes())
        current = cli.inspect(self.paths)
        self.assertEqual(self.command().returncode, 1)
        self.assertEqual(current, cli.inspect(self.paths))
        self.assertEqual(json.loads(self.command('recover').stdout), {'status': 'no_transaction'})

    def test_stale_head_has_zero_writes(self):
        self.request['expected_head'] = '0' * 40
        self.assert_rejected_without_writes('stale expected Git revision')

    def test_stale_artifact_has_zero_writes(self):
        self.request['artifacts']['checklists/requirements.md'] = '0' * 64
        self.assert_rejected_without_writes('stale artifact')

    def test_duplicate_and_noop_have_zero_writes(self):
        for edit, error in ((dict(self.request['checklist_edits'][0]), 'duplicate'),
                            (dict(item='Headers are defined', expected=False, checked=False), 'no-op')):
            with self.subTest(error=error):
                self.request['checklist_edits'] = [self.request['checklist_edits'][0], edit]
                self.assert_rejected_without_writes(error)

    def test_overlap_has_zero_writes(self):
        self.request['spec_edits'].append(dict(kind='replace', expected='unresolved', text='resolved'))
        self.assert_rejected_without_writes('overlapping')

    def test_symlink_cannot_change_other_files(self):
        target = self.root / 'different.md'
        target.write_text('unrelated')
        self.paths['request.md'].unlink()
        self.paths['request.md'].symlink_to(target)
        result = self.command()
        self.assertEqual(result.returncode, 1)
        self.assertIn('unsafe artifact', result.stdout)
        self.assertEqual(target.read_text(), 'unrelated')

    def test_missing_optional_checklist_and_code_fence(self):
        self.paths['checklists/requirements.md'].unlink()
        self.request['artifacts']['checklists/requirements.md'] = None
        self.request['checklist_edits'] = []
        self.assertEqual(self.command().returncode, 0)
        self.assertFalse(self.paths['checklists/requirements.md'].exists())
        self.assertEqual(cli.edit_checklist('```md\n- [ ] item\n```\n- [ ] item\n',
                                           [dict(item='item', expected=False, checked=True)]),
                         '```md\n- [ ] item\n```\n- [x] item\n')

    def test_bounds_and_duplicate_json_keys(self):
        for content, error in ((b' ' * (cli.LIMIT + 1), 'input exceeds'),
                               (b'{"version":1,"version":1}', 'duplicate JSON field'),
                               (b'{"version":1,"expected_head":0}', 'invalid fields')):
            self.request_path.write_bytes(content)
            with self.assertRaisesRegex(cli.Invalid, error):
                cli.request_from(self.request_path)
            self.assertEqual(cli.inspect(self.paths), self.original)
        self.request['spec_edits'] *= 33
        self.request_path.write_text(json.dumps(self.request))
        with self.assertRaisesRegex(cli.Invalid, '1 to 32'):
            cli.request_from(self.request_path)

    def test_failure_before_publication_has_no_writes(self):
        with patch.object(cli, 'replace_file', side_effect=OSError('disk unavailable')):
            with self.assertRaisesRegex(OSError, 'disk unavailable'):
                cli.apply(self.paths, self.journal, self.relative, self.request)
        self.assertEqual(cli.inspect(self.paths), self.original)
        self.assertFalse(self.journal.exists())

    def interrupt(self, error):
        real_replace = cli.replace_file

        def fail_on_second(path, *state):
            if path == self.paths['request.md']:
                raise error
            real_replace(path, *state)

        with patch.object(cli, 'replace_file', side_effect=fail_on_second):
            with self.assertRaises(type(error)):
                cli.apply(self.paths, self.journal, self.relative, self.request)
        self.assertTrue(self.journal.exists())
        self.assertNotEqual(cli.inspect(self.paths)['spec.md'], self.original['spec.md'])
        self.assertEqual(cli.inspect(self.paths)['request.md'], self.original['request.md'])

    def test_write_error_after_first_write_rolls_back(self):
        self.interrupt(OSError('injected write failure'))
        refused = self.command()
        self.assertEqual(refused.returncode, 2)
        self.assertEqual(json.loads(refused.stdout)['status'], 'recovery_required')
        recovered = self.command('recover')
        self.assertEqual(recovered.returncode, 0, recovered.stdout + recovered.stderr)
        self.assertEqual(json.loads(recovered.stdout), {'status': 'rolled_back', 'restored': ['spec.md']})
        self.assertEqual(cli.inspect(self.paths), self.original)

    def test_intervening_change_after_staging_prevents_publication(self):
        real_sync = cli.os.fsync

        def drift(fd):
            real_sync(fd)
            if list(self.feature.glob('.farmboy-clarify-*-spec.md')):
                self.write('spec.md', b'external spec edit\n')

        with patch.object(cli.os, 'fsync', side_effect=drift):
            with self.assertRaisesRegex(cli.Invalid, 'artifact state changed'):
                cli.apply(self.paths, self.journal, self.relative, self.request)
        self.assertEqual(self.paths['spec.md'].read_bytes(), b'external spec edit\n')
        self.assertEqual(cli.inspect(self.paths)['request.md'], self.original['request.md'])
        self.assertEqual(cli.inspect(self.paths)['checklists/requirements.md'], self.original['checklists/requirements.md'])
        self.assertEqual(self.command('recover').returncode, 2)

    def test_literal_unicode_separator_does_not_become_a_line(self):
        line = 'note\u2028- [ ] item\n'
        self.assertEqual(cli.physical_lines(line), [line])
        with self.assertRaisesRegex(cli.Invalid, 'missing'):
            cli.edit_checklist(line, [dict(item='item', expected=False, checked=True)])
        self.request['spec_edits'][0]['text'] = 'Head\u2028ers are required.'
        self.assertNotIn('No newline at end of file', json.loads(self.command().stdout)['diff'])

    def test_deeply_nested_input_gets_a_structured_rejection(self):
        self.request_path.write_text('[' * 2000 + '0' + ']' * 2000)
        result = subprocess.run(['python3', str(SCRIPT), 'apply', '--feature-dir', self.relative,
                                 '--input', str(self.request_path)], check=False, capture_output=True, text=True)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertEqual(json.loads(result.stdout)['status'], 'rejected')
        self.assertEqual(cli.inspect(self.paths), self.original)

    def test_interrupted_staging_is_removed_by_recovery(self):
        self.interrupt(KeyboardInterrupt())
        journal = json.loads(self.journal.read_bytes())
        staged = cli.staging_path(self.paths['request.md'], journal['nonce'])
        staged.write_bytes(b'partial staged bytes')
        recovered = self.command('recover')
        self.assertEqual(recovered.returncode, 0, recovered.stdout + recovered.stderr)
        self.assertFalse(staged.exists())
        self.assertEqual(cli.inspect(self.paths), self.original)

    def test_interruption_preserves_intervening_changes(self):
        self.interrupt(KeyboardInterrupt())
        self.write('request.md', b'intervening work\n')
        expected = cli.inspect(self.paths)
        with patch.object(cli, 'replace_file') as replace:
            with self.assertRaisesRegex(cli.Invalid, 'intervening change'):
                cli.recover(self.paths, self.journal, self.relative)
            replace.assert_not_called()
        self.assertEqual(cli.inspect(self.paths), expected)
        self.assertTrue(self.journal.exists())


if __name__ == '__main__':
    unittest.main(verbosity=2)
