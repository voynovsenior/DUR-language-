# DUR Studio Genesis Preview: separate native package

Development packaging path for both the historical DUR compiler and Genesis
IR6. This is not a new stable compiler or the old Studio distribution.
The package app name and macOS bundle ID are distinct; it does not replace the
old installation or reuse its Electron user-data identity.

## Build and gate

On a matching native Mac ARM64 or Windows x64 host with the pinned Rust
1.100.1 toolchain, first compile both genuine native binaries. For example,
on Apple Silicon:

```sh
cargo build --locked --release --target aarch64-apple-darwin --bin dur --bin dur-genesis
python3 tools/release/studio_genesis_preview.py --platform macOS-arm64 \
  --legacy target/aarch64-apple-darwin/release/dur \
  --genesis target/aarch64-apple-darwin/release/dur-genesis \
  --commit "$(git rev-parse HEAD)" --out dist-studio-genesis
```

For Windows use target `x86_64-pc-windows-msvc`, both `.exe` binaries
and `--platform Windows-x64`. The packaging script reuses the established
historical packaging helpers for the upstream Electron 45.8.2 runtime,
checking the pinned official SHA-256 before extraction. It explicitly checks
native executable formats, bundles **both** compiler binaries at the fixed
trusted resource paths, and retains the Electron notices/license. macOS
signs both binaries and nested framework code ad hoc, then verifies the
bundle; no Apple Developer ID or notarization. Windows does not have a
DUR publisher signature.

The archive is staged privately, then extracted to a directory with spaces
in its path. Before publication the script verifies both extracted
compiler hashes against the post-signing staged bytes and runs:
- old DUR check/build/run -> 42;
- Genesis canonical IR6 output, VM result 7, C/Rust/Python export;
- normal Electron BrowserWindow with actual Run click, then actual Live
  Morph open, IR6 source editing, three target selections, invalid-source
  diagnostic/cleared output and panel close.

The packager requires the explicit UI marker `ok:genesis-ir6`; an old
Run-only `ok`, missing second compiler, failure or timeout cannot pass.
Neither archive nor observation files are published by this script until
all gates pass. Publication uses no-overwrite local links and creates
archive SHA-256 and a JSON native-host observation. If a target is
unsupported, does not have a desktop/session, or the upstream runtime cannot
be obtained, the build fails rather than substitutes a mock GUI.

Outputs:
`DUR-Studio-Genesis-3.0.0-dev-{macOS-arm64|Windows-x64}.zip`,
matching `.zip.sha256`, and `.json` observation. No GitHub Release upload.
The CI matrix `genesis-studio-preview.yml` is restricted to the
`dev/dur-3.0-genesis-phase15` staging branch and read-only contents.
It uploads only after extracted native UI validation. The historical
Studio package workflow and filenames remain unchanged.

## Tested vs pending

Linux host test results: existing 4 packaging tests plus 5 new package-layout,
native-header, no-clobber, extracted hash and *mocked marker rejection* test
groups passed. The new packager's compiler smoke was run against real local
Linux x86-64 compiler binaries (legacy 42; IR6 VM 7, three exports). The
existing Studio Node suite passed 9/9 with both real binaries.

## Actual Linux Electron headless desktop-path smoke

