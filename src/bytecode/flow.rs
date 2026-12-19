use super::{read, Binary, Error, Operation, Register, MAX_BYTECODE_BYTES, MAX_INSTRUCTIONS};
use crate::{
    ast::{Expr, ExprId, Node},
    check::RESERVED,
    lexer,
    parser::{self, FlowTail},
};
use std::collections::BTreeMap;

pub(super) const MAGIC: &[u8; 4] = b"DUR1";
const BRANCH: u8 = 4;
const JUMP: u8 = 5;
const RETURN: u8 = 6;
const WORD_BITS: usize = u64::BITS as usize;

#[derive(Clone, Copy, Debug)]
enum Step {
    Value(Operation),
    IfZero(Register, usize),
    Jump(usize),
    Return(Register),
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
        }
    }

    fn operands(self) -> [Option<Register>; 2] {
        match self {
            Self::Value(value) => value.operands(),
            Self::IfZero(reg, _) | Self::Return(reg) => [Some(reg), None],
            Self::Jump(_) => [None, None],
        }
    }
}

#[derive(Debug)]
pub(super) struct Instruction {
    offset: usize,
    step: Step,
}

struct Lower<'a> {
    nodes: &'a [Node],
    names: BTreeMap<&'a str, Register>,
    // Every parsed expression node lowers once, in source order. The
    // inserted control instructions mean node indices differ from registers.
    regs: Vec<Register>,
    steps: Vec<Step>,
}

impl<'a> Lower<'a> {
    fn add(&mut self, step: Step, offset: usize) -> Result<Register, Error> {
        if self.steps.len() >= MAX_INSTRUCTIONS {
            return Err(Error::new(offset, "instruction limit"));
        }
        let reg = Register(self.steps.len());
        self.steps.push(step);
        Ok(reg)
    }

    fn node_reg(&self, node: ExprId, offset: usize) -> Result<Register, Error> {
        self.regs
            .get(node)
            .copied()
            .ok_or(Error::new(offset, "invalid expression operand"))
    }

    fn lower_expr(&mut self, root: ExprId) -> Result<Register, Error> {
        let span = self
            .nodes
            .get(self.regs.len()..=root)
            .filter(|nodes| !nodes.is_empty())
            .ok_or(Error::new(0, "invalid expression root"))?;
        for node in span {
            let code = match &node.expr {
                Expr::Call(..) => {
                    return Err(Error::new(
                        node.offset,
                        "helper calls require transaction source",
                    ))
                }
                Expr::Int(value) => Operation::Int(*value),
                Expr::Name(name) => Operation::Copy(
                    *self
                        .names
                        .get(name.as_str())
                        .ok_or(Error::new(node.offset, "unknown variable"))?,
                ),
                Expr::Neg(value) => Operation::Negate(self.node_reg(*value, node.offset)?),
                Expr::Binary(op, left, right) => Operation::Binary(
                    Binary::decode(*op).ok_or(Error::new(node.offset, "unknown opcode"))?,
                    self.node_reg(*left, node.offset)?,
                    self.node_reg(*right, node.offset)?,
                ),
            };
            let reg = self.add(Step::Value(code), node.offset)?;
            self.regs.push(reg);
        }
        self.node_reg(root, 0)
    }

    fn lower_tail(&mut self, tail: &FlowTail) -> Result<(), Error> {
        match tail {
            FlowTail::Return(value) => {
                let reg = self.lower_expr(*value)?;
                self.add(Step::Return(reg), self.nodes[*value].offset)?;
            }
            FlowTail::If { condition, yes, no } => {
                let reg = self.lower_expr(*condition)?;
                let at = self.add(Step::IfZero(reg, 0), self.nodes[*condition].offset)?;
                // A source arm is exhaustive and always ends in a return;
                // there is no need to jump over the else arm.
                self.lower_tail(yes)?;
                self.steps[at.0] = Step::IfZero(reg, self.steps.len());
                self.lower_tail(no)?;
            }
        }
        Ok(())
    }
}

