# Changelog

## Unreleased

- Support the reviewed Windows x64 App 2.39.0 with its own original and module
  fingerprints, including the new `configureEditMenu` Edit lookup and
  `Toggle Developer Tools` menu item.
- Keep staging separate from the live installation: `prepare` now reports
  `prepared_isolated`, the new `verify-staged` re-checks the stored hashes, a
  deterministic rebuild and `node --check` on the three patched modules without
  touching the App, and `install` requires an explicit `--approve-live-install`.
- Pass `--approve-live-install` from the automatic launcher path so enabled
  automatic patching still applies compatible updates after an App upgrade.
- Add an optional bilingual technical-term overlay (55 entries) on top of the
  3,352-entry dictionary, for 3,357 exact translations in total. Drop the file
  to keep the previous pure-Korean wording.
- Add 2.39.0 regression tests for isolated staging, the approval gate, tampered
  archive rejection and byte-identical restore.

## 0.3.3 — 2026-12-06

- Support the reviewed Windows Antigravity App 2.38.0 archive by its full SHA-256.

## 0.3.2 — 2026-11-29

- Translate native conversation context menus, including Copy and Split submenus,
  by stable action IDs immediately before Electron displays them.
- Preserve user labels, action callbacks, shortcuts, enabled states and popup options.
- Keep a prepared patch upgrade retryable after an interrupted replacement without
  reporting that the candidate is installed.
- Normalize extended Windows executable paths when checking that the App is closed;
  retain the exclusive executable guard and deterministic ASAR rebuild.
- Verify the menus on installed App 2.36.0 and add native-menu and retry regressions.

## 0.3.1 — 2026-11-27

- Remove the resident monitor and Windows sign-in startup. The legacy `watch`
  command can no longer start a worker.
- Check once through the Korean launcher, apply compatible updates before App
  startup, and exit. Unchanged archives are not replaced.
- Add desktop and Start menu Korean shortcuts and a typed shared MCP `launch`
  command. Preserve other applications' shortcuts.
- Verify update-before-startup with a compiled test App, including disabled
  restore and no remaining launcher process.
- The official updater's direct automatic restart bypasses the shortcut; close
  and reopen via the Korean launcher when that happens.


## 0.3.0 — 2026-11-27

- Support reviewed App 2.35.2 and retain 2.35.0; immutable per-version backups.
- Add a Rust background monitor with Windows sign-in startup, typed CLI/MCP
  commands, dry runs, revision checks, a singleton lock and ordered batches.
- Detect stable App replacements; back up and prepare while open, then apply
  after natural exit. Never terminate user work.
- Opt-in module compatibility accepts Antigravity 2.x only when all three complete
  patch modules match reviewed fingerprints. Changed modules require review.
- Guard the executable during atomic replacement and rebuild candidates from
  verified backups. Detached workers do not inherit caller pipes or locks.
- Preserve the existing Python ASAR engine and JavaScript translation catalog.


## 0.2.1 — 2026-11-27

- Expanded to 3,352 exact translations and 368 dynamic patterns.
- Added permission-request questions, once/conversation/always allow choices,
  saved-rule and download labels, and the deny/write-in placeholder.
- Translated nine rich-text label templates around emphasized path/URL values
  without replacing DOM elements, event handlers or identifiers; retain repeated
  spaces inside path values.
- Handle React updates to individual scope fragments and highlighted values.
- Corrected “No” to “아니요”; added running states, file-change counts,
  older-message labels and disabled model/permission hints.
- Reproducible suite: 15 archive checks, 13 DOM checks and 6 native mock checks.
- Added an own-source visual fixture; installed and restarted App 2.35.0 and
  checked its connection and retained settings. Live permission approval was
  not performed. See VALIDATION-v0.2.1.md.

## 0.2.0 — 2026-11-27

- Expanded to 3,308 exact translations and 348 dynamic patterns.
- Translated permissions, model names and reasoning levels, status badges,
  settings, browser controls, plugin management, errors and accessibility text.
- Shared translation core for the renderer and native dialogs; preserved values,
  paths, callback results and updater action dispatch.
- Prevented repeated translation of already localized text and attributes.
- Added a previous-version upgrade regression test that preserves the original
  backup and allows a byte-identical restore.
- Reproducible public suite: 15 archive/install/upgrade checks, 8 DOM checks and
  6 mocked native checks. GitHub Actions runs the same suite without a live app.
- Inspected 11 screens in the installed App 2.35.0.

## 0.1.0 — 2026-11-26

- Korean catalog with 580 UI entries and selected dynamic message patterns
- Local preload translation and native menu label translation
- Korean UI font fallback
- Reviewed support for Windows x64 Antigravity App 2.35.0
- Original backup, preparation, atomic installation and restoration
- Exact-build checks, process preflight and operation locking
- Korean and English usage guides, attribution and validation record
- Automated archive and installation regression tests
