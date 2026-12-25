# Genesis CLI native installers — developer preview

The dedicated native installer workflow preserves the historical reproducible
Genesis ZIP schema. Its verifier validates the ZIP inventory, exact commit and
checksum on the matching platform; a separate locally built legacy dur is
added to a new installer inventory without changing the historical ZIP.
The installer carries both commands in bin/ plus the original examples and
documentation, together with a separate combined INSTALLER-MANIFEST.json.
The full installed file hashes are checked before and after the existing
actual check/build/run and Genesis typed CLI smoke.

Native macOS ARM64 uses hdiutil and read-only DMG mounting, ditto copy and
codesign verification of the original native (normally ad-hoc) executables.
Native Windows x64 uses installed NSIS and an isolated per-user directory; no
privilege escalation, PATH, registry or auto-update. Existing installation
directories are refused. Installer, checksum, receipt and original ZIP are
uploaded only after actual installed execution succeeds. Windows bootstrap
may be PE32, but both compiler payloads are x64. No stable release, publisher
signature, notarization or ARM64 Windows / Intel macOS artifact is asserted.

Open the DMG and copy its contents to a new dedicated directory. On Windows,
run the installer and choose a new directory. Use the commands in bin/ from
a terminal. To remove the preview, delete only its dedicated folder after
closing its processes. This does not install a global shell command.

The Linux portable tests exercise fail-closed paths; they do not prove native
installer execution. Only successful native CI receipts establish that.
