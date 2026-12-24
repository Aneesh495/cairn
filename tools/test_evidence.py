#!/usr/bin/env python3
"""Negative controls for the saved-evidence verifier, run after freezing."""
import io
import json
import pathlib
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch
from evidence import ROOT, REQUIRED, freeze, packed, verify, unpacked, replay
from source_state import source_manifest, sha


class EvidenceCliTests(unittest.TestCase):
    def test_missing_receipt_gets_a_short_diagnostic(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = pathlib.Path(temporary)
            shutil.copytree(ROOT / "tools", root / "tools")
            result = subprocess.run(
                [sys.executable, str(root / "tools" / "evidence.py"), "verify"],
                capture_output=True, text=True, check=False,
            )
        self.assertEqual(result.returncode, 1)
        self.assertIn("cairn evidence verify failed:", result.stderr)
        self.assertIn("binding.json", result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertEqual(result.stdout, "")


class EvidencePackingTests(unittest.TestCase):
    def test_identical_evidence_is_not_bound_to_destination_name_or_clock(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = pathlib.Path(temporary)
            raw = root/'raw'
            raw.mkdir()
            (raw/'step.stdout').write_bytes(b'example output\n')
            first, second = root/'first.tar.gz', root/'second.tar.gz'
            packed(raw, first)
            packed(raw, second)
            data = first.read_bytes()
            self.assertEqual(data, second.read_bytes())
            self.assertEqual(int.from_bytes(data[4:8], 'little'), 0)
            self.assertEqual(unpacked(first), {'step.stdout': b'example output\n'})


    def test_raw_evidence_bundle_is_independent_of_input_file_mode(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = pathlib.Path(temporary)
            raw = root / "raw"
            raw.mkdir()
            member = raw / "step.stdout"
            member.write_bytes(b"same content\n")
            first, second = root / "first.tar.gz", root / "second.tar.gz"
            member.chmod(0o600)
            packed(raw, first)
            member.chmod(0o644)
            packed(raw, second)
            self.assertEqual(first.read_bytes(), second.read_bytes())
            with tarfile.open(first) as archive:
                self.assertEqual(archive.getmember("step.stdout").mode, 0o644)


class EvidenceReplayTests(unittest.TestCase):
    def test_duplicate_fixture_paths_are_rejected_before_inspection(self):
        for duplicate in ('archive/item', 'archive/./item'):
            with self.subTest(duplicate=duplicate), tempfile.TemporaryDirectory() as tmp:
                root = pathlib.Path(tmp)
                saved = root / 'evidence' / 'local'
                saved.mkdir(parents=True)
                with tarfile.open(saved / 'fixture.tar.gz', 'w:gz') as tar:
                    for name, data in [('archive/item', b'original'), (duplicate, b'overwrite')]:
                        info = tarfile.TarInfo(name)
                        info.size = len(data)
                        tar.addfile(info, io.BytesIO(data))
                # Bind validation is a separate stage; exercise the actual
                # tar replay path without fabricating a passing source receipt.
                with patch('evidence.verify'), patch('evidence.inspect_archive') as inspect:
                    with self.assertRaisesRegex(ValueError, 'duplicate replay fixture member'):
                        replay(root)
                    inspect.assert_not_called()

    def test_unique_fixture_paths_reach_inspection(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            saved = root / 'evidence' / 'local'
            saved.mkdir(parents=True)
            with tarfile.open(saved / 'fixture.tar.gz', 'w:gz') as tar:
                info = tarfile.TarInfo('archive/item')
                info.size = 3
                tar.addfile(info, io.BytesIO(b'yes'))
            def inspect(path, exhaustive):
                self.assertTrue(exhaustive)
                self.assertEqual((path / 'item').read_bytes(), b'yes')
                return {'status': 'inspected'}
            with patch('evidence.verify'), patch('evidence.inspect_archive', side_effect=inspect):
                self.assertEqual(replay(root), {'status': 'inspected'})


class EvidenceFreezeTests(unittest.TestCase):
    def test_rejected_freeze_preserves_the_prior_receipt(self):
        for missing_member in (True, False):
            with self.subTest(missing_member=missing_member):
                with tempfile.TemporaryDirectory() as temporary:
                    root = pathlib.Path(temporary)
                    built = root/'build'/'evidence'
                    saved = root/'evidence'/'local'
                    built.mkdir(parents=True)
                    saved.mkdir(parents=True)
                    (root/'source.txt').write_text('unchanged source')
                    (saved/'acceptance.json').write_bytes(b'prior report')
                    (saved/'binding.json').write_bytes(b'prior binding')
                    before = {p.name: p.read_bytes() for p in saved.iterdir()}
                    (built/'source-manifest.json').write_text(json.dumps(source_manifest(root)))
                    (built/'acceptance.json').write_text(json.dumps({'status': 'failed'}))
                    if not missing_member:
                        for name in set(REQUIRED) - {'source-manifest.json', 'acceptance.json'}:
                            (built/name).write_bytes(b'candidate')
                        (built/'commands').mkdir()
                        (built/'oracles').mkdir()
                    expected = 'missing acceptance artifact' if missing_member else 'acceptance status is not passed'
                    with self.assertRaisesRegex(ValueError, expected):
                        freeze(root)
                    self.assertEqual({p.name: p.read_bytes() for p in saved.iterdir()}, before)


class EvidenceRejectionTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix='cairn-evidence-negative-')
        self.root = pathlib.Path(self.temporary.name)
        for relative in source_manifest(ROOT):
            target = self.root/relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT/relative, target)
        shutil.copytree(ROOT/'evidence', self.root/'evidence')
        self.saved = self.root/'evidence'/'local'

    def tearDown(self):
        self.temporary.cleanup()

    def rebind_artifact(self, name):
        path = self.saved/'binding.json'
        binding = json.loads(path.read_text())
        binding['files'][name] = sha((self.saved/name).read_bytes())
        path.write_text(json.dumps(binding))

    def test_source_edit_rejects(self):
        source = self.root/'src'/'cairn'/'errors.nim'
        source.write_bytes(source.read_bytes()+b'\n')
        with self.assertRaisesRegex(ValueError, 'source binding is stale'):
            verify(self.root)

    def test_artifact_edit_rejects(self):
        path = self.saved/'campaign.json'
        path.write_bytes(path.read_bytes()+b' ')
        with self.assertRaisesRegex(ValueError, 'artifact checksum mismatch'):
            verify(self.root)

    def test_missing_raw_evidence_rejects(self):
        (self.saved/'commands.tar.gz').unlink()
        with self.assertRaises((ValueError,OSError)):
            verify(self.root)

    def test_rechecksummed_wrong_raw_member_gets_diagnostic(self):
        path = self.saved / 'commands.tar.gz'
        raw = unpacked(path)
        member = next(iter(raw))
        raw['wrong-name'] = raw.pop(member)
        with tempfile.TemporaryDirectory() as temporary:
            folder = pathlib.Path(temporary)
            for name, data in raw.items():
                (folder / name).write_bytes(data)
            packed(folder, path)
        self.rebind_artifact('commands.tar.gz')
        # Test this validation stage independently of a stale checked-in
        # receipt. The normal acceptance target regenerates the actual source.
        manifest = json.loads((self.saved / 'source-manifest.json').read_text())
        with patch('evidence.source_manifest', return_value=manifest):
            with self.assertRaisesRegex(ValueError, 'raw command output member mismatch'):
                verify(self.root)

    def test_rechecksummed_false_count_rejects(self):
        path = self.saved/'acceptance.json'
        report = json.loads(path.read_text())
        report['counts']['independent_decodes'] += 1
        path.write_text(json.dumps(report))
        self.rebind_artifact('acceptance.json')
        with self.assertRaisesRegex(ValueError, 'oracle decode count mismatch'):
            verify(self.root)

    def test_rechecksummed_smaller_workload_rejects(self):
        path = self.saved/'campaign.json'
        campaign = json.loads(path.read_text())
        campaign['erasure_cases'] -= 1
        path.write_text(json.dumps(campaign))
        self.rebind_artifact('campaign.json')
        with self.assertRaisesRegex(ValueError, 'campaign workload differs'):
            verify(self.root)

    def test_rechecksummed_raw_output_edit_rejects(self):
        path = self.saved/'commands.tar.gz'
        raw = unpacked(path)
        first = sorted(raw)[0]
        raw[first] += b'changed'
        with tarfile.open(path,'w:gz') as tar:
            for name, data in sorted(raw.items()):
                info = tarfile.TarInfo(name)
                info.size = len(data)
                tar.addfile(info,io.BytesIO(data))
        self.rebind_artifact('commands.tar.gz')
        with self.assertRaisesRegex(ValueError, 'raw command digest mismatch'):
            verify(self.root)

    def test_rechecksummed_crash_count_edit_rejects(self):
        path = self.saved/'commands.json'
        commands = json.loads(path.read_text())
        next(command for command in commands if command['exit']==-9)['exit'] = 0
        path.write_text(json.dumps(commands))
        self.rebind_artifact('commands.json')
        with self.assertRaisesRegex(ValueError, 'SIGKILL case count mismatch'):
            verify(self.root)

    def test_disagreeing_debug_release_logs_reject(self):
        path = self.saved/'unit-debug.log'
        lines = path.read_text().splitlines(keepends=True)
        position = next(i for i,line in enumerate(lines) if '[OK]' in line)
        del lines[position]
        path.write_text(''.join(lines))
        self.rebind_artifact('unit-debug.log')
        with self.assertRaisesRegex(ValueError, 'debug/release suite count disagreement'):
            verify(self.root)


if __name__=='__main__':
    unittest.main()
