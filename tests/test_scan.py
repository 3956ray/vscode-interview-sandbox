import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scanner"))
import audit
import watch


class AuditTests(unittest.TestCase):
    def setUp(self):
        self.report = {"gaps": [], "findings": [], "checked_packages": []}

    def test_nested_install_and_locs(self):
        files = {"repo/sub/package.json": b'{\n"scripts":{"postinstall":"node setup.js"}}',
                 "repo/package-lock.json": b'{}',
                 "repo/sub/setup.js": b'// inspect ~/.config/solana\n// fetch is mentioned too'}
        audit.findings(files, self.report)
        self.assertFalse(self.report["gaps"])
        self.assertTrue(any("sub/package.json:2" in x for x in self.report["findings"]))
        self.assertTrue(any("setup.js:1" in x for x in self.report["findings"]))

    def test_missing_lock_and_bad_manifest(self):
        audit.findings({"repo/package.json": b"["}, self.report)
        self.assertEqual(2, len(self.report["gaps"]))

    def test_no_special_file_read(self):
        with tempfile.TemporaryDirectory() as root:
            folder = Path(root)
            (folder / ".git").mkdir()
            (folder / "one.js").symlink_to("/etc/passwd")
            os.mkfifo(folder / "pipe.js")
            rev, files, gaps, repos = watch.snapshot(folder, True)
            self.assertEqual({}, files)
            self.assertEqual(2, len(gaps))
            self.assertEqual(["."], repos)
            (folder / "real.js").write_text("const x=1")
            self.assertNotEqual(rev, watch.snapshot(folder)[0])

    def test_never_download_custom_url(self):
        for url in ("http://localhost/evil", "https://registry.npmjs.org@example.org/pkg.tgz"):
            with self.assertRaises(ValueError):
                audit.inspect_tarball({"resolved": url}, 0)

    def test_known_malware_and_advisory(self):
        document = {"results": [{"packages": [{"package": {"name": "fixture", "version": "1"},
                    "vulnerabilities": [{"id": "MAL-fixture"}, {"id": "GHSA-fixture"}]}]}]}
        with mock.patch.object(audit.subprocess, "run", return_value=mock.Mock(
                returncode=1, stdout=json.dumps(document))):
            hits = audit.advisories("repo/package-lock.json", b"{}", self.report)
        self.assertEqual({("fixture", "1")}, hits)
        self.assertEqual(["已知恶意包", "已知漏洞"], [s.split()[0] for s in self.report["findings"]])

    def test_missing_db_partial(self):
        files = {"repo/pnpm-lock.yaml": b"{}"}
        with mock.patch.object(audit, "DATABASE", Path("/nonexistent-osv-fixture")):
            audit.inspect_dependencies(files, self.report, lambda stage: None)
        self.assertTrue(any("数据库缺失" in x for x in self.report["gaps"]))


if __name__ == "__main__":
    unittest.main()
