//! DUR0: the bounded, single-type bytecode for the legacy arithmetic language.
//! Decoding and structural verification finish before any instruction executes.

use crate::{ast::Expr, diagnostic::Error};
use std::collections::BTreeMap;

const MAGIC: &[u8; 4] = b"DUR0";
pub const MAX_BYTECODE_BYTES: usize = 100_000;
pub const MAX_INSTRUCTIONS: usize = 10_000;

#[derive(Clone, Copy, Debug)]
struct Register(usize);

impl Register {
    fn encode(self, out: &mut Vec<u8>) {
        // Every register is an instruction index below MAX_INSTRUCTIONS.
        out.extend_from_slice(&(self.0 as u32).to_le_bytes());
    }

    fn decode(code: &[u8], pos: &mut usize, defined: usize) -> Result<Self, Error> {
        let start = *pos;
        let raw = u32::from_le_bytes(read(code, pos)?);
        match usize::try_from(raw) {
            Ok(id) if id < defined => Ok(Self(id)),
            _ => Err(Error::new(start, "invalid register")),
        }
    }

    fn load(self, values: &[i64]) -> i64 {
        // The verifier only makes a Register from an already-defined index.
        values[self.0]
    }
}

#[derive(Clone, Copy, Debug)]
enum Binary {
    Add,
    Sub,
    Mul,
    Div,
    Rem,
}

impl Binary {
    fn decode(op: u8) -> Option<Self> {
        Some(match op {
            b'+' => Self::Add,
            b'-' => Self::Sub,
            b'*' => Self::Mul,
            b'/' => Self::Div,
            b'%' => Self::Rem,
            _ => return None,
        })
    }

    fn encode(self) -> u8 {
        match self {
            Self::Add => b'+',
            Self::Sub => b'-',
            Self::Mul => b'*',
            Self::Div => b'/',
            Self::Rem => b'%',
        }
    }

    fn execute(self, lhs: i64, rhs: i64) -> Option<i64> {
        match self {
            Self::Add => lhs.checked_add(rhs),
            Self::Sub => lhs.checked_sub(rhs),
            Self::Mul => lhs.checked_mul(rhs),
            Self::Div => lhs.checked_div(rhs),
            Self::Rem => lhs.checked_rem(rhs),
        }
    }
}

/// All instructions take or produce only i64 values. Each destination is the
/// instruction's ordinal; registers cannot be overwritten.
#[derive(Clone, Copy, Debug)]
enum Operation {
    Int(i64),
    Copy(Register),
    Negate(Register),
    Binary(Binary, Register, Register),
}

impl Operation {
    fn encode(self, out: &mut Vec<u8>) {
        match self {
            Self::Int(value) => {
                out.push(1);
                out.extend_from_slice(&value.to_le_bytes());
            }
            Self::Copy(source) => {
                out.push(2);
                source.encode(out);
            }
            Self::Negate(source) => {
                out.push(3);
                source.encode(out);
            }
            Self::Binary(op, lhs, rhs) => {
                out.push(op.encode());
                lhs.encode(out);
                rhs.encode(out);
            }
        }
    }
}

#[derive(Debug)]
struct Instruction {
    offset: usize,
    operation: Operation,
}

/// Fully checked straight-line bytecode. Its private instructions cannot be
/// mutated or initialized without verifying the wire bytes.
#[derive(Debug)]
pub struct VerifiedProgram {
    instructions: Vec<Instruction>,
}

impl VerifiedProgram {
    pub fn instruction_count(&self) -> usize {
        self.instructions.len()
    }

