//! Shared integer control flow for explicit DUR2 loops and DUR3 transactions.
use super::{
    read, Binary, Dur2FuelLimit, Dur2Outcome, Dur2Result, Dur2Trap, Error, Operation, Register,
    DUR2_MAX_FUEL, MAX_BYTECODE_BYTES, MAX_INSTRUCTIONS,
};
use crate::{
    ast::{Expr, ExprId, Node},
    check::RESERVED,
    lexer::{self, Relation},
    parser::{self, LoopCondition, LoopKind, LoopStmt},
};
use std::collections::{BTreeMap, VecDeque};

pub(super) const MAGIC: &[u8; 4] = b"DUR2";
pub(super) const MAX_SLOTS: usize = 256;
const MAX_TRANSACTION_LOCALS: usize = 64;
const MAX_TRANSACTION_TRANSITIVE_WORK: usize = 10_000;
const MAX_VERIFY_WORK: usize = 20_000_000;
const BITS: usize = u64::BITS as usize;
const BRANCH: u8 = 4;
const JUMP: u8 = 5;
const RETURN: u8 = 6;
const LOAD_LOCAL: u8 = 7;
const STORE_LOCAL: u8 = 8;

#[derive(Clone, Copy, Debug)]
struct Slot(usize);

impl Slot {
    fn decode(code: &[u8], pos: &mut usize, slots: usize) -> Result<Self, Error> {
        let start = *pos;
        let n = ordinal(code, pos)?;
        if n >= slots {
            return Err(Error::new(start, "invalid local slot"));
        }
        Ok(Self(n))
    }
    fn encode(self, out: &mut Vec<u8>) {
        out.extend_from_slice(&(self.0 as u32).to_le_bytes());
    }
}

#[derive(Clone, Copy, Debug)]
enum Step {
    Value(Operation),
    IfZero(Register, usize),
    Jump(usize),
    Return(Register),
    Load(Slot),
    Store(Slot, Register),
}

impl Step {
    fn encode(self, out: &mut Vec<u8>) {
        match self {
            Self::Value(value) => value.encode(out),
            Self::IfZero(reg, target) => {
                out.push(BRANCH);
                reg.encode(out);
                Register(target).encode(out);
            }
            Self::Jump(target) => {
                out.push(JUMP);
                Register(target).encode(out);
            }
            Self::Return(reg) => {
                out.push(RETURN);
                reg.encode(out);
            }
            Self::Load(slot) => {
                out.push(LOAD_LOCAL);
                slot.encode(out);
            }
            Self::Store(slot, reg) => {
                out.push(STORE_LOCAL);
                slot.encode(out);
                reg.encode(out);
            }
        }
    }

    fn successors(self, pc: usize) -> [Option<usize>; 2] {
        match self {
            Self::Jump(to) => [Some(to), None],
            Self::IfZero(_, to) if to != pc + 1 => [Some(pc + 1), Some(to)],
            Self::Return(_) => [None, None],
            Self::Value(_) | Self::IfZero(..) | Self::Load(_) | Self::Store(..) => {
                [Some(pc + 1), None]
            }
        }
    }

    fn writes(self, pc: usize, count: usize) -> Option<usize> {
        match self {
            Self::Value(_) | Self::Load(_) => Some(pc),
            Self::Store(slot, _) => Some(count + slot.0),
            _ => None,
        }
    }

    fn register_reads(self) -> [Option<Register>; 2] {
        match self {
            Self::Value(value) => value.operands(),
            Self::IfZero(reg, _) | Self::Store(_, reg) | Self::Return(reg) => [Some(reg), None],
            _ => [None, None],
        }
    }
}

fn ordinal(code: &[u8], pos: &mut usize) -> Result<usize, Error> {
    let start = *pos;
    usize::try_from(u32::from_le_bytes(read(code, pos)?))
        .map_err(|_| Error::new(start, "invalid ordinal"))
}

#[derive(Clone, Copy)]
enum Binding {
    Slot { slot: Slot, mutable: bool },
    Temporary(Register),
    Boolean(Register),
}

struct LoopHead {
    condition: usize,
    breaks: Vec<usize>,
}

#[derive(Default)]
struct BranchEdges {
    yes: Vec<Register>,
    no: Vec<Register>,
    fallthrough: Option<bool>,
}

struct Lower<'a> {
    nodes: &'a [Node],
    helpers: &'a [parser::PureHelper],
    regs: Vec<Register>,
    steps: Vec<Step>,
    scopes: Vec<BTreeMap<&'a str, Binding>>,
    loops: Vec<LoopHead>,
    slots: usize,
    allow_local_slots: bool,
    temporaries: usize,
    helper_transitive_work: usize,
}

