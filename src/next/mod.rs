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

use diagnostics::{Failure, Stage};
use std::path::Path;

fn check_program(program: &ast::Program) -> Result<(), Failure> {
    check::check(program).map_err(|message| Stage::Type.failure(message))?;
    ownership::check(program).map_err(|message| Stage::Ownership.failure(message))
}

/// Parse, resolve and type-check the supported DUR Next subset.
pub fn check(source: &str) -> Result<(), String> {
    let program = parse::parse(source)?;
    check_program(&program).map_err(|failure| failure.message)
}

/// Emit restricted safe Rust source after checking the DUR program.
pub fn emit_rust(source: &str) -> Result<String, String> {
    let program = parse::parse(source)?;
    check_program(&program).map_err(|failure| failure.message)?;
    Ok(emit::emit(&program))
}

/// Check the DUR front-end rules for a bounded, local multi-file project.
/// Includes the DUR byte-loan analysis; no host compiler or backend needed.
pub fn check_file(entry: &Path) -> Result<(), String> {
    check_file_with_stage(entry).map_err(|failure| failure.message)
}

fn check_file_with_stage(entry: &Path) -> Result<(), Failure> {
    let program = project::load(entry).map_err(|message| Stage::Load.failure(message))?;
    check_program(&program)
}

/// Emit safe Rust for a fully resolved local project.
pub fn emit_rust_file(entry: &Path) -> Result<String, String> {
    let program = project::load(entry)?;
    check_program(&program).map_err(|failure| failure.message)?;
    Ok(emit::emit(&program))
}

/// Render the DUR front-end diagnostic, including checked byte loans.
pub fn check_json_file(entry: &Path) -> (String, bool) {
    diagnostics::check_report(check_file_with_stage(entry))
}

/// Validate a local DUR package and report failures at the stage that raised them.
pub fn check_json_package(directory: &Path) -> (String, bool) {
    diagnostics::check_report(
        package_entry(directory)
            .map_err(|message| Stage::Project.failure(message))
            .and_then(|entry| check_file_with_stage(&entry)),
    )
}

/// Select the canonical entry of a validated local DUR package.
pub fn package_entry(directory: &Path) -> Result<std::path::PathBuf, String> {
    manifest::entry(directory)
}

/// Render an arbitrary validation result in the legacy format, without a DUR stage.
pub fn diagnostic_report(result: Result<(), String>) -> (String, bool) {
    diagnostics::legacy_report(result)
}
