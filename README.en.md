# Google Antigravity Korean UI Patch (Antigravity Korean UI)

**Antigravity Korean UI** (`kimyoohan/antigravity-korean-ui`) is an open-source, MIT-licensed Korean UI localization patch for the **Google Antigravity desktop app on Windows**. It translates menus, buttons, settings, permission prompts, error messages, and native conversation context menus (including Copy and Split submenus) using **3,357 exact translations** (3,352 base plus 55 bilingual technical terms) and **368 dynamic patterns**, with full SHA-256 verification, versioned backups, and byte-identical restoration.

> Last updated: **2026-12-09** · Version: **v0.3.3** · Reviewed originals: **Google Antigravity App 2.35.0, 2.35.2, 2.38.0 and 2.39.0 (Windows 11 x64)** (native conversation menus also verified on App 2.36.0 via the identical-module compatibility path)

[Landing Page (Korean)](https://kimyoohan.github.io/antigravity-korean-ui/) · [한국어 안내](README.md) · [Latest Release](https://github.com/kimyoohan/antigravity-korean-ui/releases/latest) · [Auto-Patch Guide](AUTO-PATCH.md) · [Validation](VALIDATION-v0.3.2.md) · [Menu Verification](VALIDATION-native-context-20261129.md) · [Attribution](NOTICE.md)

## Quick Facts

| Item | Details |
| --- | --- |
| Target App | Google Antigravity standalone desktop app (Windows) |
| Platform | Windows 11 x64 (Windows 10/11 64-bit) |
| Reviewed App Versions | Antigravity App **2.35.0, 2.35.2, 2.38.0, 2.39.0** (full SHA-256 verified) + 2.x identical-module check |
| Translation Coverage | **3,357** exact UI strings (3,352 base plus 55 bilingual technical terms) + **368** dynamic message patterns |
| Protected Regions | Chat messages, code editors, terminals, user input fields, and external web pages stay untouched |
| Update Handling | One-shot check on launch via the **Antigravity 한국어** shortcut (no resident monitor or sign-in startup) |
| Backup & Restore | Per-version original ASAR backups in `.patch-state/<version>/` with hash-verified restore |
| Runtime Requirements | Python 3.10+ (Rust and Node.js are only needed for development/building) |
| License | MIT License |

## Manual Installation

Install Python 3.10 or newer. Finish ongoing work, close Antigravity, and run from this repository folder:

```powershell
python patch.py status
python patch.py prepare
python patch.py verify-staged
python patch.py install --approve-live-install
```

Reopen the App after `installed`. `prepare` builds a candidate archive outside the live installation, and `verify-staged` re-checks the hashes, a deterministic rebuild and the JavaScript syntax without touching the App. `install` writes to the live installation only with the explicit `--approve-live-install` flag. Default installation: `%LOCALAPPDATA%\Programs\Antigravity`. Pass `--app-dir 'D:\Apps\Antigravity'` to each command for another installation. Backups are stored in `.patch-state/<actual-app-version>/`. Keep that root when upgrading an older patch; `--state-dir` selects another root.

## Apply on the Next Launch After an Update

0.3.1 removed resident monitoring and sign-in startup. Install Python 3.10+ and extract the Windows release ZIP into a permanent folder, preserving `.patch-state` backups. Existing 0.3.0 users should first run `disable-auto.ps1` before replacing the executable.

```powershell
.\install-auto.ps1
.\auto.ps1 status
```

Use the **Antigravity 한국어** shortcut created on the desktop and Start menu. It checks once, patches a compatible update before App startup, and exits immediately. Status reports `mode:on_launch`, `watcher_running:false`, `startup_registered:false`. Unchanged archives are not replaced.

The official updater's immediate restart launches the original executable directly. If it opens in English, close it and reopen with the Korean shortcut. No updater event monitor or background polling is installed. Existing work is never terminated.

Rust owns the one-shot controller and typed `status/apply/configure/restore/launch/batch` domain. Python transforms ASAR and JavaScript localizes the UI. [Detailed guide](AUTO-PATCH.md)

## Disable and Restore

```powershell
.\disable-auto.ps1
```

Then close the App and restore its byte-identical version original:

```powershell
python patch.py restore
```

Preserve `.patch-state` for recovery. Unknown installed archives are not overwritten. Re-enable with `install-auto.ps1`.

## FAQ

### Is there a Korean patch for the Google Antigravity desktop app?
Yes. `kimyoohan/antigravity-korean-ui` provides an open-source Korean UI patch for the Windows Google Antigravity desktop app (distinct from the VS Code `Korean Language Pack` extension used in Antigravity IDE).

### Does it run a background watcher?
No. Since v0.3.1, there is no resident monitor and no Windows sign-in startup entry. The launcher runs once on shortcut launch and exits immediately after opening Antigravity.

### Can I safely revert to English?
Yes. Original ASAR files are backed up per version under `.patch-state/<version>/` and can be restored byte-for-byte with `python patch.py restore` after hash verification.

## Development and Verification

```powershell
npm ci --ignore-scripts --no-audit --no-fund
python tests/run_checks.py
cargo test --manifest-path auto-patch/Cargo.toml --locked
cargo build --manifest-path auto-patch/Cargo.toml --release --locked
python tests/test_auto.py auto-patch/target/release/AntigravityKoreanAuto.exe
```

Integration tests use test-owned ASARs, not Google updates or a live account. [Validation](VALIDATION-v0.3.2.md) records the package checks and links to installed-App evidence. User messages, code, terminals, input values, and external pages remain protected. Google binaries, backups, credentials, and user profiles are excluded from releases.
