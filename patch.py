"""Version-checked Korean UI patch for the Windows Antigravity desktop app."""
import argparse
from contextlib import contextmanager
import copy
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile

VERSION = "2.35.0"
ORIGINAL_SHA256 = "99ff7f6cf1219f46c8437df65ca866e384836b5230adba8efd91b3152f823e15"
REVIEWED_ORIGINALS = {
    "2.35.2": "e057115571cf5085406d20f2427a5afac272b712ec84332c7157da0113d4b2d0",
    "2.38.0": "2c503f76478789fdb3eb6d50fbcaa679ce3ad953fe7ac2c08a93d368981ef192",
    "2.39.0": "5648860bfb7c4ed5fca02c94a1f5bc3b373efd906c9b91f11eeab5b605610677",
}
# These are the complete, unmodified 2.35.x modules, not snippets or loose anchors.
COMPATIBLE_MODULE_SHA256 = {
    "dist/preload.js": "2973a6bfd3154fd20c58cbb6643dbf0a5e0cc4fd8a5894c4496f3db5c6231475",
    "dist/menu.js": "a6cde959efd16f0c99bdcb66d2228445bb7b2f00d0cb5a51aa1df6a8d933db13",
    "dist/updater.js": "6f8dbba51f45894e06903f9a030ff6c292df6563573750fc1f777bed4238a429",
}
REVIEWED_MODULE_PROFILES = {
    "2.39.0": {
        "dist/preload.js": "6edfb708539bc6fcf06ac5547b4639fde69a34cd4685bb84e1ff754b7e307774",
        "dist/menu.js": "724dc8d6363560785a779a32d1347422fb141b1c06f9af9ed7cbe5e97370af4d",
        "dist/updater.js": "6f8dbba51f45894e06903f9a030ff6c292df6563573750fc1f777bed4238a429",
    },
}


def module_profiles():
    # Resolve the 2.35.x profile at call time: fixtures and the launcher
    # integration test replace COMPATIBLE_MODULE_SHA256 with their own modules.
    return {"2.35.x": COMPATIBLE_MODULE_SHA256, **REVIEWED_MODULE_PROFILES}


ROOT = Path(__file__).resolve().parent
MARKER = b"__antigravityKoreanUI"

NATIVE_DIALOG_HOOK = """
function koreanDialogOptions(options) {
    if (!options || typeof options !== 'object') return options;
    const localized = {...options};
    for (const key of ['title', 'message', 'detail', 'buttonLabel']) {
        if (typeof localized[key] === 'string') localized[key] = koreanNativeTranslate(localized[key]);
    }
    if (Array.isArray(localized.buttons)) localized.buttons = localized.buttons.map(text => typeof text === 'string' ? koreanNativeTranslate(text) : text);
    if (Array.isArray(localized.filters)) localized.filters = localized.filters.map(filter => ({...filter, name: typeof filter.name === 'string' ? koreanNativeTranslate(filter.name) : filter.name}));
    return localized;
}
if (electron_1.dialog) {
    for (const method of ['showMessageBox', 'showMessageBoxSync', 'showOpenDialog', 'showOpenDialogSync', 'showSaveDialog', 'showSaveDialogSync']) {
        const original = electron_1.dialog[method];
        if (typeof original !== 'function') continue;
        electron_1.dialog[method] = function(...args) {
            const hasWindow = typeof electron_1.BrowserWindow === 'function' && args[0] instanceof electron_1.BrowserWindow;
            const index = hasWindow || (args.length > 1 && args[1] && typeof args[1] === 'object') ? 1 : 0;
            if (index < args.length) args[index] = koreanDialogOptions(args[index]);
            return original.apply(this, args);
        };
    }
    const originalErrorBox = electron_1.dialog.showErrorBox;
    if (typeof originalErrorBox === 'function') electron_1.dialog.showErrorBox = function(title, content) {
        return originalErrorBox.call(this, koreanNativeTranslate(title), koreanNativeTranslate(content));
    };
}
"""

