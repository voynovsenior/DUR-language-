# Genesis Studio native developer-preview installers

The normal native ZIP remains the first artifact. Only after its receipt and
native smoke succeed, CI can build a developer installer via native macOS
hdiutil (UDZO) or the official NSIS already furnished by the Windows-2022
GitHub runner. The input archive is pinned by commit, native platform, length,
SHA-256 and both compiler digests. Native installer CI runs an actual installed
application, both bundled compilers and the full existing Electron smoke.
Windows additionally compares every installed regular file with the input
payload and attempts a refused reinstall; the NSIS bootstrap can be 32-bit
while the independently checked payload is x64.

The macOS DMG is mounted read-only and copied with ditto to a new temporary
directory for the smoke, preserving app frameworks. For manual installation,
open the image and copy the contained preview folder to a new user-chosen
folder, keeping its examples and quick start beside the app. Existing builds
are not replaced. Windows installs the entire preview folder to a new per-user
directory (no admin rights, registry, autostart, or system PATH modification).
Run the executable inside that directory; to remove this preview, quit the app
and manually delete only the installed preview folder. This is intentionally a
minimal developer-preview installer, not an unattended updater.

No publisher signing or notarization is provided. macOS existing ad-hoc
codesign verification is not a trusted publisher signature. CI uploads
installer, SHA-256 and native-smoke receipt only if all gates pass. This does
not publish a GitHub Release or establish stable status. Hosts without NSIS or
hdiutil fail closed. Portable unit tests only exercise rejection and cleanup;
native installer execution is pending the actual CI runs.