impl<'a> Lower<'a> {
    fn add(&mut self, step: Step, offset: usize) -> Result<Register, Error> {
        if self.steps.len() >= MAX_INSTRUCTIONS {
            return Err(Error::new(offset, "instruction limit"));
        }
        let pc = Register(self.steps.len());
        self.steps.push(step);
        Ok(pc)
    }

    fn name(&self, name: &str, offset: usize) -> Result<Binding, Error> {
        self.scopes
            .iter()
            .rev()
            .find_map(|scope| scope.get(name).copied())
            .ok_or(Error::new(offset, "unknown variable"))
    }

    fn reg(&self, at: ExprId, offset: usize) -> Result<Register, Error> {
        self.regs
            .get(at)
            .copied()
            .ok_or(Error::new(offset, "invalid expression operand"))
    }

    fn expr(&mut self, root: ExprId) -> Result<Register, Error> {
        let span = self
            .nodes
            .get(self.regs.len()..=root)
            .filter(|nodes| !nodes.is_empty())
            .ok_or(Error::new(0, "invalid expression root"))?;
        for node in span {
            let at = node.offset;
            let reg = match &node.expr {
                Expr::Call(name, operands) => self.helper_call(name, operands, at)?,
                Expr::Int(n) => self.add(Step::Value(Operation::Int(*n)), at)?,
                Expr::Name(name) => match self.name(name, at)? {
                    Binding::Slot { slot, .. } => self.add(Step::Load(slot), at)?,
                    Binding::Temporary(value) => value,
                    Binding::Boolean(_) => {
                        return Err(Error::new(at, "Boolean local is not an integer expression"))
                    }
                },
                Expr::Neg(value) => {
                    self.add(Step::Value(Operation::Negate(self.reg(*value, at)?)), at)?
                }
                Expr::Binary(operator, lhs, rhs) => self.arithmetic(
                    Binary::decode(*operator).ok_or(Error::new(at, "unknown opcode"))?,
                    self.reg(*lhs, at)?,
                    self.reg(*rhs, at)?,
                    at,
                )?,
            };
            self.regs.push(reg);
        }
        self.reg(root, 0)
    }

    fn helper_call(
        &mut self,
        name: &str,
        operands: &[ExprId],
        at: usize,
    ) -> Result<Register, Error> {
        let helper = Self::find_helper(self.helpers, name, operands.len(), at)?;
        self.helper_transitive_work += helper.transitive_work;
        if self.helper_transitive_work > MAX_TRANSACTION_TRANSITIVE_WORK {
            return Err(Error::new(at, "transaction helper total expansion limit"));
        }
        let args = operands
            .iter()
            .map(|operand| self.reg(*operand, at))
            .collect::<Result<Vec<_>, _>>()?;
        self.inline_helper(helper, &args, at)
    }