The native display server could not establish local listeners, but a second
verified runtime download succeeded. The official
[Electron v45.8.2 release](https://github.com/electron/electron/releases/tag/v45.8.2)
SHA-256 of Linux x64 ZIP was
`fac4e412c83c71d4fe78c098aba46486db84e76e7511bce28dfe914ee2c737a3`;
the downloaded bytes exactly matched the release's SHASUMS256.txt. We extracted
it, used the integrated preview injection helper to bundle the **exact phase15
Linux release binaries** and verified their staged bytes:

| Embedded binary | SHA-256 |
| --- | --- |
| dur | 9d0a27f2f330a2636966cc9d0006516de308e25d678b25da8170cc3a1da53e9a |
| dur-genesis | fc9ab8452d6ffb72da8e3841f884f61ac7e2bee67cd5ae81c26d917d3ead5c28 |

The official runtime loaded `resources/app` and both files from the packaged
resource paths, with no development compiler override. The actual command
(after staging in a fresh temporary directory) was equivalent to:

```sh
env -u DUR_COMPILER_PATH -u DUR_GENESIS_PATH \
  DUR_STUDIO_REQUIRE_GENESIS=1 DUR_STUDIO_SMOKE_RESULT="$WORK/phase15.result" \
  timeout 60 "$WORK/phase15-runtime/electron" --ozone-platform=headless \
  --user-data-dir="$WORK/phase15-profile" --dur-studio-smoke
```

Observed exit **0**, marker **ok:genesis-ir6**. The app ran its real BrowserWindow
renderer + IPC tests, old Run 42, C/Rust/Python Live Morph, invalid source
rejection/clear and close, without disabling the Electron sandbox. A separate
negative run withheld only the temporary bundled Genesis compiler and returned
exit **1** with explicit error `Required bundled Genesis compiler missing.`;
the compiler was then restored. GPU and D-Bus diagnostics were nonfatal in
the headless environment. This validates the app/runtime resource integration
on Linux headlessly; it does not demonstrate a visible desktop, GPU draw,
a macOS/Windows archive, personal Mac install or native Mac/Windows smoke.
Those actual artifacts still require the separate native CI runs.

## Phase17 extension (IR7)

New native preview workflow is guarded to the separate `dev/dur-3.0-genesis-phase17` branch. In addition to prior IR6, it requires real IR7 wire and VM22, C/Rust/Python export and `ok:genesis-ir7` extracted UI marker. An actual Linux headless temporary resource injection of both final debug binaries and official Electron45.8.2 passed exit0 with that new marker, sandbox on. Native Mac/Windows archive qualification must still pass separately. Phase15 Windows native archive previously succeeded; this new preview is not an update to an installed user's app until delivered and tested. [IR7 evidence](GENESIS-PHASE17-EVIDENCE.md).

## Phase21 locked project tests in Studio

Native build now requires marker `ok:genesis-dpm`, not any prior marker. The
staged preview includes a small example `example/studio-dpm-demo` with
`dur.project`, pure scalar source, and `dur.lock` generated by the actual
bundled Genesis executable. Before ZIP and again after extraction, run real
`project test` and verify exactly 2/2 passing tests and no file changes.

The real GUI gate performs old Run/Live Morph, picks a main-generated locked
temporary project, explicitly clicks test: 2/2 pass. A second trusted
temporary project gives 1/3 pass with a nonzero return and division trap;
cancel clears selection/results, close hides panel, all fixtures remain
byte-identical and no additional files are written. No renderer-provided
paths, arbitrary commands or implicit execution. Smoke's internally generated
fixtures are not a production path override. Linux headless Electron45.8.2
passed with the sandbox enabled and marker `ok:genesis-dpm`. Native
macOS/Windows must pass exact subsequent CI; earlier native previews do not
establish this new panel's platform behavior.

### Explicit typed IR8 Live Morph

The Live Morph profile selector routes C/Rust/Python/Go to an explicit typed CLI allowlist when selected. Legacy Run/DPM unchanged; no implicit fallback. Local real Electron Linux smoke `ok:genesis-ir8` passed. Native packaging must pass the same extracted-app smoke; no native stage23 result yet. [Evidence](GENESIS-PHASE23-EVIDENCE.md).

### Typed execution in Phase24

An explicit execution selector selects ordinary DUR or Genesis IR8 Bool
for Check/Run, including shortcuts. Typed Run uses the fixed nullary i64
main with bounded fuel and output, reports typed traps and never falls
back to legacy. The selected profile is visible in the transcript. The
older DPM UI still tests legacy projects; typed project commands are CLI
only. Native packager requires the real extracted-app marker
`ok:genesis-ir8-run`; Linux GUI testing is not macOS/Windows qualification.

### Phase25 typed DPM panel

The project-test panel now explicitly selects Legacy IR1–7 or Typed IR8
before selecting a directory. Changing profile invalidates the selection;
the main process binds the selected canonical directory to that profile and
invokes only the corresponding fixed CLI test command. No fallback or
project writes; stale results, cancellation and cross-profile lock mismatch
are rejected. Preview includes two genuinely locked 2/2 demos with
appropriate profile selectors. Native package requires marker
`ok:genesis-typed-dpm`. Typed source import is currently CLI only.

### Phase27: explicit Typed Import

A separate read-only panel allows either bounded typed source-only import
(C/Rust/Python/Go) or the exact unchanged generated source plus canonical
IR8 sidecar. Native file dialogs choose the paths independently; no renderer
path authority, no interpreter execution, no editor overwrite, no fallback.
Input is snapshotted from bounded regular files, source <=64 KiB, metadata
target <=2 MiB in Studio, sidecar <=256 KiB, output <=64 KiB, fixed CLI and
timeout. Closing/cancelling invalidates stale results. Native packager now
requires marker `ok:genesis-typed-import`. A Windows independent DPM test
fixture uses async canonical path just like the main/core; no production
path guard was loosened. Native rerun required.