NATIVE_CONTEXT_MENU_HOOK = """
// IPC conversation menus are native Electron menus, outside the DOM translator.
// Match stable action IDs: user conversation/project/group names are not translated.
function localizeConversationContextMenu(menu, parent = '') {
    const actions = new Set(['rename', 'pin', 'mark-read', 'copy', 'split', 'archive', 'delete', 'restore']);
    for (const item of menu.items ?? []) {
        const id = item.id ?? '';
        const knownAction = parent === 'copy' ? /^copy-\\d+$/.test(id)
            : parent === 'split' ? /^split-\\d+$/.test(id) : actions.has(id);
        if (knownAction && typeof item.label === 'string') {
            const replacement = koreanMenuLabels[item.label];
            if (typeof replacement === 'string') item.label = replacement;
        }
        if (item.submenu && (id === 'copy' || id === 'split')) {
            localizeConversationContextMenu(item.submenu, id);
        }
    }
}
const koreanPopupPrototype = electron_1.Menu && electron_1.Menu.prototype;
if (koreanPopupPrototype && typeof koreanPopupPrototype.popup === 'function'
        && !koreanPopupPrototype.popup.__antigravityKoreanContextMenu) {
    const originalPopup = koreanPopupPrototype.popup;
    const localizedPopup = function(...args) {
        const ids = new Set((this.items ?? []).map(item => item.id));
        const conversationActions = ids.has('rename') && ids.has('copy')
            && (ids.has('mark-read') || ids.has('split'));
        const archivedActions = ids.has('restore') && ids.has('delete');
        if (conversationActions || archivedActions) localizeConversationContextMenu(this);
        return originalPopup.apply(this, args);
    };
    Object.defineProperty(localizedPopup, '__antigravityKoreanContextMenu', {value: true});
    koreanPopupPrototype.popup = localizedPopup;
}
"""


def digest(data):
    return hashlib.sha256(data).hexdigest()


def entries(tree, parent=""):
    for name, entry in tree.items():
        path = f"{parent}/{name}" if parent else name
        if "files" in entry:
            yield from entries(entry["files"], path)
        else:
            yield path, entry


def read_archive(raw):
    if len(raw) < 16:
        raise ValueError("ASAR header is truncated")
    size, header_size, payload_size, json_size = struct.unpack("<4I", raw[:16])
    if (size != 4 or payload_size + 4 != header_size
            or json_size > header_size - 8 or header_size + 8 > len(raw)):
        raise ValueError("Unexpected ASAR header")
    header = json.loads(raw[16:16 + json_size])
    files = {}
    for name, entry in entries(header["files"]):
        if "offset" not in entry:
            continue
        offset = int(entry["offset"])
        length = entry["size"]
        start = 8 + header_size + offset
        if offset < 0 or length < 0 or start + length > len(raw):
            raise ValueError(f"ASAR file has an invalid range: {name}")
        data = raw[start:start + length]
        integrity = entry.get("integrity")
        if integrity:
            if integrity.get("algorithm") != "SHA256" or digest(data) != integrity["hash"]:
                raise ValueError(f"ASAR file hash mismatch: {name}")
            block_size = integrity["blockSize"]
            if not isinstance(block_size, int) or block_size <= 0:
                raise ValueError(f"Invalid integrity block size: {name}")
            blocks = [digest(data[i:i + block_size]) for i in range(0, length, block_size)]
            if blocks != integrity["blocks"]:
                raise ValueError(f"ASAR block hash mismatch: {name}")
        files[name] = data
    return header, files


