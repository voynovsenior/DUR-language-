use crate::{ast::*, diagnostic::Error, lexer::{Kind, Token}};
struct Parser<'a> { tokens: &'a [Token], pos: usize, nodes: Vec<Node>, allow_calls: bool }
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
            Kind::IntMinMagnitude => return Err(Error::new(t.offset, "integer range")),
            Kind::Name(name) if self.allow_calls && self.peek()?.kind == Kind::Symbol(b'(') => {
                self.sym(b'(')?;
                let mut args = Vec::new();
                if self.peek()?.kind != Kind::Symbol(b')') {
                    loop {
                        if args.len() >= helpers::MAX_HELPER_PARAMS {
                            return Err(Error::new(self.peek()?.offset, "transaction helper argument limit"));
                        }
                        args.push(self.expr(0, depth + 1)?);
                        if self.peek()?.kind != Kind::Symbol(b',') { break; }
                        self.take()?;
                    }
                }
                self.sym(b')')?;
                self.node(Expr::Call(name, args), t.offset)
            }
            Kind::Name(n) => self.node(Expr::Name(n), t.offset),
            Kind::Symbol(b'-') if self.peek()?.kind == Kind::IntMinMagnitude => {
                if depth + 1 >= 64 { return Err(Error::new(self.peek()?.offset, "nesting limit")); }
                self.take()?;
                self.node(Expr::Int(i64::MIN), t.offset)
            }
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
fn prefix(tokens: &[Token]) -> Result<(Parser<'_>, Vec<Local>), Error> {
    if tokens.len() > 10001 { return Err(Error::new(0, "token limit")); }
    let mut p = Parser { tokens, pos: 0, nodes: Vec::new(), allow_calls: false };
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
    Ok((p, locals))
}

fn finish(p: &mut Parser<'_>) -> Result<(), Error> {
    p.sym(b'}')?; p.expect(Kind::Eof)?;
    if p.pos != p.tokens.len() { return Err(Error::new(0, "trailing tokens")); }
    Ok(())
}

pub fn parse(tokens: &[Token]) -> Result<Program, Error> {
    let (mut p, locals) = prefix(tokens)?;
    p.word("return")?;
    let result = p.expr(0, 0)?;
    p.sym(b';')?;
    finish(&mut p)?;
    Ok(Program { nodes: p.nodes, locals, result })
}

pub(crate) enum FlowTail {
    Return(ExprId),
    If {
        condition: ExprId,
        yes: Box<FlowTail>,
        no: Box<FlowTail>,
    },
}

pub(crate) struct FlowProgram {
    pub nodes: Vec<Node>,
    pub locals: Vec<Local>,
    pub tail: FlowTail,
}

impl Parser<'_> {
    fn flow_tail(&mut self, depth: u8) -> Result<FlowTail, Error> {
        if depth >= 64 {
            return Err(Error::new(self.peek()?.offset, "branch nesting limit"));
        }
        let token = self.take()?;
        match &token.kind {
            Kind::Name(name) if name == "return" => {
                let value = self.expr(0, 0)?;
                self.sym(b';')?;
                Ok(FlowTail::Return(value))
            }
            Kind::Name(name) if name == "if" => {
                self.sym(b'(')?;
                let condition = self.expr(0, 0)?;
                self.sym(b')')?;
                self.sym(b'{')?;
                let yes = Box::new(self.flow_tail(depth + 1)?);
                self.sym(b'}')?;
                self.word("else")?;
                self.sym(b'{')?;
                let no = Box::new(self.flow_tail(depth + 1)?);
                self.sym(b'}')?;
                Ok(FlowTail::If { condition, yes, no })
            }
            _ => Err(Error::new(token.offset, "expected return or exhaustive if")),
        }
    }
}

pub(crate) fn parse_flow(tokens: &[Token]) -> Result<FlowProgram, Error> {
    let (mut p, locals) = prefix(tokens)?;
    let tail = p.flow_tail(0)?;
    finish(&mut p)?;
    Ok(FlowProgram { nodes: p.nodes, locals, tail })
}

mod condition;
mod helpers;
pub(crate) use helpers::PureHelper;
mod loops;
pub(crate) use loops::{parse_loop, parse_transaction, LoopCondition, LoopKind, LoopProgram, LoopStmt, StateParameter};
