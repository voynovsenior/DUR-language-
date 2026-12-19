//! Experimental typed native compiler. The original DUR0 pipeline remains unchanged.

mod ast;
mod builtins;
mod check;
mod diagnostics;
mod emit;
mod manifest;
mod parse;
mod project;

use std::path::Path;

/// Parse, resolve and type-check the supported DUR Next subset.
pub fn check(source: &str) -> Result<(), String> {
    let program = parse::parse(source)?;
    check::check(&program)
}

/// Emit restricted safe Rust source after checking the DUR program.
pub fn emit_rust(source: &str) -> Result<String, String> {
    let program = parse::parse(source)?;
    check::check(&program)?;
    Ok(emit::emit(&program))
}

/// Load a bounded, local multi-file project and type-check the resolved package.
pub fn check_file(entry: &Path) -> Result<(), String> {
    let program = project::load(entry)?;
    check::check(&program)
}

/// Emit safe Rust for a fully resolved local project.
pub fn emit_rust_file(entry: &Path) -> Result<String, String> {
    let program = project::load(entry)?;
    check::check(&program)?;
    Ok(emit::emit(&program))
}

/// Return one version-independent JSON diagnostic document and its success flag.
pub fn check_json_file(entry: &Path) -> (String, bool) {
    diagnostics::check_report(check_file(entry))
}

/// Select the canonical entry of a validated local DUR package.
pub fn package_entry(directory: &Path) -> Result<std::path::PathBuf, String> {
    manifest::entry(directory)
}

/// Render a CLI-level validation result in the compiler's diagnostic format.
pub fn diagnostic_report(result: Result<(), String>) -> (String, bool) {
    diagnostics::check_report(result)
}