def write_archive(header, files):
    header = copy.deepcopy(header)
    offset = 0
    blobs = []
    for name, entry in entries(header["files"]):
        if name not in files:
            continue
        data = files[name]
        block_size = entry.get("integrity", {}).get("blockSize", 4194304)
        entry.update(offset=str(offset), size=len(data))
        entry["integrity"] = {
            "algorithm": "SHA256", "hash": digest(data), "blockSize": block_size,
            "blocks": [digest(data[i:i + block_size]) for i in range(0, len(data), block_size)],
        }
        offset += len(data)
        blobs.append(data)
    encoded = json.dumps(header, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    payload_size = (4 + len(encoded) + 3) & ~3
    header_pickle = struct.pack("<II", payload_size, len(encoded)) + encoded
    header_pickle += b"\0" * (payload_size - 4 - len(encoded))
    return struct.pack("<II", 4, len(header_pickle)) + header_pickle + b"".join(blobs)


def compatibility(original, files=None):
    if files is None:
        _, files = read_archive(original)
    package = json.loads(files["package.json"])
    version = package.get("version", "")
    identity = package.get("name") == "antigravity" and bool(re.fullmatch(r"2\.\d{1,5}\.\d{1,5}", version))
    reviewed = {VERSION: ORIGINAL_SHA256, **REVIEWED_ORIGINALS}
    exact = identity and digest(original) == reviewed.get(version)
    matched_profile = None
    if identity:
        for profile_name, expected_map in module_profiles().items():
            if all(digest(files.get(name, b"")) == expected for name, expected in expected_map.items()):
                matched_profile = profile_name
                break
    modules_match = matched_profile is not None
    return {
        "version": version,
        "reviewedBuild": exact,
        "compatibleModules": modules_match,
        "moduleProfile": matched_profile,
        "proof": "reviewed_build" if exact else f"identical_patch_modules:{matched_profile}" if modules_match else "unsupported",
    }


def load_dictionary(source_dir=ROOT):
    base = json.loads((source_dir / "locales/ko-KR.json").read_text("utf-8"))
    if not isinstance(base, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in base.items()):
        raise ValueError("Base translation dictionary keys and values must be strings")
    overlay_path = source_dir / "locales/ko-KR.bilingual-overlay.json"
    overlay_count = 0
    if overlay_path.is_file():
        overlay = json.loads(overlay_path.read_text("utf-8"))
        if not isinstance(overlay, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in overlay.items()):
            raise ValueError("Bilingual overlay keys and values must be strings")
        base.update(overlay)
        overlay_count = len(overlay)
    return base, overlay_count


def source_digest(source_dir=ROOT):
    names = (
        "patch.py",
        "ui-ko.js",
        "translation-core.js",
        "locales/ko-KR.json",
        "locales/ko-KR.patterns.json",
        "locales/ko-KR.bilingual-overlay.json",
    )
    chunks = []
    for name in names:
        p = source_dir / name
        if p.is_file():
            chunks.append(name.encode() + b"\0" + p.read_bytes() + b"\0")
    return digest(b"".join(chunks))


def build_patch(original, source_dir=ROOT, allow_compatible=False):
    header, original_files = read_archive(original)
    support = compatibility(original, original_files)
    package = json.loads(original_files["package.json"])
    if package.get("name") != "antigravity" or not re.fullmatch(r"2\.\d{1,5}\.\d{1,5}", support["version"]):
        raise ValueError("Supported target is a reviewed Antigravity App 2.x build for Windows x64")
    if not support["reviewedBuild"] and not (allow_compatible and support["compatibleModules"]):
        raise ValueError("The original ASAR differs from the reviewed build; no files were changed")
    if MARKER in original_files["dist/preload.js"]:
        raise ValueError("The input archive already has a Korean patch")

    dictionary, overlay_count = load_dictionary(source_dir)
    patterns = json.loads((source_dir / "locales/ko-KR.patterns.json").read_text("utf-8"))
    if not isinstance(patterns, list) or any(
            not isinstance(p, dict) or not isinstance(p.get("source"), str)
            or not isinstance(p.get("target"), str) for p in patterns):
        raise ValueError("Translation patterns must contain string source and target fields")

    template = (source_dir / "ui-ko.js").read_text("utf-8")
    for placeholder in ("__KOREAN_TRANSLATIONS__", "__KOREAN_PATTERNS__", "__KOREAN_TRANSLATOR_CORE__"):
        if template.count(placeholder) != 1:
            raise ValueError(f"Placeholder {placeholder} is missing or duplicated")
    core = (source_dir / "translation-core.js").read_text("utf-8")
    ui_source = template.replace("__KOREAN_TRANSLATIONS__", json.dumps(dictionary, ensure_ascii=False))
    ui_source = ui_source.replace("__KOREAN_PATTERNS__", json.dumps(patterns, ensure_ascii=False))
    ui_source = ui_source.replace("__KOREAN_TRANSLATOR_CORE__", core)

    files = dict(original_files)
    files["dist/preload.js"] += ("\n" + ui_source).encode("utf-8")

    menu = files["dist/menu.js"].decode("utf-8")
    view_lookup = "item.label === 'View'"
    edit_lookup = "item.label === 'Edit'"
    submenu_lookup = "item.label === submenuLabel"
    menu_set = "electron_1.Menu.setApplicationMenu(menu);"
    if menu.count(view_lookup) != 1 or menu.count(submenu_lookup) != 1 or menu.count(menu_set) != 2:
        raise ValueError("The native menu source differs from the reviewed version")
    if support["version"] == "2.39.0" and menu.count(edit_lookup) != 1:
        raise ValueError("Expected configureEditMenu Edit lookup in 2.39.0 dist/menu.js")

    # "Toggle Developer Tools" is deliberately not required here: it only exists
    # in the optional bilingual overlay, and localizeNativeMenu leaves labels
    # without a translation untouched. Dropping the overlay therefore still
    # builds a patch (that one menu item stays in English) instead of failing.
    menu_words = (
        "File", "Edit", "View", "Window", "Help", "New Window", "Close Window", "Zoom In",
        "Zoom Out", "Actual Size", "Reset Zoom", "Toggle Full Screen",
        "Minimize", "Maximize", "Reload", "Force Reload", "Quit", "Exit", "Undo", "Redo",
        "Cut", "Copy", "Paste", "Select All", "Docs", "Connect to WSL", "Reopen Locally",
    )
    for key in menu_words:
        if key not in dictionary:
            raise ValueError(f"Missing required native menu translation: {key}")

    menu = menu.replace(view_lookup, "(item.label === 'View' || item.label === koreanMenuLabels.View)")
    if menu.count(edit_lookup) == 1:
        menu = menu.replace(edit_lookup, "(item.label === 'Edit' || item.label === koreanMenuLabels.Edit)")
    menu = menu.replace(submenu_lookup, "(item.label === submenuLabel || item.label === koreanMenuLabels[submenuLabel])")
    menu = menu.replace(menu_set, "localizeNativeMenu(menu);\n    " + menu_set)
    menu += "\nconst koreanMenuLabels = " + json.dumps(dictionary, ensure_ascii=False) + ";\n"
    menu += """
function localizeNativeMenu(menu) {
    for (const item of menu.items ?? []) {
        const replacement = koreanMenuLabels[item.label];
        if (replacement) item.label = replacement;
        if (item.submenu) localizeNativeMenu(item.submenu);
    }
}
"""
    files["dist/menu.js"] = menu.encode("utf-8")
    files["dist/menu.js"] += ("\n" + core + "\nconst koreanNativeTranslate = createKoreanTranslator(koreanMenuLabels, " + json.dumps(patterns, ensure_ascii=False) + ");\n" + NATIVE_DIALOG_HOOK + NATIVE_CONTEXT_MENU_HOOK).encode("utf-8")

    updater = files["dist/updater.js"].decode("utf-8")
    for name, english in (("CheckForUpdates", "Check for Updates"),
                          ("CheckingForUpdates", "Checking for Updates..."),
                          ("DownloadingUpdate", "Downloading Update..."),
                          ("RestartToUpdate", "Restart to Update")):
        original_line = f'MenuUpdateStep["{name}"] = "{english}";'
        if updater.count(original_line) != 1:
            raise ValueError("The native updater menu differs from the reviewed version")
        updater = updater.replace(original_line, f'MenuUpdateStep["{name}"] = ' + json.dumps(dictionary[english], ensure_ascii=False) + ';')
    files["dist/updater.js"] = updater.encode("utf-8")

    patched = write_archive(header, files)
    _, verified = read_archive(patched)
    changed = [name for name, data in verified.items() if data != original_files[name]]
    if set(changed) != {"dist/menu.js", "dist/preload.js", "dist/updater.js"}:
        raise ValueError(f"Unexpected changed files: {changed}")
    return patched, {
        "translations": len(dictionary),
        "bilingualOverlayEntries": overlay_count,
        "patterns": len(patterns),
        "verifiedFiles": len(verified),
        "changedFiles": sorted(changed),
        "compatibility": support["proof"],
        "patchSourceSHA256": source_digest(source_dir),
    }


def check_js_syntax_if_node_available(files):
    node_bin = shutil.which("node")
    if not node_bin:
        return {"nodeAvailable": False, "checked": []}
    checked = []
    with tempfile.TemporaryDirectory(prefix="ag_ko_nodecheck_") as tmpdir:
        for rel in ("dist/preload.js", "dist/menu.js", "dist/updater.js"):
            p = Path(tmpdir) / Path(rel).name
            p.write_bytes(files[rel])
            res = subprocess.run([node_bin, "--check", str(p)], capture_output=True, text=True, timeout=20)
            if res.returncode != 0:
                raise ValueError(f"JavaScript syntax check failed for {rel}: {res.stderr.strip()}")
            checked.append(rel)
    return {"nodeAvailable": True, "checked": checked}


def atomic_write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=path.name + ".", suffix=".tmp", delete=False) as handle:
        temporary = Path(handle.name)
        try:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        except BaseException:
            handle.close()
            temporary.unlink(missing_ok=True)
            raise
    try:
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


