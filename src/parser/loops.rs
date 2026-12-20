pub(crate) use super::condition::LoopCondition;
use super::{Error, Expr, ExprId, Kind, Local, Node, Parser, Token};

pub(crate) struct StateParameter {
    pub name: String,
    pub mutable: bool,
    pub offset: usize,
}

pub(crate) struct LoopProgram {
    pub nodes: Vec<Node>,
    pub body: Vec<LoopStmt>,
}

pub(crate) struct LoopStmt {
    pub offset: usize,
    pub kind: LoopKind,
}

pub(crate) enum LoopKind {
    Local(Local, bool),
    Temporary(Local),
    BooleanTemporary {
        name: String,
        value: LoopCondition,
        offset: usize,
    },
    Assign(String, ExprId),
    Return(ExprId),
    If {
        condition: LoopCondition,
        yes: Vec<LoopStmt>,
        no: Vec<LoopStmt>,
    },
    While {
        condition: LoopCondition,
        body: Vec<LoopStmt>,
    },
    Repeat(Vec<LoopStmt>),
    Block(Vec<LoopStmt>),
    Break,
    Continue,
}

impl Parser<'_> {
    fn loop_if(&mut self, depth: u8) -> Result<LoopKind, Error> {
        if depth >= 64 {
            return Err(Error::new(self.peek()?.offset, "loop block nesting limit"));
        }
        self.sym(b'(')?;
        let condition = self.loop_condition()?;
        self.sym(b')')?;
        let yes = self.loop_body(depth + 1)?;
        let no = if matches!(&self.peek()?.kind, Kind::Name(name) if name == "else") {
            self.take()?;
            if self.allow_calls && matches!(&self.peek()?.kind, Kind::Name(name) if name == "if") {
                let offset = self.take()?.offset;
                let kind = self.loop_if(depth + 1)?;
                vec![LoopStmt { offset, kind }]
            } else {
                self.loop_body(depth + 1)?
            }
        } else {
            Vec::new()
        };
        Ok(LoopKind::If { condition, yes, no })
    }

    fn loop_body(&mut self, depth: u8) -> Result<Vec<LoopStmt>, Error> {
        if depth >= 64 {
            return Err(Error::new(self.peek()?.offset, "loop block nesting limit"));
        }
        self.sym(b'{')?;
        let mut body = Vec::new();
        while self.peek()?.kind != Kind::Symbol(b'}') {
            let token = self.peek()?.clone();
            let kind = match token.kind {
                Kind::Symbol(b'{') => LoopKind::Block(self.loop_body(depth + 1)?),
                Kind::Name(ref name)
                    if name == "let"
                        && self.allow_calls
                        && matches!(self.tokens.get(self.pos + 1).map(|t| &t.kind),
                            Some(Kind::Name(ty)) if ty == "bool") =>
                {
                    self.word("let")?;
                    self.word("bool")?;
                    let local = self.take()?;
                    let Kind::Name(name) = local.kind else {
                        return Err(Error::new(local.offset, "expected Boolean local name"));
                    };
                    self.sym(b'=')?;
                    let value = self.boolean_initializer()?;
                    self.sym(b';')?;
                    LoopKind::BooleanTemporary {
                        name,
                        value,
                        offset: local.offset,
                    }
                }
                Kind::Name(ref name)
                    if name == "int"
                        || name == "int64"
                        || name == "mut"
                        || (name == "let"
                            && self.allow_calls
                            && matches!(self.tokens.get(self.pos + 1).map(|t| &t.kind),
                                Some(Kind::Name(ty)) if ty == "int" || ty == "int64")) =>
                {
                    let temporary = name == "let";
                    if temporary {
                        self.take()?;
                    }
                    let mutable = name == "mut";
                    if mutable {
                        self.word("mut")?;
                    }
                    self.ty()?;
                    let local = self.take()?;
                    let Kind::Name(name) = local.kind else {
                        return Err(Error::new(local.offset, "expected local name"));
                    };
                    self.sym(b'=')?;
                    let value = self.expr(0, 0)?;
                    self.sym(b';')?;
                    let local = Local {
                        name,
                        value,
                        offset: local.offset,
                    };
                    if temporary {
                        LoopKind::Temporary(local)
                    } else {
                        LoopKind::Local(local, mutable)
                    }
                }
                Kind::Name(ref name) if self.allow_calls && name == "loop" => {
                    self.take()?;
                    LoopKind::Repeat(self.loop_body(depth + 1)?)
                }
                Kind::Name(ref name) if name == "while" => {
                    self.take()?;
                    self.sym(b'(')?;
                    let condition = self.loop_condition()?;
                    self.sym(b')')?;
                    let body = self.loop_body(depth + 1)?;
                    LoopKind::While { condition, body }
                }
                Kind::Name(ref name) if name == "if" => {
                    self.take()?;
                    self.loop_if(depth)?
                }
                Kind::Name(ref name) if name == "return" => {
                    self.take()?;
                    let value = self.expr(0, 0)?;
                    self.sym(b';')?;
                    LoopKind::Return(value)
                }
                Kind::Name(ref name) if name == "break" || name == "continue" => {
                    self.take()?;
                    self.sym(b';')?;
                    if name == "break" {
                        LoopKind::Break
                    } else {
                        LoopKind::Continue
                    }
                }
                Kind::Name(name) => {
                    self.take()?;
                    let operator = self.peek()?;
                    let compound = match operator.kind {
                        Kind::Symbol(op @ (b'+' | b'-' | b'*' | b'/' | b'%'))
                            if self.allow_calls
                                && self.tokens.get(self.pos + 1).is_some_and(|next| {
                                    next.kind == Kind::Symbol(b'=')
                                        && next.offset == operator.offset + 1
                                }) =>
                        {
                            Some((op, operator.offset))
                        }
                        _ => None,
                    };
                    if compound.is_some() {
                        self.take()?;
                    }
                    self.sym(b'=')?;
                    let value = if let Some((op, offset)) = compound {
                        let lhs = self.node(Expr::Name(name.clone()), token.offset);
                        let rhs = self.expr(0, 0)?;
                        self.node(Expr::Binary(op, lhs, rhs), offset)
                    } else {
                        self.expr(0, 0)?
                    };
                    self.sym(b';')?;
                    LoopKind::Assign(name, value)
                }
                _ => return Err(Error::new(token.offset, "expected portable loop statement")),
            };
            body.push(LoopStmt {
                offset: token.offset,
                kind,
            });
        }
        self.sym(b'}')?;
        Ok(body)
    }
}

