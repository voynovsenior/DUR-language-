//! Condition-only composition. Old integer and relational operands reuse the
//! original expression parser, preserving its node order and emitted bytes.
use super::{Error, Expr, ExprId, Kind, Parser};
use crate::lexer::{Logic, Relation};

pub(crate) enum LoopCondition {
    NonZero(ExprId),
    BooleanLiteral(ExprId),
    Compare {
        lhs: ExprId,
        op: Relation,
        rhs: ExprId,
        offset: usize,
    },
    Not(Box<Self>),
    All(Vec<Self>),
    Any(Vec<Self>),
}

impl Parser<'_> {
    /// Start immediately after a known opening parenthesis.
    fn condition_end(&self, start: usize) -> Option<(usize, bool)> {
        let mut depth = 1;
        let mut extended = false;
        for (i, token) in self.tokens.iter().enumerate().skip(start) {
            match &token.kind {
                Kind::Symbol(b'(') => depth += 1,
                Kind::Symbol(b')') => {
                    depth -= 1;
                    if depth == 0 {
                        return Some((i, extended));
                    }
                }
                Kind::Logic(_) => extended = true,
                Kind::Name(name) if name == "true" || name == "false" => extended = true,
                Kind::Symbol(b'{' | b'}' | b';') | Kind::Eof => return None,
                _ => {}
            }
        }
        None
    }

    pub(super) fn loop_condition(&mut self) -> Result<LoopCondition, Error> {
        if let Some((end, true)) = self.condition_end(self.pos) {
            return self.compose_condition(self.pos, end, 0);
        }
        self.condition_leaf()
    }

    pub(super) fn boolean_initializer(&mut self) -> Result<LoopCondition, Error> {
        let start = self.pos;
        let mut depth = 0_usize;
        for (index, token) in self.tokens.iter().enumerate().skip(start) {
            match token.kind {
                Kind::Symbol(b'(') => depth += 1,
                Kind::Symbol(b')') if depth > 0 => depth -= 1,
                Kind::Symbol(b';') if depth == 0 => return self.compose_condition(start, index, 0),
                Kind::Symbol(b')' | b';' | b'{' | b'}') | Kind::Eof => break,
                _ => {}
            }
        }
        Err(Error::new(
            self.peek()?.offset,
            "malformed Boolean initializer",
        ))
    }

    fn condition_leaf(&mut self) -> Result<LoopCondition, Error> {
        let lhs = self.expr(0, 0)?;
        Ok(match self.peek()?.kind {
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
        })
    }

    fn compose_condition(
        &mut self,
        start: usize,
        end: usize,
        depth: u8,
    ) -> Result<LoopCondition, Error> {
        let first = &self.tokens[start];
        if start == end {
            return Err(Error::new(
                first.offset,
                "expected logical condition operand",
            ));
        }
        if depth >= 64 {
            return Err(Error::new(first.offset, "condition nesting limit"));
        }
        let mut nesting = 0;
        let mut partitions = Vec::new();
        for (index, token) in self.tokens.iter().enumerate().take(end).skip(start) {
            match token.kind {
                Kind::Symbol(b'(') => nesting += 1,
                Kind::Symbol(b')') => nesting -= 1,
                Kind::Logic(op @ (Logic::And | Logic::Or)) if nesting == 0 => {
                    partitions.push((index, op))
                }
                _ => {}
            }
        }
        if !partitions.is_empty() {
            let mut first = start;
            let mut any = Vec::new();
            let mut all = Vec::new();
            // The final synthetic OR flushes the last conjunction.
            for (separator, op) in partitions.into_iter().chain([(end, Logic::Or)]) {
                all.push(self.compose_condition(first, separator, depth + 1)?);
                if op == Logic::Or {
                    any.push(if all.len() == 1 {
                        all.pop().expect("nonempty conjunction")
                    } else {
                        LoopCondition::All(std::mem::take(&mut all))
                    });
                }
                first = separator + 1;
            }
            return Ok(if any.len() == 1 {
                any.pop().expect("nonempty disjunction")
            } else {
                LoopCondition::Any(any)
            });
        }

        let negated = first.kind == Kind::Logic(Logic::Not);
        let open = start + usize::from(negated);
        if open < end
            && self.tokens[open].kind == Kind::Symbol(b'(')
            && self
                .condition_end(open + 1)
                .is_some_and(|(close, _)| close == end - 1)
        {
            let inner = self.compose_condition(open + 1, end - 1, depth + 1)?;
            self.pos = end;
            return Ok(if negated {
                LoopCondition::Not(Box::new(inner))
            } else {
                inner
            });
        }
        if negated {
            return Err(Error::new(first.offset, "expected !(condition)"));
        }

        self.pos = start;
        if end == start + 1 {
            if let Kind::Name(name) = &first.kind {
                if name == "true" || name == "false" {
                    let root = self.node(Expr::Int(i64::from(name == "true")), first.offset);
                    self.pos = end;
                    return Ok(LoopCondition::BooleanLiteral(root));
                }
            }
        }
        let leaf = self.condition_leaf()?;
        if self.pos != end {
            return Err(Error::new(
                self.peek()?.offset,
                "invalid logical condition operand",
            ));
        }
        Ok(leaf)
    }
}