    fn find_helper(
        helpers: &'a [parser::PureHelper],
        name: &str,
        arity: usize,
        at: usize,
    ) -> Result<&'a parser::PureHelper, Error> {
        let helper = helpers
            .iter()
            .find(|h| h.name == name)
            .ok_or(Error::new(at, "unknown transaction helper"))?;
        if arity != helper.params.len() {
            return Err(Error::new(at, "wrong transaction helper argument count"));
        }
        Ok(helper)
    }

    // The checked DAG limits recursive lowering depth and expanded work.
    // The caller already evaluated all argument nodes in source order.
    fn inline_helper(
        &mut self,
        helper: &parser::PureHelper,
        args: &[Register],
        at: usize,
    ) -> Result<Register, Error> {
        let mut regs = Vec::with_capacity(helper.nodes.len());
        for node in &helper.nodes {
            let at = node.offset;
            let value = match &node.expr {
                Expr::Name(name) => {
                    let index = helper
                        .params
                        .iter()
                        .position(|p| p == name)
                        .ok_or(Error::new(at, "unknown helper parameter"))?;
                    args[index]
                }
                Expr::Call(name, operands) => {
                    let callee = Self::find_helper(self.helpers, name, operands.len(), at)?;
                    let args: Vec<Register> = operands.iter().map(|&node| regs[node]).collect();
                    self.inline_helper(callee, &args, at)?
                }
                Expr::Int(value) => self.add(Step::Value(Operation::Int(*value)), at)?,
                Expr::Neg(value) => self.add(Step::Value(Operation::Negate(regs[*value])), at)?,
                Expr::Binary(operator, lhs, rhs) => self.arithmetic(
                    Binary::decode(*operator).ok_or(Error::new(at, "unknown opcode"))?,
                    regs[*lhs],
                    regs[*rhs],
                    at,
                )?,
            };
            regs.push(value);
        }
        regs.last()
            .copied()
            .ok_or(Error::new(at, "empty helper body"))
    }

    fn resolve_edges(&mut self, edges: Vec<Register>) {
        let target = self.steps.len();
        for edge in edges {
            match &mut self.steps[edge.0] {
                Step::IfZero(_, destination) | Step::Jump(destination) => *destination = target,
                _ => unreachable!("only branches can produce pending edges"),
            }
        }
    }

    fn arithmetic(
        &mut self,
        kind: Binary,
        left: Register,
        right: Register,
        at: usize,
    ) -> Result<Register, Error> {
        self.add(Step::Value(Operation::Binary(kind, left, right)), at)
    }

    // Returns a register that is zero iff d is negative.
    fn not_negative(
        &mut self,
        d: Register,
        two: Register,
        one: Register,
        at: usize,
    ) -> Result<Register, Error> {
        let parity = self.arithmetic(Binary::Rem, d, two, at)?;
        let parity_squared = self.arithmetic(Binary::Mul, parity, parity, at)?;
        let adjustment = self.arithmetic(Binary::Sub, one, parity_squared, at)?;
        let odd = self.arithmetic(Binary::Add, d, adjustment, at)?;
        let sign = self.arithmetic(Binary::Rem, odd, two, at)?;
        self.arithmetic(Binary::Add, sign, one, at)
    }

    // If implicit fallthrough means the opposite of the path about to be
    // laid out, make it an explicit pending jump. Otherwise keep old bytes.
    fn route_fallthrough(
        &mut self,
        edges: &mut BranchEdges,
        next: bool,
        at: usize,
    ) -> Result<(), Error> {
        if let Some(accept) = edges.fallthrough.take() {
            if accept != next {
                let jump = self.add(Step::Jump(0), at)?;
                if accept {
                    edges.yes.push(jump);
                } else {
                    edges.no.push(jump);
                }
            }
        }
        Ok(())
    }

    fn compose_condition(
        &mut self,
        tests: &[LoopCondition],
        conjunction: bool,
        at: usize,
    ) -> Result<BranchEdges, Error> {
        let (last, prefix) = tests.split_last().expect("nonempty logical operands");
        let mut composed = BranchEdges::default();
        for test in prefix {
            let mut edges = self.condition(test, at)?;
            self.route_fallthrough(&mut edges, conjunction, at)?;
            if conjunction {
                self.resolve_edges(edges.yes);
                composed.no.extend(edges.no);
            } else {
                self.resolve_edges(edges.no);
                composed.yes.extend(edges.yes);
            }
        }
        let last = self.condition(last, at)?;
        composed.yes.extend(last.yes);
        composed.no.extend(last.no);
        composed.fallthrough = last.fallthrough;
        Ok(composed)
    }

    fn boolean_name(&mut self, root: ExprId) -> Result<Option<Register>, Error> {
        if root != self.regs.len() {
            return Ok(None);
        }
        let Some(Node {
            expr: Expr::Name(name),
            offset,
        }) = self.nodes.get(root)
        else {
            return Ok(None);
        };
        let Binding::Boolean(value) = self.name(name, *offset)? else {
            return Ok(None);
        };
        self.regs.push(value);
        Ok(Some(value))
    }

    /// The caller bounds d away from i64::MIN so d and -d are representable.
    /// Returns (one iff d < 0, one iff d == 0), using only existing opcodes.
    fn relation_bits(
        &mut self,
        d: Register,
        two: Register,
        one: Register,
        at: usize,
    ) -> Result<(Register, Register), Error> {
        let nonnegative = self.not_negative(d, two, one, at)?;
        let nonnegative = self.arithmetic(Binary::Div, nonnegative, two, at)?;
        let negated = self.add(Step::Value(Operation::Negate(d)), at)?;
        let negated_nonnegative = self.not_negative(negated, two, one, at)?;
        let negated_nonnegative = self.arithmetic(Binary::Div, negated_nonnegative, two, at)?;
        let equal = self.arithmetic(Binary::Mul, nonnegative, negated_nonnegative, at)?;
        let less = self.arithmetic(Binary::Sub, one, nonnegative, at)?;
        Ok((less, equal))
    }

    fn comparison_value(
        &mut self,
        lhs: ExprId,
        op: Relation,
        rhs: ExprId,
        at: usize,
    ) -> Result<Register, Error> {
        let lhs = self.expr(lhs)?;
        let rhs = self.expr(rhs)?;
        let (left, right) = if matches!(op, Relation::Gt | Relation::Le) {
            (rhs, lhs)
        } else {
            (lhs, rhs)
        };
        let two = self.add(Step::Value(Operation::Int(2)), at)?;
        let one = self.add(Step::Value(Operation::Int(1)), at)?;
        let q_left = self.arithmetic(Binary::Div, left, two, at)?;
        let q_right = self.arithmetic(Binary::Div, right, two, at)?;
        let high = self.arithmetic(Binary::Sub, q_left, q_right, at)?;
        let r_left = self.arithmetic(Binary::Rem, left, two, at)?;
        let r_right = self.arithmetic(Binary::Rem, right, two, at)?;
        let low = self.arithmetic(Binary::Sub, r_left, r_right, at)?;
        let (high_less, high_equal) = self.relation_bits(high, two, one, at)?;
        let (low_less, low_equal) = self.relation_bits(low, two, one, at)?;
        let value = if matches!(op, Relation::Eq | Relation::Ne) {
            self.arithmetic(Binary::Mul, high_equal, low_equal, at)?
        } else {
            // high_less and high_equal are mutually exclusive.
            let low_wins = self.arithmetic(Binary::Mul, high_equal, low_less, at)?;
            self.arithmetic(Binary::Add, high_less, low_wins, at)?
        };
        if matches!(op, Relation::Ge | Relation::Le | Relation::Ne) {
            self.arithmetic(Binary::Sub, one, value, at)
        } else {
            Ok(value)
        }
    }

    fn boolean_initializer(&mut self, value: &LoopCondition, at: usize) -> Result<Register, Error> {
        match *value {
            LoopCondition::BooleanLiteral(root) => self.expr(root),
            LoopCondition::NonZero(root) => self.boolean_name(root)?.ok_or(Error::new(
                at,
                "Boolean initializer requires a Boolean local, literal, or comparison",
            )),
            LoopCondition::Compare {
                lhs,
                op,
                rhs,
                offset,
            } => self.comparison_value(lhs, op, rhs, offset),
            LoopCondition::Not(ref value) => {
                let value = self.boolean_initializer(value, at)?;
                let one = self.add(Step::Value(Operation::Int(1)), at)?;
                self.arithmetic(Binary::Sub, one, value, at)
            }
            LoopCondition::All(_) | LoopCondition::Any(_) => Err(Error::new(
                at,
                "Boolean initializer does not support && or ||",
            )),
        }
    }

    fn condition(&mut self, test: &LoopCondition, at: usize) -> Result<BranchEdges, Error> {
        let (lhs, rhs, op, at) = match *test {
            LoopCondition::NonZero(root) | LoopCondition::BooleanLiteral(root) => {
                let reg = match self.boolean_name(root)? {
                    Some(value) => value,
                    None => self.expr(root)?,
                };
                return Ok(BranchEdges {
                    yes: Vec::new(),
                    no: vec![self.add(Step::IfZero(reg, 0), at)?],
                    fallthrough: Some(true),
                });
            }
            LoopCondition::Not(ref value) => {
                let mut edges = self.condition(value, at)?;
                std::mem::swap(&mut edges.yes, &mut edges.no);
                edges.fallthrough = edges.fallthrough.map(|accept| !accept);
                return Ok(edges);
            }
            LoopCondition::All(ref values) => return self.compose_condition(values, true, at),
            LoopCondition::Any(ref values) => return self.compose_condition(values, false, at),
            LoopCondition::Compare {
                lhs,
                op,
                rhs,
                offset,
            } => (lhs, rhs, op, offset),
        };
        let left = self.expr(lhs)?;
        let right = self.expr(rhs)?;
        let (left, right) = if matches!(op, Relation::Gt | Relation::Le) {
            (right, left)
        } else {
            (left, right)
        };
        let negated = matches!(op, Relation::Ne | Relation::Le | Relation::Ge);
        let mut edges = BranchEdges::default();
        let two = self.add(Step::Value(Operation::Int(2)), at)?;
        let q_left = self.arithmetic(Binary::Div, left, two, at)?;
        let q_right = self.arithmetic(Binary::Div, right, two, at)?;
        let high = self.arithmetic(Binary::Sub, q_left, q_right, at)?;
        let high_equal = self.add(Step::IfZero(high, 0), at)?;
        let equality = matches!(op, Relation::Eq | Relation::Ne);
        if equality {
            edges.no.push(self.add(Step::Jump(0), at)?);
        } else {
            let one = self.add(Step::Value(Operation::Int(1)), at)?;
            let sign = self.not_negative(high, two, one, at)?;
            edges.yes.push(self.add(Step::IfZero(sign, 0), at)?);
            edges.no.push(self.add(Step::Jump(0), at)?);
        }
        self.resolve_edges(vec![high_equal]);
        let r_left = self.arithmetic(Binary::Rem, left, two, at)?;
        let r_right = self.arithmetic(Binary::Rem, right, two, at)?;
        let low = self.arithmetic(Binary::Sub, r_left, r_right, at)?;
        let zero_if_yes = if equality {
            low
        } else {
            // The high-equal branch skips the high block and its literal.
            let one = self.add(Step::Value(Operation::Int(1)), at)?;
            self.not_negative(low, two, one, at)?
        };
        edges.yes.push(self.add(Step::IfZero(zero_if_yes, 0), at)?);
        edges.no.push(self.add(Step::Jump(0), at)?);
        if negated {
            std::mem::swap(&mut edges.yes, &mut edges.no);
        }
        Ok(edges)
    }

    // True means subsequent source could be reached by falling through.
    fn block(&mut self, body: &'a [LoopStmt]) -> Result<bool, Error> {
        self.scopes.push(BTreeMap::new());
        let mut falls = true;
        for statement in body {
            if !falls {
                return Err(Error::new(statement.offset, "unreachable source statement"));
            }
            falls = self.statement(statement)?;
        }
        self.scopes.pop();
        Ok(falls)
    }

    fn check_temporary(&self, name: &str, name_offset: usize, at: usize) -> Result<(), Error> {
        if self.allow_local_slots {
            return Err(Error::new(at, "let locals require transaction source"));
        }
        if self.temporaries >= MAX_TRANSACTION_LOCALS {
            return Err(Error::new(at, "transaction local declaration limit"));
        }
        let scope = self.scopes.last().expect("local scope");
        if RESERVED.split_whitespace().any(|reserved| reserved == name)
            || self.helpers.iter().any(|helper| helper.name == name)
            || scope.contains_key(name)
        {
            return Err(Error::new(name_offset, "reserved or duplicate name"));
        }
        Ok(())
    }

    fn bind_temporary(&mut self, name: &'a str, value: Binding) {
        self.scopes
            .last_mut()
            .expect("local scope")
            .insert(name, value);
        self.temporaries += 1;
    }

    fn statement(&mut self, statement: &'a LoopStmt) -> Result<bool, Error> {
        let at = statement.offset;
        Ok(match &statement.kind {
            LoopKind::Local(local, mutable) => {
                if !self.allow_local_slots {
                    return Err(Error::new(
                        at,
                        "no local declarations in transaction profile",
                    ));
                }
                let value = self.expr(local.value)?;
                let scope = self.scopes.last_mut().expect("local scope");
                if RESERVED.split_whitespace().any(|name| name == local.name)
                    || scope.contains_key(local.name.as_str())
                {
                    return Err(Error::new(local.offset, "reserved or duplicate name"));
                }
                if self.slots >= MAX_SLOTS {
                    return Err(Error::new(local.offset, "local slot limit"));
                }
                let slot = Slot(self.slots);
                self.slots += 1;
                scope.insert(
                    &local.name,
                    Binding::Slot {
                        slot,
                        mutable: *mutable,
                    },
                );
                self.add(Step::Store(slot, value), at)?;
                true
            }
            LoopKind::Temporary(local) => {
                self.check_temporary(&local.name, local.offset, at)?;
                // Evaluate before introducing the binding; aliases retain
                // the existing dominating value register.
                let reg = self.expr(local.value)?;
                self.bind_temporary(&local.name, Binding::Temporary(reg));
                true
            }
            LoopKind::BooleanTemporary {
                name,
                value,
                offset,
            } => {
                self.check_temporary(name, *offset, at)?;
                let value = self.boolean_initializer(value, at)?;
                self.bind_temporary(name, Binding::Boolean(value));
                true
            }
            LoopKind::Assign(name, root) => {
                let Binding::Slot {
                    slot,
                    mutable: true,
                } = self.name(name, at)?
                else {
                    return Err(Error::new(at, "assignment to immutable local"));
                };
                let value = self.expr(*root)?;
                self.add(Step::Store(slot, value), at)?;
                true
            }
            LoopKind::Return(root) => {
                let value = self.expr(*root)?;
                self.add(Step::Return(value), at)?;
                false
            }
            LoopKind::If { condition, yes, no } => {
                let mut edges = self.condition(condition, at)?;
                self.route_fallthrough(&mut edges, true, at)?;
                self.resolve_edges(edges.yes);
                let yes_falls = self.block(yes)?;
                let over_else = if yes_falls && !no.is_empty() {
                    Some(self.add(Step::Jump(0), at)?)
                } else {
                    None
                };
                self.resolve_edges(edges.no);
                let no_falls = self.block(no)?;
                if let Some(jump) = over_else {
                    self.steps[jump.0] = Step::Jump(self.steps.len());
                }
                yes_falls || no_falls
            }
            LoopKind::While { condition, body } => {
                let head = self.steps.len();
                let mut edges = self.condition(condition, at)?;
                self.route_fallthrough(&mut edges, true, at)?;
                self.resolve_edges(edges.yes);
                self.loops.push(LoopHead {
                    condition: head,
                    breaks: Vec::new(),
                });
                if self.block(body)? {
                    self.add(Step::Jump(head), at)?;
                }
                let exit = self.steps.len();
                self.resolve_edges(edges.no);
                for jump in self.loops.pop().expect("while frame").breaks {
                    self.steps[jump] = Step::Jump(exit);
                }
                true
            }
            LoopKind::Repeat(body) => {
                let head = self.steps.len();
                self.loops.push(LoopHead {
                    condition: head,
                    breaks: Vec::new(),
                });
                if self.block(body)? {
                    self.add(Step::Jump(head), at)?;
                }
                let exit = self.steps.len();
                let frame = self.loops.pop().expect("unconditional loop frame");
                let falls = !frame.breaks.is_empty();
                for jump in frame.breaks {
                    self.steps[jump] = Step::Jump(exit);
                }
                falls
            }
            LoopKind::Block(body) => self.block(body)?,
            LoopKind::Break => {
                if self.loops.is_empty() {
                    return Err(Error::new(at, "break outside loop"));
                }
                let jump = self.add(Step::Jump(0), at)?;
                self.loops
                    .last_mut()
                    .expect("active loop")
                    .breaks
                    .push(jump.0);
                false
            }
            LoopKind::Continue => {
                let target = self
                    .loops
                    .last()
                    .ok_or(Error::new(at, "continue outside loop"))?;
                self.add(Step::Jump(target.condition), at)?;
                false
            }
        })
    }
}