/// Compile the explicitly selected DUR1 source subset. The default `build`
/// continues to produce DUR0. The emitted wire must pass its own verifier.
pub fn build_flow(source: &str) -> Result<Vec<u8>, Error> {
    let program = parser::parse_flow(&lexer::lex(source)?)?;
    let mut lower = Lower {
        nodes: &program.nodes,
        regs: Vec::new(),
        names: BTreeMap::new(),
        steps: Vec::new(),
    };
    for local in &program.locals {
        let reg = lower.lower_expr(local.value)?;
        if RESERVED.split_whitespace().any(|name| name == local.name)
            || lower.names.insert(&local.name, reg).is_some()
        {
            return Err(Error::new(local.offset, "reserved or duplicate name"));
        }
    }
    lower.lower_tail(&program.tail)?;
    let mut bytes = MAGIC.to_vec();
    for step in lower.steps {
        step.encode(&mut bytes);
    }
    bytes.push(0);
    if bytes.len() > MAX_BYTECODE_BYTES {
        return Err(Error::new(0, "invalid bytecode header or size"));
    }
    verify(&bytes)?;
    Ok(bytes)
}

fn target(code: &[u8], pos: &mut usize) -> Result<usize, Error> {
    let offset = *pos;
    usize::try_from(u32::from_le_bytes(read(code, pos)?))
        .map_err(|_| Error::new(offset, "invalid jump target"))
}

pub(super) fn verify(code: &[u8]) -> Result<Vec<Instruction>, Error> {
    // At minimum the wire has a header, an instruction, and a sentinel.
    if code.len() < MAGIC.len() + 2 {
        return Err(Error::new(0, "invalid bytecode header or size"));
    }
    let mut pos = MAGIC.len();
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
                target(code, &mut pos)?,
            ),
            JUMP => Step::Jump(target(code, &mut pos)?),
            RETURN => Step::Return(Register::decode(code, &mut pos, pc)?),
            op => Step::Value(Operation::decode(op, code, &mut pos, pc, offset)?),
        };
        instructions.push(Instruction { offset, step });
    }
    verify_graph(&instructions)?;
    Ok(instructions)
}

fn intersect(slot: &mut Option<Vec<u64>>, live: Vec<u64>) {
    if let Some(incoming) = slot {
        for (lhs, rhs) in incoming.iter_mut().zip(live) {
            *lhs &= rhs;
        }
    } else {
        *slot = Some(live);
    }
}

fn verify_graph(instructions: &[Instruction]) -> Result<(), Error> {
    let count = instructions.len();
    if count == 0 {
        return Err(Error::new(0, "empty program"));
    }
    // A forward edge only reaches an ordinal not yet processed. So this
    // single pass sees every predecessor before relying on its intersection.
    let mut incoming = vec![None; count];
    incoming[0] = Some(vec![0; count.div_ceil(WORD_BITS)]);
    for (pc, Instruction { offset, step }) in instructions.iter().enumerate() {
        let mut live = incoming[pc]
            .take()
            .ok_or(Error::new(*offset, "unreachable instruction"))?;
        for Register(reg) in step.operands().into_iter().flatten() {
            if live[reg / WORD_BITS] & (1_u64 << (reg % WORD_BITS)) == 0 {
                return Err(Error::new(*offset, "register not initialized on all paths"));
            }
        }
        let mut propagate = |next: usize, state: Vec<u64>| {
            if next <= pc || next >= count {
                return Err(Error::new(*offset, "invalid forward jump target"));
            }
            intersect(&mut incoming[next], state);
            Ok(())
        };
        match step {
            Step::Value(_) => {
                live[pc / WORD_BITS] |= 1_u64 << (pc % WORD_BITS);
                if pc + 1 == count {
                    return Err(Error::new(*offset, "control flow falls off end"));
                }
                propagate(pc + 1, live)?;
            }
            Step::IfZero(_, target) => {
                if pc + 1 == count {
                    return Err(Error::new(*offset, "control flow falls off end"));
                }
                if *target != pc + 1 {
                    propagate(*target, live.clone())?;
                }
                propagate(pc + 1, live)?;
            }
            Step::Jump(target) => propagate(*target, live)?,
            Step::Return(_) => {}
        }
    }
    Ok(())
}

pub(super) fn execute(instructions: &[Instruction], mut fuel: usize) -> Result<i64, Error> {
    let mut values = vec![0; instructions.len()];
    let mut pc = 0;
    while let Some(Instruction { offset, step }) = instructions.get(pc) {
        fuel = fuel
            .checked_sub(1)
            .ok_or(Error::new(*offset, "fuel exhausted"))?;
        match *step {
            Step::Value(value) => {
                values[pc] = value.evaluate(&values, *offset)?;
                pc += 1;
            }
            Step::IfZero(reg, target) => {
                pc = if reg.load(&values) == 0 {
                    target
                } else {
                    pc + 1
                }
            }
            Step::Jump(target) => pc = target,
            Step::Return(reg) => return Ok(reg.load(&values)),
        }
    }
    Err(Error::new(0, "control flow falls off end"))
}
