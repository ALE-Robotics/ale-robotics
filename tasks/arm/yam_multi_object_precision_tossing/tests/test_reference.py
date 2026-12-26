"""Reference provenance and pinned-source checks; no performance rollout."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import reference


class TokenTests(unittest.TestCase):
    def test_reference_credential(self):
        source = Path(__file__).resolve().parents[1] / 'solution'
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / '.oracle_token'
            self.assertFalse(reference.oracle_token_ok(tmp))
            for value in (b'', b'X' * 64, bytes([255]) * 64, b'x' * 257):
                path.write_bytes(value)
                self.assertFalse(reference.oracle_token_ok(tmp))
            path.write_bytes((source / 'oracle_token').read_bytes())
            self.assertTrue(reference.oracle_token_ok(tmp))


@unittest.skipUnless(os.geteuid() == 0, 'requires disposable root test container')
class ReferenceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.trajectory = self.root / 'trajectory.json'
        self.enterContext(patch.object(reference, 'TRAJECTORY_PATH', self.trajectory))
        self.enterContext(patch.dict(os.environ, {'ALE_TRAJECTORY_PATH': str(self.trajectory)}))

    def provenance(self, name='oracle'):
        self.trajectory.write_text(json.dumps({'schema_version': 'ATIF-v1.8', 'agent': {'name': name}}))

    def test_missing_provenance_and_submission_flags_do_not_authorize(self):
        with patch.dict(os.environ, {'YAM_REFERENCE': '1', 'ALE_ORACLE': '1'}):
            self.assertFalse(reference.is_reference_episode())
        with self.assertRaisesRegex(RuntimeError, 'provenance'):
            reference.TrustedReferenceSolver(submission=str(self.root))

    def test_only_engine_oracle_provenance_authorizes(self):
        self.provenance('codex-cli')
        self.assertFalse(reference.is_reference_episode())
        self.provenance()
        self.assertTrue(reference.is_reference_episode())

    def test_unknown_schema_selects_ordinary_path(self):
        for version in ('ATIF-v1.7', 'ATIF-v2.0'):
            self.trajectory.write_text(json.dumps({'schema_version': version, 'agent': {'name': 'oracle'}}))
            self.assertFalse(reference.is_reference_episode())

    def test_alternate_trajectory_path_denied(self):
        self.provenance()
        with patch.dict(os.environ, {'ALE_TRAJECTORY_PATH': str(self.root / 'fake.json')}):
            with self.assertRaisesRegex(RuntimeError, 'trajectory path'):
                reference.is_reference_episode()

    def test_malformed_or_writable_provenance_fails_closed(self):
        for value in ('garbage', '[]', '{}'):
            self.trajectory.write_text(value)
            with self.assertRaises(RuntimeError):
                reference.is_reference_episode()
        self.provenance()
        self.trajectory.chmod(0o666)
        with self.assertRaises(RuntimeError):
            reference.is_reference_episode()
        self.trajectory.chmod(0o644)
        self.root.chmod(0o777)
        with self.assertRaises(RuntimeError):
            reference.is_reference_episode()

    def test_provenance_symlink_denied(self):
        self.provenance()
        target = self.root / 'actual.json'
        self.trajectory.rename(target)
        self.trajectory.symlink_to(target)
        with self.assertRaises(RuntimeError):
            reference.is_reference_episode()

    def test_pinned_sources_and_tampering(self):
        source = Path(__file__).resolve().parent.parent / 'solution'
        submission = self.root / 'submission'
        submission.mkdir()
        for name in reference.RUNTIME_FILES:
            (submission / name).write_bytes((source / name).read_bytes())
        originals = reference._verified_sources(submission)
        self.assertEqual(set(originals), set(reference.RUNTIME_FILES))
        (submission / 'agent.py').write_text('raise SystemExit("tampered")')
        with self.assertRaisesRegex(RuntimeError, 'digest'):
            reference._verified_sources(submission)
        (submission / 'agent.py').unlink()
        (submission / 'agent.py').symlink_to(source / 'agent.py')
        with self.assertRaises(RuntimeError):
            reference._verified_sources(submission)

    def test_cleanup_failure_prevents_start(self):
        self.provenance()
        with patch.object(reference, 'clear_agent_account', return_value={'cleared': False}), \
                patch.object(reference.TrustedReferenceSolver, '_start') as start:
            with self.assertRaisesRegex(RuntimeError, 'account'):
                reference.TrustedReferenceSolver()
            start.assert_not_called()

    def test_pinned_controller_stdio_and_cleanup(self):
        if not Path('/opt/physics/bin/python').exists():
            self.skipTest('requires task image private physics runtime')
        self.provenance()
        source = Path(__file__).resolve().parent.parent / 'solution'
        installed = self.root / 'installed'
        installed.mkdir()
        for name in reference.RUNTIME_FILES:
            (installed / name).write_bytes((source / name).read_bytes())
        (installed / '.oracle_token').write_bytes((source / 'oracle_token').read_bytes())
        with patch.object(reference, 'clear_agent_account', return_value={'cleared': True}), \
                patch('isolated_solver.clear_agent_account', return_value={'cleared': True}):
            with reference.TrustedReferenceSolver(submission=str(installed), step_timeout=15) as solver:
                copied = Path(solver.submission)
                self.assertNotEqual(copied, installed)
                self.assertEqual(copied.stat().st_mode & 0o777, 0o750)
                self.assertEqual(copied.stat().st_uid, 0)
                assets = copied / 'station' / 'assets'
                self.assertEqual(assets.stat().st_gid, copied.stat().st_gid)
                self.assertEqual(assets.stat().st_mode & 0o777, 0o750)
                self.assertEqual(Path('/opt/station').stat().st_mode & 0o777, 0o700)
                self.assertEqual(Path('/opt/physics').stat().st_mode & 0o777, 0o700)
                status = Path('/proc', str(solver.proc.pid), 'status').read_text()
                uid_line = next(line for line in status.splitlines() if line.startswith('Uid:'))
                self.assertNotIn('0', uid_line.split()[1:])
                solver.reset()
                self.assertEqual(solver.act(0, {'truth': {'items': [], 'previous_item': None}}), {'finish': True})
            self.assertIsNotNone(solver.proc.poll())
            self.assertFalse(copied.exists())
            solver.proc.stdout.close()


if __name__ == '__main__':
    unittest.main()