/// Compile the explicitly selected DUR2 loop source profile and validate its
/// output with the same verifier used for externally supplied artifacts.
pub fn build_loop(source: &str) -> Result<Vec<u8>, Error> {
    let program = parser::parse_loop(&lexer::lex(source)?)?;
    encode_profile(&program, None, &[])
}

/// Compile source for the caller-seeded DUR3 transaction ABI. Parameters
/// name slots in order; scratch expressions only use virtual registers.
pub fn build_transaction(source: &str) -> Result<Vec<u8>, Error> {
    let (helpers, params, program) = parser::parse_transaction(&lexer::lex_transaction(source)?)?;
    encode_profile(&program, Some(&params), &helpers)
}

fn encode_profile(
    program: &parser::LoopProgram,
    state_parameters: Option<&[parser::StateParameter]>,
    helpers: &[parser::PureHelper],
) -> Result<Vec<u8>, Error> {
    let mut lower = Lower {
        nodes: &program.nodes,
        helpers,
        regs: Vec::new(),
        steps: Vec::new(),
        scopes: Vec::new(),
        loops: Vec::new(),
        slots: 0,
        allow_local_slots: state_parameters.is_none(),
        temporaries: 0,
        helper_transitive_work: 0,
    };
    if let Some(params) = state_parameters {
        let mut bindings = BTreeMap::new();
        for (index, param) in params.iter().enumerate() {
            if index >= MAX_SLOTS {
                return Err(Error::new(param.offset, "transaction state slot limit"));
            }
            if helpers.iter().any(|helper| helper.name == param.name)
                || RESERVED.split_whitespace().any(|name| name == param.name)
                || bindings.contains_key(param.name.as_str())
            {
                return Err(Error::new(param.offset, "reserved or duplicate name"));
            }
            bindings.insert(
                param.name.as_str(),
                Binding::Slot {
                    slot: Slot(index),
                    mutable: param.mutable,
                },
            );
        }
        lower.scopes.push(bindings);
        lower.slots = params.len();
    }
    if lower.block(&program.body)? {
        return Err(Error::new(0, "not all paths provably return"));
    }
    let magic = if state_parameters.is_some() {
        super::transaction::MAGIC
    } else {
        MAGIC
    };
    let mut out = magic.to_vec();
    out.extend_from_slice(&(lower.slots as u32).to_le_bytes());
    for step in lower.steps {
        step.encode(&mut out);
    }
    out.push(0);
    if out.len() > MAX_BYTECODE_BYTES {
        return Err(Error::new(0, "invalid bytecode header or size"));
    }
    if state_parameters.is_some() {
        super::verify_dur3(&out)?;
    } else {
        verify(&out)?;
    }
    Ok(out)
}

