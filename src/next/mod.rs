//! Experimental typed native compiler. The original DUR0 pipeline remains unchanged.

mod ast;
mod builtins;
mod check;
mod diagnostics;
mod emit;
mod manifest;
mod ownership;
mod parse;
mod project;

use std::path::Path;

fn check_program(program: &ast::Program) -> Result<(), String> {
    check::check(program)?;
    ownership::check(program)
}

/// Parse, resolve and type-check the supported DUR Next subset.
pub fn check(source: &str) -> Result<(), String> {
    let program = parse::parse(source)?;
    check_program(&program)
}

/// Emit restricted safe Rust source after checking the DUR program.
pub fn emit_rust(source: &str) -> Result<String, String> {
    let program = parse::parse(source)?;
    check_program(&program)?;
    Ok(emit::emit(&program))
}

/// Check the DUR front-end rules for a bounded, local multi-file project.
/// Includes the DUR byte-loan analysis; no host compiler or backend needed.
pub fn check_file(entry: &Path) -> Result<(), String> {
    let program = project::load(entry)?;
    check_program(&program)
}

/// Emit safe Rust for a fully resolved local project.
pub fn emit_rust_file(entry: &Path) -> Result<String, String> {
    let program = project::load(entry)?;
    check_program(&program)?;
    Ok(emit::emit(&program))
}

/// Render the DUR front-end diagnostic, including checked byte loans.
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