    /// Run using only a bounded vector of i64 registers. There are no calls,
    /// mutable host state, or host capabilities in this format.
    pub fn execute(&self) -> Result<i64, Error> {
        let mut values = Vec::with_capacity(self.instructions.len());
        for Instruction { offset, operation } in &self.instructions {
            let value = match *operation {
                Operation::Int(value) => value,
                Operation::Copy(source) => source.load(&values),
                Operation::Negate(source) => source
                    .load(&values)
                    .checked_neg()
                    .ok_or(Error::new(*offset, "overflow"))?,
                Operation::Binary(op, lhs, rhs) => op
                    .execute(lhs.load(&values), rhs.load(&values))
                    .ok_or(Error::new(*offset, "arithmetic trap"))?,
            };
            values.push(value);
        }
        // Verification guarantees a nonempty instruction sequence. Keep a
        // fallible return even if that invariant were accidentally broken.
        values.last().copied().ok_or(Error::new(0, "empty program"))
    }
}

pub fn build(source: &str) -> Result<Vec<u8>, Error> {
    let program = crate::compile(source)?;
    if program.nodes.len() > MAX_INSTRUCTIONS {
        return Err(Error::new(0, "instruction limit"));
    }
    let mut out = MAGIC.to_vec();
    let mut names = BTreeMap::new();
    let mut locals = program.locals.iter().peekable();
    for (index, node) in program.nodes.iter().enumerate() {
        let op = match &node.expr {
            Expr::Int(value) => Operation::Int(*value),
            Expr::Name(name) => Operation::Copy(
                *names
                    .get(name.as_str())
                    .ok_or(Error::new(node.offset, "unknown name"))?,
            ),
            Expr::Neg(source) => Operation::Negate(Register(*source)),
            Expr::Binary(op, lhs, rhs) => Operation::Binary(
                Binary::decode(*op).ok_or(Error::new(node.offset, "unknown opcode"))?,
                Register(*lhs),
                Register(*rhs),
            ),
        };
        op.encode(&mut out);
        if let Some(local) = locals.next_if(|local| local.value == index) {
            names.insert(local.name.as_str(), Register(index));
        }
    }
    out.push(0);
    if out.len() > MAX_BYTECODE_BYTES {
        return Err(Error::new(0, "invalid bytecode header or size"));
    }
    Ok(out)
}

fn read<const N: usize>(code: &[u8], pos: &mut usize) -> Result<[u8; N], Error> {
    let start = *pos;
    let end = start
        .checked_add(N)
        .ok_or(Error::new(start, "offset overflow"))?;
    let bytes = code
        .get(start..end)
        .ok_or(Error::new(start, "truncated bytecode"))?;
    *pos = end;
    bytes
        .try_into()
        .map_err(|_| Error::new(start, "invalid operand"))
}

/// Decode and verify the entire input before it may be executed. An
/// arithmetic error is not structural; programs that trap are verifiable.
pub fn verify(code: &[u8]) -> Result<VerifiedProgram, Error> {
    if code.len() > MAX_BYTECODE_BYTES || !code.starts_with(MAGIC) {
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
            if instructions.is_empty() {
                return Err(Error::new(offset, "empty program"));
            }
            return Ok(VerifiedProgram { instructions });
        }
        let defined = instructions.len();
        if defined == MAX_INSTRUCTIONS {
            return Err(Error::new(offset, "instruction limit"));
        }
        let operation = match opcode {
            1 => Operation::Int(i64::from_le_bytes(read(code, &mut pos)?)),
            2 => Operation::Copy(Register::decode(code, &mut pos, defined)?),
            3 => Operation::Negate(Register::decode(code, &mut pos, defined)?),
            opcode => {
                let op = Binary::decode(opcode).ok_or(Error::new(offset, "unknown opcode"))?;
                let lhs = Register::decode(code, &mut pos, defined)?;
                let rhs = Register::decode(code, &mut pos, defined)?;
                Operation::Binary(op, lhs, rhs)
            }
        };
        instructions.push(Instruction { offset, operation });
    }
}

/// Compatibility entry point: verify before running, even if an early
/// instruction would trap.
pub fn execute(code: &[u8]) -> Result<i64, Error> {
    verify(code)?.execute()
}