#[derive(Debug)]
struct Instruction {
    offset: usize,
    step: Step,
}

#[derive(Debug)]
pub(super) struct Program {
    instructions: Vec<Instruction>,
    slots: usize,
}

impl Program {
    pub(super) fn first_store_in_suffix(&self, prefix: usize) -> Option<(usize, u32, u32)> {
        self.instructions
            .iter()
            .enumerate()
            .find_map(|(pc, instr)| {
                match instr.step {
                    Step::Store(Slot(slot), _) if slot >= prefix => {
                        // Verification bounds both indices before construction.
                        Some((slot, pc as u32, instr.offset as u32))
                    }
                    _ => None,
                }
            })
    }

    pub(super) fn len(&self) -> usize {
        self.instructions.len()
    }
    pub(super) fn slots(&self) -> usize {
        self.slots
    }
}

#[derive(Clone, Copy)]
enum EntrySlots {
    Undefined,
    CallerSeeded,
}

pub(super) fn verify(code: &[u8]) -> Result<Program, Error> {
    verify_with_entry(code, EntrySlots::Undefined)
}

pub(super) fn verify_seeded(code: &[u8]) -> Result<Program, Error> {
    verify_with_entry(code, EntrySlots::CallerSeeded)
}

fn verify_with_entry(code: &[u8], entry_slots: EntrySlots) -> Result<Program, Error> {
    let mut pos = MAGIC.len();
    let slots = ordinal(code, &mut pos)?;
    if slots > MAX_SLOTS {
        return Err(Error::new(MAGIC.len(), "local slot limit"));
    }
    let mut instructions = Vec::new();
    loop {
        let offset = pos;
        let [opcode] = read(code, &mut pos)?;
        if opcode == 0 {
            if pos != code.len() {
                return Err(Error::new(pos, "trailing bytecode"));
            }
            break;
        }
        let pc = instructions.len();
        if pc >= MAX_INSTRUCTIONS {
            return Err(Error::new(offset, "instruction limit"));
        }
        let step = match opcode {
            BRANCH => Step::IfZero(
                Register::decode(code, &mut pos, pc)?,
                ordinal(code, &mut pos)?,
            ),
            JUMP => Step::Jump(ordinal(code, &mut pos)?),
            RETURN => Step::Return(Register::decode(code, &mut pos, pc)?),
            LOAD_LOCAL => Step::Load(Slot::decode(code, &mut pos, slots)?),
            STORE_LOCAL => Step::Store(
                Slot::decode(code, &mut pos, slots)?,
                Register::decode(code, &mut pos, pc)?,
            ),
            op => Step::Value(Operation::decode(op, code, &mut pos, pc, offset)?),
        };
        instructions.push(Instruction { offset, step });
    }
    let program = Program {
        instructions,
        slots,
    };
    verify_graph(&program, entry_slots)?;
    Ok(program)
}