@contextmanager
def operation_lock(state_dir):
    state_dir.mkdir(parents=True, exist_ok=True)
    with (state_dir / ".operation.lock").open("a+b") as handle:
        handle.seek(0, os.SEEK_END)
        if handle.tell() == 0:
            handle.write(b"\0")
            handle.flush()
        handle.seek(0)
        if os.name == "nt":
            import msvcrt
            try:
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError as error:
                raise ValueError("Another patch operation is using this state folder") from error
        else:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            yield
        finally:
            handle.seek(0)
            if os.name == "nt":
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def require_closed_app(app_dir):
    if os.name != "nt":
        raise ValueError("Installing or restoring this release requires Windows")
    target = str((app_dir / "Antigravity.exe").resolve())
    if target.startswith("\\\\?\\"):
        target = target[4:]
    environment = dict(os.environ, ANTIGRAVITY_KO_TARGET=target)
    command = (
        "$ErrorActionPreference='Stop'; "
        "$running=Get-CimInstance Win32_Process -Filter \"Name='Antigravity.exe'\" | "
        "Where-Object { $processPath=$_.ExecutablePath; "
        "if($processPath -and $processPath.StartsWith('\\\\?\\')){$processPath=$processPath.Substring(4)}; "
        "$processPath -ieq $env:ANTIGRAVITY_KO_TARGET }; "
        "if($running){exit 10}; exit 0"
    )
    result = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
        env=environment, capture_output=True, timeout=20,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    if result.returncode == 10:
        raise ValueError("Close Antigravity before installing or restoring the patch")
    if result.returncode:
        raise ValueError("Could not verify that Antigravity is closed")