fn loop_parser(tokens: &[Token]) -> Result<Parser<'_>, Error> {
    if tokens.len() > 10001 {
        return Err(Error::new(0, "token limit"));
    }
    Ok(Parser {
        tokens,
        pos: 0,
        nodes: Vec::new(),
        allow_calls: false,
    })
}

fn main_header(p: &mut Parser<'_>) -> Result<(), Error> {
    p.ty()?;
    p.word("main")?;
    p.sym(b'(')?;
    Ok(())
}

fn finish_loop(mut p: Parser<'_>) -> Result<LoopProgram, Error> {
    p.sym(b')')?;
    let body = p.loop_body(0)?;
    p.expect(Kind::Eof)?;
    if p.pos != p.tokens.len() {
        return Err(Error::new(0, "trailing tokens"));
    }
    Ok(LoopProgram {
        nodes: p.nodes,
        body,
    })
}

pub(crate) fn parse_loop(tokens: &[Token]) -> Result<LoopProgram, Error> {
    let mut p = loop_parser(tokens)?;
    main_header(&mut p)?;
    finish_loop(p)
}

pub(crate) fn parse_transaction(
    tokens: &[Token],
) -> Result<(Vec<super::PureHelper>, Vec<StateParameter>, LoopProgram), Error> {
    let mut p = loop_parser(tokens)?;
    let helpers = p.pure_helpers()?;
    main_header(&mut p)?;
    let mut params = Vec::new();
    if p.peek()?.kind != Kind::Symbol(b')') {
        loop {
            let mutable = matches!(&p.peek()?.kind, Kind::Name(n) if n == "mut");
            if mutable {
                p.take()?;
            }
            p.ty()?;
            let token = p.take()?;
            let Kind::Name(name) = token.kind else {
                return Err(Error::new(token.offset, "expected state parameter name"));
            };
            params.push(StateParameter {
                name,
                mutable,
                offset: token.offset,
            });
            if p.peek()?.kind != Kind::Symbol(b',') {
                break;
            }
            p.take()?;
        }
    }
    p.allow_calls = true;
    Ok((helpers, params, finish_loop(p)?))
}
