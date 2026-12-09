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
        self.assertEqual({(True, "MAL-fixture"), (False, "GHSA-fixture")}, set(self.report["advisories"]))
        self.report.update(revision="abc", repos=["repo"])
        self.assertIn("已知恶意包：1 个包版本", watch.render(self.report).splitlines()[0])

    def test_empty_orphan_is_scoped_but_project_files_remain(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            project = root / "repo"
            (project / ".git").mkdir(parents=True)
            empty = '{"lockfileVersion": 3, "packages": {}}'
            for directory in (root, project):
                (directory / "package-lock.json").write_text(empty)
            ignored = []
            _, files, _, _ = watch.snapshot(root, True, ignored)
            self.assertEqual(["package-lock.json"], ignored)
            self.assertEqual(["repo/package-lock.json"], list(files))
            (root / "package-lock.json").write_text('{"packages":{"node_modules/x":{}}}')
            self.assertIn("package-lock.json", watch.snapshot(root, True)[1])

    def test_one_advisory_many_locations_and_capability_only(self):
        self.report.update(revision="abc", repos=["repo"], osv_checked={"a","b"},
                           capabilities={"ws@1": {"capability-network-outbound": {"a"}}})
        text = watch.render(self.report)
        self.assertTrue(text.startswith("未发现已知风险"))
        self.assertNotIn("先看这些", text)
        self.report["advisories"] = {(False, "GHSA-demo"): {"ws@1": {"b","a"}, "ws@2": {"b"}}}
        text = watch.render(self.report)
        self.assertEqual(1, text.count("GHSA-demo"))
        self.assertIn("ws@1 → a, b", text)
        self.assertIn("ws@2 → b", text)
        self.assertIn("漏洞公告：1", text.splitlines()[0])

    def test_partial_coverage_and_threat_rules_stay_visible(self):
        self.report.update(revision="abc", repos=["repo"], gaps=["repo/yarn.lock · OSV 失败"],
                           review_rules={"example@1": {"threat-process-hooks": {"repo/yarn.lock"}}})
        summary = watch.render(self.report)
        self.assertIn("检查不完整", summary.splitlines()[0])
        self.assertIn("已知恶意包：未评估", summary.splitlines()[0])
        self.assertIn("复核 · example@1", summary)
        self.assertIn("未覆盖 · repo/yarn.lock", summary)

    def test_malware_priority_and_advisory_severity_order(self):
        high, low, malware = (False, "H"), (False, "L"), (True, "MAL-test")
        self.report.update(revision="abc", repos=["repo"],
                           advisories={low: {"a@1": {"a"}}, high: {"z@1": {"a"}},
                                       malware: {"m@1": {"a"}}},
                           severity={high: {"HIGH"}, low: {"LOW"}})
        top = watch.render(self.report).split("先看这些（最多三项）")[1].split("公告详情")[0]
        self.assertLess(top.index("MAL-test"), top.index("z@1"))
        self.assertLess(top.index("z@1"), top.index("a@1"))

    def test_missing_db_partial(self):
        files = {"repo/pnpm-lock.yaml": b"{}"}
        with mock.patch.object(audit, "DATABASE", Path("/nonexistent-osv-fixture")):
            audit.inspect_dependencies(files, self.report, lambda stage: None)
        self.assertTrue(any("数据库缺失" in x for x in self.report["gaps"]))


if __name__ == "__main__":
    unittest.main()
