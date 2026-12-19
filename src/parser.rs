use crate::{ast::*, diagnostic::Error, lexer::{Kind, Token}};
struct Parser<'a> { tokens: &'a [Token], pos: usize, nodes: Vec<Node> }
impl Parser<'_> {
    fn peek(&self) -> Result<&Token, Error> {
        self.tokens.get(self.pos).ok_or(Error::new(0, "unexpected EOF"))
    }
    fn take(&mut self) -> Result<Token, Error> {
        let t = self.peek()?.clone(); self.pos += 1; Ok(t)
    }
    fn expect(&mut self, kind: Kind) -> Result<(), Error> {
        let t = self.take()?;
        if t.kind == kind { Ok(()) } else { Err(Error::new(t.offset, "unexpected token")) }
    }
    fn word(&mut self, s: &str) -> Result<(), Error> { self.expect(Kind::Name(s.into())) }
    fn sym(&mut self, c: u8) -> Result<(), Error> { self.expect(Kind::Symbol(c)) }
    fn ty(&mut self) -> Result<(), Error> {
        let t = self.take()?;
        if matches!(&t.kind, Kind::Name(n) if n == "int" || n == "int64") { Ok(()) }
        else { Err(Error::new(t.offset, "expected int type")) }
    }
    fn node(&mut self, expr: Expr, offset: usize) -> ExprId {
        let id = self.nodes.len(); self.nodes.push(Node { expr, offset }); id
    }
    fn expr(&mut self, min: u8, depth: u8) -> Result<ExprId, Error> {
        if depth >= 64 { return Err(Error::new(self.peek()?.offset, "nesting limit")); }
        let t = self.take()?;
        let mut lhs = match t.kind {
            Kind::Int(n) => self.node(Expr::Int(n), t.offset),
            Kind::Name(n) => self.node(Expr::Name(n), t.offset),
            Kind::Symbol(b'-') => { let x = self.expr(3, depth+1)?; self.node(Expr::Neg(x), t.offset) }
            Kind::Symbol(b'(') => { let x = self.expr(0, depth+1)?; self.sym(b')')?; x }
            _ => return Err(Error::new(t.offset, "expected expression")),
        };
        loop {
            let t = self.peek()?;
            let (op, prec) = match &t.kind {
                Kind::Symbol(c @ (b'+' | b'-')) => (*c, 1),
                Kind::Symbol(c @ (b'*' | b'/' | b'%')) => (*c, 2),
                _ => break,
            };
            if prec < min { break; }
            let offset = t.offset;
            self.pos += 1;
            let rhs = self.expr(prec+1, depth+1)?;
            lhs = self.node(Expr::Binary(op, lhs, rhs), offset);
        }
        Ok(lhs)
    }
}
pub fn parse(tokens: &[Token]) -> Result<Program, Error> {
    if tokens.len() > 10001 { return Err(Error::new(0, "token limit")); }
    let mut p = Parser { tokens, pos: 0, nodes: Vec::new() };
    p.ty()?; p.word("main")?; p.sym(b'(')?; p.sym(b')')?; p.sym(b'{')?;
    let mut locals = Vec::new();
    while matches!(&p.peek()?.kind, Kind::Name(n) if n == "int" || n == "int64") {
        p.ty()?;
        let t = p.take()?;
        let name = match t.kind { Kind::Name(n) => n, _ => return Err(Error::new(t.offset, "expected name")) };
        p.sym(b'=')?;
        let value = p.expr(0, 0)?;
        p.sym(b';')?;
        locals.push(Local { name, value, offset: t.offset });
    }
    p.word("return")?;
    let result = p.expr(0, 0)?;
    p.sym(b';')?; p.sym(b'}')?; p.expect(Kind::Eof)?;
    if p.pos != tokens.len() { return Err(Error::new(0, "trailing tokens")); }
    Ok(Program { nodes: p.nodes, locals, result })
}
