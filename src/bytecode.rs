//! Portable integer bytecode: DUR0 arithmetic, DUR1 forward flow, DUR2 loops, DUR3 transactions.
//! Decoding and structural verification finish before any instruction executes.

use crate::{ast::Expr, diagnostic::Error};
use std::collections::BTreeMap;

mod flow;
pub use flow::build_flow;
mod loop_flow;
pub use loop_flow::{build_loop, build_transaction};
mod transaction;
pub use transaction::{
    decode_dur3_state, encode_dur3_state, verify_dur3, Dur3ArgsError, Dur3Outcome,
    Dur3RequestError, Dur3Result, VerifiedDur3, DUR3_ARGS_PROFILE_ID, DUR3_DEFAULT_FUEL,
    DUR3_MAX_FUEL, DUR3_MAX_STATE_BYTES, DUR3_MAX_STATE_SLOTS, DUR3_PROFILE_ID,
};

mod state_text;
pub use state_text::{decode_dur3_state_text, encode_dur3_state_text, DUR3_MAX_STATE_TEXT_BYTES};

mod batch;
pub use batch::{
    encode_dur3_batch, verify_dur3_batch, Dur3BatchArgsError, Dur3BatchOutcome, Dur3BatchResult,
    VerifiedDur3Batch, DUR3_BATCH_ARGS_PROFILE_ID, DUR3_BATCH_PROFILE_ID, DUR3_MAX_BATCH_BYTES,
    DUR3_MAX_BATCH_STEPS,
};

const MAGIC: &[u8; 4] = b"DUR0";
pub const MAX_BYTECODE_BYTES: usize = 100_000;
pub const MAX_INSTRUCTIONS: usize = 10_000;
pub const DUR2_PROFILE_ID: &str = "dur2-integer-v1";
pub const DUR2_DEFAULT_FUEL: u64 = 10_000;
pub const DUR2_MAX_FUEL: u64 = 1_000_000;
pub const MAX_EXECUTION_FUEL: usize = DUR2_MAX_FUEL as usize;

/// Numeric traps in the frozen `dur2-integer-v1` profile.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
#[repr(u8)]
pub enum Dur2Trap {
    FuelExhausted = 1,
    IntegerOverflow = 2,
    DivisionByZero = 3,
}

