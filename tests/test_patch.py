import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch as mock_patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import patch


def fixture_archive(version=patch.VERSION):
    files = {
        "package.json": json.dumps({"name": "antigravity", "version": version}).encode(),
        "dist/preload.js": b'"use strict";\n',
        "dist/menu.js": b"""
function configureEditMenu(appMenu) {
    return appMenu.items.find(item => item.label === 'Edit');
}
function configureViewZoomMenu(appMenu) {
    return appMenu.items.find(item => item.label === 'View');
}
function addItemToSubmenu(appMenu, submenuLabel) {
    return appMenu.items.find(item => item.label === submenuLabel);
}
function setup(menu) { electron_1.Menu.setApplicationMenu(menu); }
function update(menu) { electron_1.Menu.setApplicationMenu(menu); }
""",
        "dist/updater.js": b'''var MenuUpdateStep;
(function (MenuUpdateStep) {
MenuUpdateStep["CheckForUpdates"] = "Check for Updates";
MenuUpdateStep["CheckingForUpdates"] = "Checking for Updates...";
MenuUpdateStep["DownloadingUpdate"] = "Downloading Update...";
MenuUpdateStep["RestartToUpdate"] = "Restart to Update";
})(MenuUpdateStep || (exports.MenuUpdateStep = MenuUpdateStep = {}));
exports.updateActions = {
    [MenuUpdateStep.CheckForUpdates]: () => checkForUpdates(true),
    [MenuUpdateStep.CheckingForUpdates]: undefined,
    [MenuUpdateStep.DownloadingUpdate]: undefined,
    [MenuUpdateStep.RestartToUpdate]: () => void quitAndInstall(),
};
let installingUpdate = false;
''',
        "unchanged.txt": "원본 문서 Settings\n".encode("utf-8"),
    }
    header = {"files": {"package.json": {}, "dist": {"files": {"preload.js": {}, "menu.js": {}, "updater.js": {}}},
                        "unchanged.txt": {}, "external.bin": {"unpacked": True, "size": 5}}}
    for name, entry in patch.entries(header["files"]):
        if name in files:
            entry.update(offset="0", size=len(files[name]))
    return patch.write_archive(header, files)


