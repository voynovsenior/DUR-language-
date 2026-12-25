# Controlled Genesis prerelease promotion

This workflow is deliberately dormant until the repository owner approves a
specific completed developer phase and pushes a **new** release/promotion.json
to the explicit release/dur-genesis-preview branch (workflow_dispatch on that
branch is an alternative if available). Do not merge a real promotion plan
into an ordinary development branch. The example contains invalid placeholders;
it cannot cause a release. No local/cloud publishing path is provided.

Copy the example, update phase and full target SHA, and enter the actual
successful run IDs for the phase-specific qualification, Rust frontend,
five native/provider workflows, CLI installers and Studio installers. All
runs must come from the **same phase branch and exact target commit** with
every recorded job concluded success. Enter six exact unexpired artifact IDs
from the two native installer runs: CLI bundles and separate Studio ZIP and
installer bundles for macOS ARM64 and Windows x64. No fallback to a previous
phase, expired artifact, nickname, skipped gate or approximate commit.

The job has only contents:write and actions:read, with checkout credentials
not persisted; the standard GitHub Actions token is passed to the authorized
promotion step only. Tests receive no token. The code checks commit, branch,
workflow paths, gate runs and jobs, exact artifact IDs and SHA-256 digests;
downloads authenticated metadata and unauthenticated signed storage content;
validates bounded safe outer ZIP contents and each inner installer/ZIP checksum,
receipt lineage, native installed smoke status and historical CLI manifest.
The CI artifact digests are integrity evidence, not signatures.

Only after all checks pass, the workflow confirms that the new tag
genesis-v3.0.0-dev-phaseNN and corresponding release do not exist. It creates
an experimental **draft prerelease** targeted to the exact qualified SHA,
uploads assets without overwrite, reads back every uploaded digest and size,
and publishes the prerelease only after the complete asset set matches.
A failed upload or validation leaves a draft for manual inspection; rerun
will refuse an existing release or tag. No automatic deletion or clobber.
After publish the tag is checked to refer to the qualified commit. No stable
status, publisher signature or notarization is asserted. This workflow does
not itself certify other platforms, hardware, or future features.

The release artifact includes the original portable ZIPs, actual native
installer files and associated JSON receipts/sha256 sidecars. It also includes
a RELEASE-PROMOTION.json listing exact inputs and content hashes. Linux and
Intel macOS release assets are not promoted by this particular workflow; add
separate verified rules before expanding the release scope.
