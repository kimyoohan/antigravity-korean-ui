import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch as mock_patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import patch


def fixture_2390_archive():
    files = {
        "package.json": json.dumps({"name": "antigravity", "version": "2.39.0"}).encode(),
        "dist/preload.js": b'"use strict";\nconst electron_1 = require("electron");\nelectron_1.contextBridge.exposeInMainWorld("agent", {})\n',
        "dist/menu.js": b"""
"use strict";
const electron_1 = require("electron");
function configureEditMenu(appMenu) {
    const editSubmenu = appMenu.items?.find((item) => item.label === 'Edit')?.submenu;
    return editSubmenu;
}
function configureViewZoomMenu(appMenu) {
    return appMenu.items?.find((item) => item.label === 'View');
}
function addItemToSubmenu(appMenu, submenuLabel, position, item) {
    const submenuItem = appMenu.items.find((item) => item.label === submenuLabel);
    return submenuItem;
}
function setupApplicationMenu(url) {
    const menu = electron_1.Menu.getApplicationMenu();
    configureEditMenu(menu);
    configureViewZoomMenu(menu);
    electron_1.Menu.setApplicationMenu(menu);
}
async function addWslConnectMenu(menu) {
    electron_1.Menu.setApplicationMenu(menu);
}
""",
        "dist/updater.js": (
            b'var MenuUpdateStep;\n'
            b'(function (MenuUpdateStep) {\n'
            b'MenuUpdateStep["CheckForUpdates"] = "Check for Updates";\n'
            b'MenuUpdateStep["CheckingForUpdates"] = "Checking for Updates...";\n'
            b'MenuUpdateStep["DownloadingUpdate"] = "Downloading Update...";\n'
            b'MenuUpdateStep["RestartToUpdate"] = "Restart to Update";\n'
            b'})(MenuUpdateStep || (exports.MenuUpdateStep = MenuUpdateStep = {}));\n'
        ),
        "unchanged.txt": "기존 설정 및 세션 보존\n".encode("utf-8"),
    }
    header = {
        "files": {
            "package.json": {},
            "dist": {"files": {"preload.js": {}, "menu.js": {}, "updater.js": {}}},
            "unchanged.txt": {},
        }
    }
    for name, entry in patch.entries(header["files"]):
        if name in files:
            entry.update(offset="0", size=len(files[name]))
    return patch.write_archive(header, files)


class Patch2390Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.app = self.root / "Antigravity"
        (self.app / "resources").mkdir(parents=True)
        (self.app / "Antigravity.exe").write_bytes(b"fixture")
        self.archive = self.app / "resources/app.asar"
        self.original = fixture_2390_archive()
        self.archive.write_bytes(self.original)
        self.p1 = mock_patch.dict(patch.REVIEWED_ORIGINALS, {"2.39.0": patch.digest(self.original)})
        self.p2 = mock_patch.object(patch, "require_closed_app")
        self.p1.start()
        self.p2.start()
        self.addCleanup(self.p1.stop)
        self.addCleanup(self.p2.stop)

    def test_isolated_prepare_verify_and_approval_gate(self):
        mgr = patch.Patch(self.app, self.root / "state")
        prep = mgr.prepare()
        self.assertEqual(prep["status"], "prepared_isolated")
        self.assertFalse(prep["liveInstallationModified"])
        self.assertEqual(self.archive.read_bytes(), self.original)

        verified = mgr.verify_staged()
        self.assertEqual(verified["status"], "staged_verified")
        self.assertTrue(verified["liveArchiveUntouched"])
        self.assertEqual(set(verified["changedFiles"]), {"dist/menu.js", "dist/preload.js", "dist/updater.js"})
        self.assertTrue(verified["jsSyntaxCheck"]["nodeAvailable"])
        self.assertEqual(len(verified["jsSyntaxCheck"]["checked"]), 3)

        # Verify Edit lookup + bilingual overlay inside prepared archive
        _, staged_files = patch.read_archive(mgr.prepared.read_bytes())
        menu_src = staged_files["dist/menu.js"].decode("utf-8")
        self.assertIn("item.label === koreanMenuLabels.Edit", menu_src)
        self.assertIn("개발자 도구 전환 (Developer Tools)", menu_src)
        self.assertIn("MCP 도구 (MCP Tools)", staged_files["dist/preload.js"].decode("utf-8"))

        # Install without explicit approval flag must be rejected
        with self.assertRaisesRegex(ValueError, "approve-live-install"):
            mgr.install()
        self.assertEqual(self.archive.read_bytes(), self.original)

        # Approved install + byte-identical restore
        mgr_approved = patch.Patch(self.app, self.root / "state", approve_live_install=True)
        self.assertEqual(mgr_approved.install()["status"], "installed")
        self.assertEqual(mgr_approved.restore()["status"], "restored")
        self.assertEqual(self.archive.read_bytes(), self.original)

    def test_tampered_asar_rejected(self):
        damaged = bytearray(self.original)
        damaged[-1] ^= 1
        with self.assertRaisesRegex(ValueError, "hash mismatch"):
            patch.read_archive(bytes(damaged))


if __name__ == "__main__":
    unittest.main()