impl Dur2Trap {
    pub const fn code(self) -> u8 {
        self as u8
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Dur2Result {
    Returned(i64),
    Trapped {
        code: Dur2Trap,
        pc: u32,
        offset: u32,
    },
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Dur2Outcome {
    pub fuel_used: u64,
    pub result: Dur2Result,
}

/// An inadmissible fuel request, rejected without executing instructions.
/// Verification errors are also outside the metered runtime outcome.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Dur2FuelLimit;

impl std::fmt::Display for Dur2FuelLimit {
    fn fmt(&self, out: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        out.write_str("execution fuel limit")
    }
}
impl std::error::Error for Dur2FuelLimit {}

/// A verified program in the frozen DUR2 integer profile. It is not a
/// general DUR-language or native executable, and owns no host capabilities.
#[derive(Debug)]
pub struct VerifiedDur2 {
    program: loop_flow::Program,
}

impl VerifiedDur2 {
    pub fn instruction_count(&self) -> usize {
        self.program.len()
    }

    /// Execute with fresh registers and local slots. A valid trap is an
    /// outcome, not a rejection of the wire or of the fuel request.
    pub fn execute_metered(&self, fuel: u64) -> Result<Dur2Outcome, Dur2FuelLimit> {
        loop_flow::execute_metered(&self.program, fuel)
    }
}

/// Verify only DUR2 under `dur2-integer-v1`. DUR0/DUR1 and invalid
/// bytes fail before an execution outcome can be produced.
pub fn verify_dur2(code: &[u8]) -> Result<VerifiedDur2, Error> {
    if code.len() > MAX_BYTECODE_BYTES || !code.starts_with(loop_flow::MAGIC) {
        return Err(Error::new(0, "invalid DUR2 bytecode header or size"));
    }
    Ok(VerifiedDur2 {
        program: loop_flow::verify(code)?,
    })
}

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
        // Verification guarantees the index is in bounds and defined along
        // every structural path leading to this operation.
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

impl Operation {
    fn decode(
        opcode: u8,
        code: &[u8],
        pos: &mut usize,
        defined: usize,
        offset: usize,
    ) -> Result<Self, Error> {
        Ok(match opcode {
            1 => Self::Int(i64::from_le_bytes(read(code, pos)?)),
            2 => Self::Copy(Register::decode(code, pos, defined)?),
            3 => Self::Negate(Register::decode(code, pos, defined)?),
            opcode => {
                let op = Binary::decode(opcode).ok_or(Error::new(offset, "unknown opcode"))?;
                let lhs = Register::decode(code, pos, defined)?;
                let rhs = Register::decode(code, pos, defined)?;
                Self::Binary(op, lhs, rhs)
            }
        })
    }

    fn operands(self) -> [Option<Register>; 2] {
        match self {
            Self::Int(_) => [None, None],
            Self::Copy(a) | Self::Negate(a) => [Some(a), None],
            Self::Binary(_, a, b) => [Some(a), Some(b)],
        }
    }

    fn evaluate(self, values: &[i64], offset: usize) -> Result<i64, Error> {
        Ok(match self {
            Self::Int(value) => value,
            Self::Copy(source) => source.load(values),
            Self::Negate(source) => source
                .load(values)
                .checked_neg()
                .ok_or(Error::new(offset, "overflow"))?,
            Self::Binary(op, lhs, rhs) => op
                .execute(lhs.load(values), rhs.load(values))
                .ok_or(Error::new(offset, "arithmetic trap"))?,
        })
    }
}

#[derive(Debug)]
enum VerifiedCode {
    Legacy(Vec<Instruction>),
    Flow(Vec<flow::Instruction>),
    Loop(VerifiedDur2),
}

/// A fully checked bytecode program. The private instructions cannot be
/// initialized or mutated without verifying the wire bytes.
#[derive(Debug)]
pub struct VerifiedProgram {
    code: VerifiedCode,
}

impl VerifiedProgram {
    pub fn instruction_count(&self) -> usize {
        match &self.code {
            VerifiedCode::Legacy(code) => code.len(),
            VerifiedCode::Flow(code) => code.len(),
            VerifiedCode::Loop(code) => code.instruction_count(),
        }
    }

    /// Run with the default budget. No code has access to host capabilities.
    pub fn execute(&self) -> Result<i64, Error> {
        let fuel = match &self.code {
            VerifiedCode::Loop(_) => DUR2_DEFAULT_FUEL as usize,
            _ => MAX_INSTRUCTIONS,
        };
        self.execute_with_fuel(fuel)
    }

    /// Charge one fuel unit per executed instruction, even if it traps.
    /// The sentinel is not executed and does not cost fuel.
    pub fn execute_with_fuel(&self, fuel: usize) -> Result<i64, Error> {
        match &self.code {
            VerifiedCode::Flow(code) => flow::execute(code, fuel),
            VerifiedCode::Loop(code) => loop_flow::execute(&code.program, fuel),
            VerifiedCode::Legacy(code) => {
                let mut values = Vec::with_capacity(code.len());
                for (pc, Instruction { offset, operation }) in code.iter().enumerate() {
                    if pc >= fuel {
                        return Err(Error::new(*offset, "fuel exhausted"));
                    }
                    values.push(operation.evaluate(&values, *offset)?);
                }
                values.last().copied().ok_or(Error::new(0, "empty program"))
            }
        }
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
            Expr::Call(..) => {
                return Err(Error::new(
                    node.offset,
                    "helper calls require transaction source",
                ))
            }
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
    if code.len() <= MAX_BYTECODE_BYTES && code.starts_with(loop_flow::MAGIC) {
        return Ok(VerifiedProgram {
            code: VerifiedCode::Loop(verify_dur2(code)?),
        });
    }
    if code.len() <= MAX_BYTECODE_BYTES && code.starts_with(flow::MAGIC) {
        return Ok(VerifiedProgram {
            code: VerifiedCode::Flow(flow::verify(code)?),
        });
    }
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
            return Ok(VerifiedProgram {
                code: VerifiedCode::Legacy(instructions),
            });
        }
        let defined = instructions.len();
        if defined == MAX_INSTRUCTIONS {
            return Err(Error::new(offset, "instruction limit"));
        }
        let operation = Operation::decode(opcode, code, &mut pos, defined, offset)?;
        instructions.push(Instruction { offset, operation });
    }
}

/// Compatibility entry point: verify before running, even if an early
/// instruction would trap.
pub fn execute(code: &[u8]) -> Result<i64, Error> {
    verify(code)?.execute()
}
