use super::{Error, ExprId, Kind, Local, Node, Parser, Token};
use crate::lexer::Relation;

pub(crate) enum LoopCondition {
    NonZero(ExprId),
    Compare {
        lhs: ExprId,
        op: Relation,
        rhs: ExprId,
        offset: usize,
    },
}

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
    Block(Vec<LoopStmt>),
    Break,
    Continue,
}

impl Parser<'_> {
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
                Kind::Name(ref name) if name == "int" || name == "int64" || name == "mut" => {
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
                    LoopKind::Local(
                        Local {
                            name,
                            value,
                            offset: local.offset,
                        },
                        mutable,
                    )
                }
                Kind::Name(ref name) if name == "while" || name == "if" => {
                    let is_while = name == "while";
                    self.take()?;
                    self.sym(b'(')?;
                    let lhs = self.expr(0, 0)?;
                    let condition = match self.peek()?.kind {
                        Kind::Rel(op) => {
                            let offset = self.take()?.offset;
                            let rhs = self.expr(0, 0)?;
                            LoopCondition::Compare {
                                lhs,
                                op,
                                rhs,
                                offset,
                            }
                        }
                        _ => LoopCondition::NonZero(lhs),
                    };
                    self.sym(b')')?;
                    let branch = self.loop_body(depth + 1)?;
                    if is_while {
                        LoopKind::While {
                            condition,
                            body: branch,
                        }
                    } else {
                        let no = if matches!(&self.peek()?.kind, Kind::Name(name) if name == "else")
                        {
                            self.take()?;
                            self.loop_body(depth + 1)?
                        } else {
                            Vec::new()
                        };
                        LoopKind::If {
                            condition,
                            yes: branch,
                            no,
                        }
                    }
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
                    self.sym(b'=')?;
                    let value = self.expr(0, 0)?;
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

fn main_header(tokens: &[Token]) -> Result<Parser<'_>, Error> {
    if tokens.len() > 10001 {
        return Err(Error::new(0, "token limit"));
    }
    let mut p = Parser {
        tokens,
        pos: 0,
        nodes: Vec::new(),
    };
    p.ty()?;
    p.word("main")?;
    p.sym(b'(')?;
    Ok(p)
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
    finish_loop(main_header(tokens)?)
}

pub(crate) fn parse_transaction(
    tokens: &[Token],
) -> Result<(Vec<StateParameter>, LoopProgram), Error> {
    let mut p = main_header(tokens)?;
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
    Ok((params, finish_loop(p)?))
}
