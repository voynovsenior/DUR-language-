#![forbid(unsafe_code)]

/// Version of the distributed DUR tool suite, independent of legacy crate ABI.
pub const SUITE_VERSION: &str = "2.1.5-dev";

pub mod diagnostic;
pub mod lexer;
pub mod ast;
pub mod parser;
pub mod protocol;
pub mod check;
pub fn compile(source: &str) -> Result<ast::Program, diagnostic::Error> {
    let tokens = lexer::lex(source)?;
    let program = parser::parse(&tokens)?;
    check::check(&program)?;
    Ok(program)
}

pub mod bytecode;

pub mod next;

pub mod ledger;