fn intersect(slot: &mut Option<Vec<u64>>, live: &[u64]) -> bool {
    if let Some(incoming) = slot {
        let mut changed = false;
        for (lhs, rhs) in incoming.iter_mut().zip(live) {
            let next = *lhs & *rhs;
            changed |= next != *lhs;
            *lhs = next;
        }
        changed
    } else {
        *slot = Some(live.to_vec());
        true
    }
}

fn verify_graph(program: &Program, entry_slots: EntrySlots) -> Result<(), Error> {
    let count = program.len();
    if count == 0 {
        return Err(Error::new(MAGIC.len() + 4, "empty program"));
    }
    for (pc, Instruction { offset, step }) in program.instructions.iter().enumerate() {
        let valid_target = match *step {
            Step::Jump(target) | Step::IfZero(_, target) => target < count,
            _ => true,
        };
        if !valid_target {
            return Err(Error::new(*offset, "invalid jump target"));
        }
        if step
            .successors(pc)
            .into_iter()
            .flatten()
            .any(|next| next >= count)
        {
            return Err(Error::new(*offset, "control flow falls off end"));
        }
    }

    let words = (count + program.slots).div_ceil(BITS);
    let mut incoming = vec![None; count];
    // This state includes the first (implicit) entry edge. A backedge can
    // never make a location defined before the first instruction.
    let mut entry = vec![0; words];
    if let EntrySlots::CallerSeeded = entry_slots {
        for slot in count..count + program.slots {
            entry[slot / BITS] |= 1_u64 << (slot % BITS);
        }
    }
    incoming[0] = Some(entry);
    let mut work = VecDeque::from([0]);
    let mut queued = vec![false; count];
    queued[0] = true;
    let mut budget = MAX_VERIFY_WORK;
    while let Some(pc) = work.pop_front() {
        queued[pc] = false;
        let Instruction { offset, step } = program.instructions[pc];
        // Bound cloning, successor scanning, and each intersection. No
        // host-dependent timing or iteration order affects acceptance.
        budget = budget.checked_sub(2 + words * 3).ok_or(Error::new(
            offset,
            "control-flow verification budget exceeded",
        ))?;
        let mut live = incoming[pc].as_ref().expect("queued state exists").clone();
        if let Some(write) = step.writes(pc, count) {
            live[write / BITS] |= 1_u64 << (write % BITS);
        }
        for next in step.successors(pc).into_iter().flatten() {
            if intersect(&mut incoming[next], &live) && !queued[next] {
                queued[next] = true;
                work.push_back(next);
            }
        }
    }
    for (pc, Instruction { offset, step }) in program.instructions.iter().enumerate() {
        let live = incoming[pc]
            .as_ref()
            .ok_or(Error::new(*offset, "unreachable instruction"))?;
        let initialized = |id: usize| live[id / BITS] & (1_u64 << (id % BITS)) != 0;
        for Register(reg) in step.register_reads().into_iter().flatten() {
            if !initialized(reg) {
                return Err(Error::new(*offset, "register not initialized on all paths"));
            }
        }
        if let Step::Load(slot) = step {
            if !initialized(count + slot.0) {
                return Err(Error::new(*offset, "local not initialized on all paths"));
            }
        }
    }
    Ok(())
}