class PatchTests(unittest.TestCase):
    def setUp(self):
        work = ROOT / ".test-work"
        work.mkdir(exist_ok=True)
        self.temporary = tempfile.TemporaryDirectory(dir=work)
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.app = self.root / "app"
        (self.app / "resources").mkdir(parents=True)
        (self.app / "Antigravity.exe").write_bytes(b"test-owned executable guard fixture")
        self.archive = self.app / "resources/app.asar"
        self.original = fixture_archive()
        self.archive.write_bytes(self.original)
        self.hash_mock = mock_patch.object(patch, "ORIGINAL_SHA256", patch.digest(self.original))
        self.hash_mock.start()
        self.addCleanup(self.hash_mock.stop)
        self.close_guard = mock_patch.object(patch, "require_closed_app")
        self.guard = self.close_guard.start()
        self.addCleanup(self.close_guard.stop)
        self.manager = patch.Patch(self.app, self.root / "state", approve_live_install=True)

    def test_round_trip_and_unpacked_metadata(self):
        header, files = patch.read_archive(self.original)
        rebuilt = patch.write_archive(header, files)
        new_header, new_files = patch.read_archive(rebuilt)
        self.assertEqual(files, new_files)
        self.assertEqual(header, new_header)
        self.assertEqual(new_header["files"]["external.bin"], {"unpacked": True, "size": 5})

    def test_build_changes_only_reviewed_files(self):
        patched, details = patch.build_patch(self.original)
        _, files = patch.read_archive(patched)
        self.assertGreaterEqual(details["translations"], 3267)
        self.assertGreaterEqual(details["patterns"], 321)
        self.assertEqual(set(details["changedFiles"]), {"dist/menu.js", "dist/preload.js", "dist/updater.js"})
        self.assertEqual(files["unchanged.txt"], "원본 문서 Settings\n".encode("utf-8"))
        self.assertIn(patch.MARKER, files["dist/preload.js"])
        self.assertNotIn(b"__KOREAN_TRANSLATIONS__", files["dist/preload.js"])
        self.assertNotIn(b"__KOREAN_PATTERNS__", files["dist/preload.js"])

    def test_damaged_archive_is_rejected(self):
        damaged = bytearray(self.original)
        damaged[-1] ^= 1
        with self.assertRaisesRegex(ValueError, "hash mismatch"):
            patch.read_archive(bytes(damaged))

    def test_unknown_version_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "Supported target"):
            patch.build_patch(fixture_archive("9.9.9"))
        self.assertFalse(self.manager.backup.exists())

    def test_unknown_build_is_rejected(self):
        header, files = patch.read_archive(self.original)
        files["unchanged.txt"] += b"changed"
        with self.assertRaisesRegex(ValueError, "reviewed build"):
            patch.build_patch(patch.write_archive(header, files))

    def test_apply_reapply_and_byte_identical_restore(self):
        self.manager.prepare()
        self.assertEqual(self.archive.read_bytes(), self.original)
        self.assertEqual(self.manager.install()["status"], "installed")
        self.assertEqual(self.manager.install()["status"], "already_installed")
        self.manager.prepare()
        self.assertEqual(self.manager.install()["status"], "already_installed")
        self.assertEqual(self.manager.restore()["status"], "restored")
        self.assertEqual(self.archive.read_bytes(), self.original)
        self.assertEqual(self.manager.restore()["status"], "already_original")

    def test_running_app_blocks_replacement(self):
        self.manager.prepare()
        self.guard.side_effect = ValueError("Close Antigravity")
        with self.assertRaisesRegex(ValueError, "Close Antigravity"):
            self.manager.install()
        self.assertEqual(self.archive.read_bytes(), self.original)

    def test_upgrade_from_previous_patch_keeps_original_backup(self):
        self.manager.prepare()
        header, legacy_files = patch.read_archive(self.original)
        legacy_files['dist/preload.js'] += b'\nwindow.__antigravityKoreanUI = true; // previous patch\n'
        legacy = patch.write_archive(header, legacy_files)
        previous_manifest = json.loads(self.manager.manifest.read_text('utf-8'))
        previous_manifest['patchedSHA256'] = patch.digest(legacy)
        self.manager.manifest.write_text(json.dumps(previous_manifest), encoding='utf-8')
        self.archive.write_bytes(legacy)
        result = self.manager.prepare()
        self.assertEqual(result['expectedInstalledSHA256'], patch.digest(legacy))
        self.assertNotEqual(result['patchedSHA256'], patch.digest(legacy))
        self.assertEqual(self.manager.backup.read_bytes(), self.original)
        self.assertEqual(self.manager.install()['status'], 'installed')
        self.assertEqual(self.archive.read_bytes(), self.manager.prepared.read_bytes())
        self.assertEqual(self.manager.restore()['status'], 'restored')
        self.assertEqual(self.archive.read_bytes(), self.original)

    def test_changed_target_is_preserved(self):
        self.manager.prepare()
        changed = fixture_archive("9.9.9")
        self.archive.write_bytes(changed)
        with self.assertRaisesRegex(ValueError, "changed after prepare"):
            self.manager.install()
        self.assertEqual(self.archive.read_bytes(), changed)

    def test_pending_upgrade_is_retryable_without_reporting_installed(self):
        self.manager.prepare()
        self.manager.install()
        installed = self.archive.read_bytes()
        with mock_patch.object(patch, "NATIVE_CONTEXT_MENU_HOOK", patch.NATIVE_CONTEXT_MENU_HOOK + "\n// updated native hook\n"), \
                mock_patch.object(patch, "source_digest", return_value="updated-source"):
            self.manager.prepare()
            self.assertNotEqual(self.manager.prepared.read_bytes(), installed)
            self.assertTrue(self.manager.status()["managedPatch"])
            self.assertFalse(self.manager.status()["patchCurrent"])
            with mock_patch.object(patch, "closed_app_guard", side_effect=ValueError("executable busy")):
                with self.assertRaisesRegex(ValueError, "busy"):
                    self.manager.install()
            self.assertEqual(self.archive.read_bytes(), installed)
            self.assertTrue(self.manager.status()["managedPatch"])
            self.assertFalse(self.manager.status()["patchCurrent"])
            self.manager.prepare()
            self.manager.install()
            self.assertTrue(self.manager.status()["patchCurrent"])
            self.manager.restore()
            self.assertEqual(self.archive.read_bytes(), self.original)

    def test_changed_target_during_preflight_is_preserved(self):
        self.manager.prepare()
        changed = fixture_archive("9.9.9")
        self.guard.side_effect = lambda _: self.archive.write_bytes(changed)
        with self.assertRaisesRegex(ValueError, "during the preflight"):
            self.manager.install()
        self.assertEqual(self.archive.read_bytes(), changed)

    def test_corrupted_backup_blocks_restore(self):
        self.manager.prepare()
        self.manager.install()
        installed = self.archive.read_bytes()
        self.manager.backup.write_bytes(b"corrupted")
        with self.assertRaisesRegex(ValueError, "backup hash mismatch"):
            self.manager.restore()
        self.assertEqual(self.archive.read_bytes(), installed)

    def test_updated_app_blocks_restore(self):
        self.manager.prepare()
        self.manager.install()
        updated = fixture_archive("9.9.9")
        self.archive.write_bytes(updated)
        with self.assertRaisesRegex(ValueError, "changed or updated"):
            self.manager.restore()
        self.assertEqual(self.archive.read_bytes(), updated)

    def test_failed_replace_can_be_retried(self):
        self.manager.prepare()
        with mock_patch.object(patch.os, "replace", side_effect=PermissionError("busy")):
            with self.assertRaises(PermissionError):
                self.manager.install()
        self.assertEqual(self.archive.read_bytes(), self.original)
        self.assertFalse(list(self.archive.parent.glob("*.tmp")))
        self.assertEqual(self.manager.install()["status"], "installed")

    def test_concurrent_operations_are_rejected(self):
        with patch.operation_lock(self.manager.state_root):
            with self.assertRaises((ValueError, OSError)):
                self.manager.prepare()

    def test_app_upgrade_uses_separate_version_backup(self):
        self.manager.prepare()
        self.manager.install()
        old_backup = self.manager.backup.read_bytes()
        updated = fixture_archive("2.35.2")
        self.archive.write_bytes(updated)
        with mock_patch.dict(patch.REVIEWED_ORIGINALS, {"2.35.2": patch.digest(updated)}):
            next_patch = patch.Patch(self.app, self.root / "state", approve_live_install=True)
            self.assertEqual(next_patch.status()["version"], "2.35.2")
            self.assertFalse(next_patch.status()["backupAvailable"])
            next_patch.prepare()
            next_patch.install()
            self.assertEqual(self.manager.backup.read_bytes(), old_backup)
            self.assertEqual(next_patch.backup.read_bytes(), updated)
            next_patch.restore()
            self.assertEqual(self.archive.read_bytes(), updated)

    def test_structurally_compatible_upgrade_is_opt_in(self):
        _, files = patch.read_archive(self.original)
        profile = {name: patch.digest(files[name]) for name in patch.COMPATIBLE_MODULE_SHA256}
        updated = fixture_archive("2.36.0")
        self.archive.write_bytes(updated)
        with mock_patch.dict(patch.COMPATIBLE_MODULE_SHA256, profile, clear=True):
            with self.assertRaisesRegex(ValueError, "reviewed build"):
                patch.build_patch(updated)
            manager = patch.Patch(self.app, self.root / "state", allow_compatible=True, approve_live_install=True)
            self.assertTrue(manager.status()["compatibleModules"])
            self.assertEqual(manager.prepare()["compatibility"], "identical_patch_modules:2.35.x")
            manager.install()
            self.assertTrue(manager.status()["patchCurrent"])
            manager.restore()
            self.assertEqual(self.archive.read_bytes(), updated)

    def test_changed_patch_module_is_never_auto_accepted(self):
        header, files = patch.read_archive(self.original)
        profile = {name: patch.digest(files[name]) for name in patch.COMPATIBLE_MODULE_SHA256}
        files["package.json"] = json.dumps({"name": "antigravity", "version": "2.36.0"}).encode()
        files["dist/preload.js"] += b"// upstream changed\n"
        updated = patch.write_archive(header, files)
        self.archive.write_bytes(updated)
        with mock_patch.dict(patch.COMPATIBLE_MODULE_SHA256, profile, clear=True):
            manager = patch.Patch(self.app, self.root / "state", allow_compatible=True, approve_live_install=True)
            with self.assertRaisesRegex(ValueError, "reviewed build"):
                manager.prepare()
            self.assertEqual(self.archive.read_bytes(), updated)
            self.assertFalse(manager.backup.exists())

    def test_malicious_version_cannot_escape_backup_root(self):
        self.archive.write_bytes(fixture_archive("../../outside"))
        with self.assertRaisesRegex(ValueError, "identity or version"):
            patch.Patch(self.app, self.root / "state")

    def test_reprepared_candidate_is_required_after_source_change(self):
        self.manager.prepare()
        with mock_patch.object(patch, "source_digest", return_value="new-patch-source"):
            # Source metadata alone is not trusted: changing the generated bytes
            # must fail the deterministic rebuild, even with matching local hashes.
            header, files = patch.read_archive(self.manager.prepared.read_bytes())
            files["dist/preload.js"] += b"// tampered candidate\n"
            candidate = patch.write_archive(header, files)
            self.manager.prepared.write_bytes(candidate)
            manifest = json.loads(self.manager.manifest.read_text("utf-8"))
            manifest["patchedSHA256"] = patch.digest(candidate)
            self.manager.manifest.write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "current patch source"):
                self.manager.install()
        self.assertEqual(self.archive.read_bytes(), self.original)

    @unittest.skipUnless(shutil.which("node"), "Node.js is required for the syntax check")
    def test_generated_javascript_syntax(self):
        prepared, _ = patch.build_patch(self.original)
        _, files = patch.read_archive(prepared)
        for name in ("dist/menu.js", "dist/preload.js", "dist/updater.js"):
            target = self.root / Path(name).name
            target.write_bytes(files[name])
            result = subprocess.run(["node", "--check", str(target)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