@contextmanager
def closed_app_guard(app_dir):
    """Deny opening the target executable while checking and replacing its ASAR."""
    if os.name != "nt":
        require_closed_app(app_dir)
        yield
        return
    import ctypes
    from ctypes import wintypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    create = kernel.CreateFileW
    create.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                       wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    create.restype = wintypes.HANDLE
    close = kernel.CloseHandle
    close.argtypes = [wintypes.HANDLE]
    close.restype = wintypes.BOOL
    executable = str((app_dir / "Antigravity.exe").resolve())
    # Share mode zero prevents a fresh CreateProcess from opening the image and
    # prevents an installer replacing this executable during the critical section.
    handle = create(executable, 0x80000000, 0, None, 3, 0x80, None)
    if handle == wintypes.HANDLE(-1).value:
        error = ctypes.get_last_error()
        raise ValueError(
            f"Close Antigravity before patching; could not exclusively guard its executable "
            f"(Windows error {error}: {ctypes.FormatError(error).strip()})"
        )
    try:
        require_closed_app(app_dir)
        yield
    finally:
        close(handle)


class Patch:
    def __init__(self, app_dir, state_dir, allow_compatible=False, approve_live_install=False):
        self.app_dir = app_dir.resolve()
        self.archive = self.app_dir / "resources/app.asar"
        _, files = read_archive(self.archive.read_bytes())
        package = json.loads(files["package.json"])
        self.version = package.get("version", "")
        if package.get("name") != "antigravity" or not re.fullmatch(r"\d{1,5}\.\d{1,5}\.\d{1,5}", self.version):
            raise ValueError("Invalid Antigravity package identity or version")
        self.allow_compatible = allow_compatible
        self.approve_live_install = approve_live_install
        self.state_root = state_dir.resolve()
        self.state_dir = self.state_root / self.version
        self.backup = self.state_dir / "original.asar"
        self.prepared = self.state_dir / "prepared.asar"
        self.manifest = self.state_dir / "manifest.json"

    def status(self):
        current = self.archive.read_bytes()
        _, files = read_archive(current)
        package = json.loads(files["package.json"])
        support = compatibility(current, files)
        previous = json.loads(self.manifest.read_text("utf-8")) if self.manifest.exists() else {}
        backup_ok = False
        if self.backup.exists():
            original = self.backup.read_bytes()
            original_support = compatibility(original)
            backup_ok = (digest(original) == previous.get("originalSHA256")
                         and original_support["version"] == self.version
                         and (original_support["reviewedBuild"] or original_support["compatibleModules"]))
        installed_patch = backup_ok and digest(current) == previous.get("patchedSHA256")
        # A failed/paused replacement leaves the previously installed patch in place.
        # Retain ownership of that exact recorded input, without reporting the new
        # candidate installed. install() still deterministically rebuilds and verifies it.
        pending_patch = (backup_ok and MARKER in files.get("dist/preload.js", b"")
                         and digest(current) == previous.get("expectedInstalledSHA256")
                         and self.prepared.is_file()
                         and digest(self.prepared.read_bytes()) == previous.get("patchedSHA256"))
        own_patch = installed_patch or pending_patch
        return {
            "version": package.get("version"), "sha256": digest(current),
            "supportedOriginal": support["reviewedBuild"],
            "compatibleModules": support["compatibleModules"], "compatibility": "managed_patch" if own_patch else support["proof"],
            "koreanPatchDetected": MARKER in files.get("dist/preload.js", b""),
            "backupAvailable": backup_ok, "managedPatch": own_patch,
            "patchCurrent": installed_patch and previous.get("patchSourceSHA256") == source_digest(),
            "stateDirectory": str(self.state_dir),
        }

    def prepare(self):
        with operation_lock(self.state_root):
            current = self.archive.read_bytes()
            original = current
            if self.manifest.exists() and self.backup.exists():
                previous = json.loads(self.manifest.read_text("utf-8"))
                if digest(current) in {previous["patchedSHA256"], previous.get("expectedInstalledSHA256")}:
                    original = self.backup.read_bytes()
            if compatibility(original)["version"] != self.version:
                raise ValueError("Installed app changed after prepare; start a new operation")
            patched, details = build_patch(original, allow_compatible=self.allow_compatible)
            if self.backup.exists() and self.backup.read_bytes() != original:
                raise ValueError("Existing backup differs from the reviewed original")
            if not self.backup.exists():
                atomic_write(self.backup, original)
            atomic_write(self.prepared, patched)
            manifest = {
                "version": self.version, "originalSHA256": digest(original),
                "expectedInstalledSHA256": digest(current), "patchedSHA256": digest(patched), **details,
            }
            atomic_write(self.manifest, json.dumps(manifest, indent=2).encode("utf-8"))
            return {"status": "prepared_isolated", "liveInstallationModified": False, **manifest}

    def verify_staged(self):
        if not (self.manifest.is_file() and self.backup.is_file() and self.prepared.is_file()):
            raise ValueError("Staged files not found; run 'prepare' first")
        manifest = json.loads(self.manifest.read_text("utf-8"))
        original = self.backup.read_bytes()
        prepared = self.prepared.read_bytes()
        live = self.archive.read_bytes()
        if digest(original) != manifest["originalSHA256"]:
            raise ValueError("Original backup SHA-256 mismatch")
        if digest(prepared) != manifest["patchedSHA256"]:
            raise ValueError("Prepared archive SHA-256 mismatch")
        _, orig_files = read_archive(original)
        _, prep_files = read_archive(prepared)
        changed = sorted(name for name, data in prep_files.items() if data != orig_files.get(name))
        if set(changed) != {"dist/menu.js", "dist/preload.js", "dist/updater.js"}:
            raise ValueError(f"Unexpected diff in staged archive: {changed}")
        rebuilt, _ = build_patch(original, allow_compatible=self.allow_compatible)
        if rebuilt != prepared:
            raise ValueError("Deterministic rebuild check failed")
        js_check = check_js_syntax_if_node_available(prep_files)
        return {
            "status": "staged_verified",
            "version": self.version,
            "liveArchiveUntouched": digest(live) == manifest["originalSHA256"],
            "originalSHA256": manifest["originalSHA256"],
            "preparedSHA256": manifest["patchedSHA256"],
            "changedFiles": changed,
            "deterministicRebuildOk": True,
            "jsSyntaxCheck": js_check,
        }

    def install(self):
        if not self.approve_live_install:
            raise ValueError("Live installation requires explicit approval flag: --approve-live-install")
        with operation_lock(self.state_root):
            manifest = json.loads(self.manifest.read_text("utf-8"))
            current_hash = digest(self.archive.read_bytes())
            if current_hash == manifest["patchedSHA256"]:
                return {"status": "already_installed", "version": self.version}
            if current_hash != manifest["expectedInstalledSHA256"]:
                raise ValueError("Installed app changed after prepare; installation was cancelled")
            patched = self.prepared.read_bytes()
            if digest(patched) != manifest["patchedSHA256"]:
                raise ValueError("Prepared patch hash mismatch")
            if digest(self.backup.read_bytes()) != manifest["originalSHA256"]:
                raise ValueError("Original backup hash mismatch")
            # Rebuild from the verified backup: a locally edited manifest cannot
            # turn an arbitrary prepared archive into an approved patch.
            expected, _ = build_patch(self.backup.read_bytes(), allow_compatible=self.allow_compatible)
            if expected != patched:
                raise ValueError("Prepared patch differs from the current patch source")
            read_archive(patched)
            with closed_app_guard(self.app_dir):
                if digest(self.archive.read_bytes()) != current_hash:
                    raise ValueError("App changed during the preflight check")
                atomic_write(self.archive, patched)
            return {"status": "installed", "version": self.version, "sha256": digest(patched)}

    def restore(self):
        with operation_lock(self.state_root):
            manifest = json.loads(self.manifest.read_text("utf-8"))
            current_hash = digest(self.archive.read_bytes())
            if current_hash == manifest["originalSHA256"]:
                return {"status": "already_original", "version": self.version}
            if current_hash != manifest["patchedSHA256"]:
                raise ValueError("The app has changed or updated; restore was cancelled")
            original = self.backup.read_bytes()
            if digest(original) != manifest["originalSHA256"]:
                raise ValueError("Original backup hash mismatch")
            support = compatibility(original)
            if (support["version"] != self.version
                    or not (support["reviewedBuild"] or support["compatibleModules"])):
                raise ValueError("Original backup hash mismatch")
            read_archive(original)
            with closed_app_guard(self.app_dir):
                if digest(self.archive.read_bytes()) != current_hash:
                    raise ValueError("App changed during the preflight check")
                atomic_write(self.archive, original)
            return {"status": "restored", "version": self.version, "sha256": digest(original)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["status", "prepare", "verify-staged", "install", "restore"])
    default_app = Path(os.environ.get("LOCALAPPDATA", ".")) / "Programs/Antigravity"
    parser.add_argument("--app-dir", type=Path, default=default_app, help="Folder containing Antigravity.exe and resources/")
    parser.add_argument("--state-dir", type=Path, default=ROOT / ".patch-state", help="Local backup and prepared-patch folder")
    parser.add_argument("--allow-compatible", action="store_true", help="Accept 2.x builds with reviewed module SHA-256 profile")
    parser.add_argument("--approve-live-install", action="store_true", help="Explicitly confirm writing patched app.asar to live install")
    args = parser.parse_args()
    action_map = {
        "status": "status",
        "prepare": "prepare",
        "verify-staged": "verify_staged",
        "install": "install",
        "restore": "restore",
    }
    try:
        mgr = Patch(args.app_dir, args.state_dir, args.allow_compatible, args.approve_live_install)
        result = getattr(mgr, action_map[args.action])()
    except (OSError, ValueError, KeyError, struct.error, subprocess.SubprocessError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
