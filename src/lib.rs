#![forbid(unsafe_code)]
pub mod diagnostic;
pub mod lexer;
pub mod ast;
pub mod parser;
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
