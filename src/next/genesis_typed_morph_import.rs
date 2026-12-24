//! Metadata-backed reconstruction from exact typed Morph exports.
//!
//! The canonical typed IR carries operations and signatures. Regenerate
//! target text and require exact equality before recovery. No code execution,
//! native binary decompilation, author identity or arbitrary source import.
#![forbid(unsafe_code)]
use super::{genesis_typed, genesis_typed_aux, genesis_typed_morph};
const MAX_TARGET: usize = 32 * 1024 * 1024;

pub fn import_verified(target_source: &str, ir: &str, language: &str) -> Result<String, String> {
    if !matches!(language, "c" | "rust" | "python" | "go") {
        return Err("Typed Morph metadata import: unsupported target".into());
    }
    if target_source.len() > MAX_TARGET {
        return Err("Typed Morph metadata import: target exceeds 32 MiB verification limit".into());
    }
    let module = genesis_typed::decode(ir).map_err(|why| {
        format!("Typed Morph metadata import: invalid canonical IR8 sidecar: {why}")
    })?;
    let regenerated = genesis_typed_morph::emit(&module, language)?;
    if regenerated.as_bytes() != target_source.as_bytes() {
        let first = regenerated
            .bytes()
            .zip(target_source.bytes())
            .position(|(a, b)| a != b)
            .unwrap_or(regenerated.len().min(target_source.len()));
        return Err(format!(
            "Typed Morph metadata import: target differs at byte {first}; unchanged export and its matching IR8 sidecar are required"
        ));
    }
    genesis_typed_aux::recover(&module).map_err(|why| {
        format!("Typed Morph metadata import: checked source reconstruction unavailable: {why}")
    })
}
