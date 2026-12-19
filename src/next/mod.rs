//! Experimental typed native compiler. The original DUR0 pipeline remains unchanged.

mod ast;
mod builtins;
mod check;
mod emit;
mod parse;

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