fn evaluate(operation: Operation, values: &[i64]) -> Result<i64, Dur2Trap> {
    match operation {
        Operation::Int(value) => Ok(value),
        Operation::Copy(source) => Ok(source.load(values)),
        Operation::Negate(source) => source
            .load(values)
            .checked_neg()
            .ok_or(Dur2Trap::IntegerOverflow),
        Operation::Binary(operator, lhs, rhs) => {
            let lhs = lhs.load(values);
            let rhs = rhs.load(values);
            if matches!(operator, Binary::Div | Binary::Rem) && rhs == 0 {
                return Err(Dur2Trap::DivisionByZero);
            }
            operator.execute(lhs, rhs).ok_or(Dur2Trap::IntegerOverflow)
        }
    }
}

pub(super) fn execute_metered(program: &Program, fuel: u64) -> Result<Dur2Outcome, Dur2FuelLimit> {
    let mut locals = vec![0; program.slots];
    execute_with_slots(program, &mut locals, fuel)
}

pub(super) fn execute_with_slots(
    program: &Program,
    locals: &mut [i64],
    fuel: u64,
) -> Result<Dur2Outcome, Dur2FuelLimit> {
    if fuel > DUR2_MAX_FUEL {
        return Err(Dur2FuelLimit);
    }
    debug_assert_eq!(program.slots, locals.len());
    let mut values = vec![0; program.len()];
    let mut pc = 0;
    let mut fuel_used = 0;
    loop {
        // Private verified programs begin at 0 and never fall off the end;
        // every structural successor and operand is checked before running.
        let Instruction { offset, step } = program.instructions[pc];
        let trap = |code, fuel_used| Dur2Outcome {
            result: Dur2Result::Trapped {
                code,
                pc: pc as u32,
                offset: offset as u32,
            },
            fuel_used,
        };
        if fuel_used == fuel {
            return Ok(trap(Dur2Trap::FuelExhausted, fuel_used));
        }
        fuel_used += 1;
        match step {
            Step::Value(value) => {
                match evaluate(value, &values) {
                    Ok(value) => values[pc] = value,
                    Err(code) => return Ok(trap(code, fuel_used)),
                }
                pc += 1;
            }
            Step::Load(slot) => {
                values[pc] = locals[slot.0];
                pc += 1;
            }
            Step::Store(slot, reg) => {
                locals[slot.0] = reg.load(&values);
                pc += 1;
            }
            Step::IfZero(reg, target) => {
                pc = if reg.load(&values) == 0 {
                    target
                } else {
                    pc + 1
                };
            }
            Step::Jump(target) => pc = target,
            Step::Return(reg) => {
                return Ok(Dur2Outcome {
                    result: Dur2Result::Returned(reg.load(&values)),
                    fuel_used,
                })
            }
        }
    }
}

/// Adapt the frozen outcome to previous DUR2 callers without changing the
/// existing error text or pass/fail behavior.
pub(super) fn execute(program: &Program, fuel: usize) -> Result<i64, Error> {
    let fuel = u64::try_from(fuel).map_err(|_| Error::new(0, "execution fuel limit"))?;
    let outcome =
        execute_metered(program, fuel).map_err(|_| Error::new(0, "execution fuel limit"))?;
    match outcome.result {
        Dur2Result::Returned(value) => Ok(value),
        Dur2Result::Trapped { code, pc, offset } => {
            let message = match code {
                Dur2Trap::FuelExhausted => "fuel exhausted",
                Dur2Trap::IntegerOverflow
                    if matches!(
                        program.instructions[pc as usize].step,
                        Step::Value(Operation::Negate(_))
                    ) =>
                {
                    "overflow"
                }
                Dur2Trap::IntegerOverflow | Dur2Trap::DivisionByZero => "arithmetic trap",
            };
            Err(Error::new(offset as usize, message))
        }
    }
}
