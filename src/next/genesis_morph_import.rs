//! Metadata-backed reconstruction from exact own Morph exports.
//!
//! This is not a C/Rust parser or native-code decompiler. A canonical DURIR
//! sidecar carries the information to reconstruct DUR; byte equality checks
//! that the sidecar regenerates exactly the given target text. Neither input
//! is executed. Equality is not a signature, provenance proof or security audit.

use super::{genesis, genesis_morph, genesis_recover};

// This is above the maximum emitted source for the bounded 256-KiB wire.
// Keep comparison bounded even for malicious API callers bypassing CLI reads.
const MAX_TARGET_BYTES: usize = 32 * 1024 * 1024;

/// Recover canonical DUR from an unchanged Morph C/Rust output and its
/// matching canonical .durir sidecar. Reject every target-side edit, even
/// whitespace and comments, rather than silently ignoring changes.
pub fn import_verified(target_source: &str, ir: &str, target: &str) -> Result<String, String> {
    if !matches!(target, "c" | "rust") {
        return Err("Morph import: unsupported target; use c or rust".into());
    }
    if target_source.len() > MAX_TARGET_BYTES {
        return Err("Morph import: target exceeds 32 MiB verification limit".into());
    }
    let module = genesis::decode(ir).map_err(|why| {
        format!(
            "Morph import: invalid canonical .durir sidecar; export the original DUR again: {why}"
        )
    })?;
    let regenerated = genesis_morph::emit(&module, target)?;
    if regenerated.as_bytes() != target_source.as_bytes() {
        let first = regenerated
            .bytes()
            .zip(target_source.bytes())
            .position(|(a, b)| a != b)
            .unwrap_or(regenerated.len().min(target_source.len()));
        return Err(format!(
            "Morph import: target does not exactly match the .durir sidecar at byte {first}; use the original unchanged export and its matching sidecar. Edited or arbitrary {target} source cannot be imported."
        ));
    }
    genesis_recover::recover(&module)
        .map_err(|why| format!("Morph import: checked DUR reconstruction unavailable: {why}"))
}
