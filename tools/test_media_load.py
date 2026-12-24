"""Independent physical packet-byte accounting on an actual saved archive."""
import shutil
import tarfile
import tempfile
import unittest
from pathlib import Path

from oracle import inspect_archive

ROOT = Path(__file__).resolve().parents[1]


class MediaLoadTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        with tarfile.open(ROOT / "evidence/local/fixture.tar.gz") as archive:
            archive.extractall(self.tmp.name, filter="data")
        self.root = Path(self.tmp.name) / "archive"
        self.volumes = sorted((self.root / "volumes").iterdir())

    def oracle(self, volume):
        files = list(volume.rglob("*.cap"))
        return len(files), sum(p.stat().st_size for p in files)

    def test_equal_packet_counts_hide_different_bytes_and_corrupt_reads(self):
        small = sorted(self.volumes[0].rglob("*.cap"), key=lambda p: (p.stat().st_size, p.name))[:8]
        large = sorted(self.volumes[1].rglob("*.cap"), key=lambda p: (p.stat().st_size, p.name))[-8:]
        removed = {p.stem for p in small + large}
        for path in small + large:
            path.unlink()
        damaged = next(p for p in self.volumes[2].rglob("*.cap") if p.stem not in removed)
        raw = damaged.read_bytes()
        damaged.write_bytes(raw[:-1] + bytes([raw[-1] ^ 1]))
        report = inspect_archive(self.root)["media_load"]
        rows = report["volumes"]
        self.assertEqual(rows[0]["packets_read"], rows[1]["packets_read"])
        self.assertNotEqual(rows[0]["bytes_read"], rows[1]["bytes_read"])
        for row, volume in zip(rows, self.volumes):
            count, size = self.oracle(volume)
            self.assertEqual((row["packets_read"], row["bytes_read"]), (count, size))
            self.assertTrue(row["present"])
            self.assertEqual(row["valid_packets"] + row["invalid_packets"], count)
            self.assertEqual(row["valid_bytes"] + row["invalid_bytes"], size)
        self.assertEqual(rows[2]["invalid_packets"], 1)
        self.assertEqual(rows[2]["invalid_bytes"], len(raw))
        self.assertEqual(report["total_packets_read"], sum(row["packets_read"] for row in rows))
        self.assertEqual(report["total_bytes_read"], sum(row["bytes_read"] for row in rows))
        self.assertGreater(report["max_to_mean"]["bytes_read"], report["max_to_mean"]["packets_read"])

    def test_duplicate_media_index_cannot_double_count_physical_reads(self):
        shutil.copytree(self.volumes[0], self.root / "volumes" / "duplicate")
        with self.assertRaisesRegex(ValueError, "duplicate volume index"):
            inspect_archive(self.root)

    def test_missing_volume_is_not_zero_work_available_media(self):
        shutil.rmtree(self.volumes[0])
        report = inspect_archive(self.root)["media_load"]
        self.assertEqual(report["missing_volumes"], [0])
        self.assertFalse(report["volumes"][0]["present"])
        self.assertEqual(report["volumes"][0]["bytes_read"], 0)
        self.assertEqual(report["max_to_mean"]["bytes_read"], 1.0)
        self.assertEqual(report["present_volumes"], 5)


if __name__ == "__main__":
    unittest.main()
