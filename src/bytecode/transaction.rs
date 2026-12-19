//! No-host transaction API. The caller retains its immutable input snapshot.
use super::{
    loop_flow, read, Dur2FuelLimit, Dur2Result, Dur2Trap, Error, DUR2_MAX_FUEL, MAX_BYTECODE_BYTES,
};
use std::fmt;

pub(super) const MAGIC: &[u8; 4] = b"DUR3";
const SNAPSHOT_MAGIC: &[u8; 4] = b"D3S1";

pub const DUR3_PROFILE_ID: &str = "dur3-transaction-v1";
pub const DUR3_ARGS_PROFILE_ID: &str = "dur3-args-v1";
pub const DUR3_DEFAULT_FUEL: u64 = super::DUR2_DEFAULT_FUEL;
pub const DUR3_MAX_FUEL: u64 = DUR2_MAX_FUEL;
pub const DUR3_MAX_STATE_SLOTS: usize = loop_flow::MAX_SLOTS;
pub const DUR3_MAX_STATE_BYTES: usize = 8 + 8 * DUR3_MAX_STATE_SLOTS;

#[derive(Clone, Debug, PartialEq, Eq)]
pub enum Dur3Result {
    Committed {
        value: i64,
        state: Vec<i64>,
    },
    RolledBack {
        code: Dur2Trap,
        pc: u32,
        offset: u32,
    },
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Dur3Outcome {
    pub fuel_used: u64,
    pub result: Dur3Result,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Dur3RequestError {
    StateLength { expected: usize, actual: usize },
    FuelLimit,
}
impl fmt::Display for Dur3RequestError {
    fn fmt(&self, out: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::StateLength { expected, actual } => {
                write!(out, "expected {expected} state slots, got {actual}")
            }
            Self::FuelLimit => out.write_str("execution fuel limit"),
        }
    }
}
impl std::error::Error for Dur3RequestError {}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Dur3ArgsError {
    SlotCount {
        expected: usize,
        state: usize,
        arguments: usize,
    },
    ReadOnlyWrite {
        slot: usize,
        pc: u32,
        offset: u32,
    },
    FuelLimit,
}

impl fmt::Display for Dur3ArgsError {
    fn fmt(&self, out: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::SlotCount {
                expected,
                state,
                arguments,
            } => {
                write!(out, "expected {expected} total slots, got {state} state slots and {arguments} argument slots")
            }
            Self::ReadOnlyWrite { slot, pc, offset } => {
                write!(out, "read-only DUR3 argument slot {slot} written at instruction {pc}, byte {offset}")
            }
            Self::FuelLimit => out.write_str("execution fuel limit"),
        }
    }
}

impl std::error::Error for Dur3ArgsError {}

#[derive(Debug)]
pub struct VerifiedDur3 {
    program: loop_flow::Program,
}

impl VerifiedDur3 {
    pub fn instruction_count(&self) -> usize {
        self.program.len()
    }

    pub fn state_slots(&self) -> usize {
        self.program.slots()
    }

    /// The caller's state is never writable. Return discloses a resulting
    /// snapshot; a trap drops the staged mutations without exposing them.
    pub fn execute_transaction(
        &self,
        input: &[i64],
        fuel: u64,
    ) -> Result<Dur3Outcome, Dur3RequestError> {
        let expected = self.state_slots();
        if input.len() != expected {
            return Err(Dur3RequestError::StateLength {
                expected,
                actual: input.len(),
            });
        }
        if fuel > DUR3_MAX_FUEL {
            return Err(Dur3RequestError::FuelLimit);
        }
        self.execute_scratch(input.to_vec(), input.len(), fuel)
            .map_err(|_| Dur3RequestError::FuelLimit)
    }

    pub(super) fn first_argument_write(&self, prefix: usize) -> Option<(usize, u32, u32)> {
        self.program.first_store_in_suffix(prefix)
    }

    /// The caller chooses a persistent state prefix and read-only parameter
    /// suffix. Reject any verified store to the suffix before consuming fuel.
    /// A commit discloses only the resulting state prefix.
    pub fn execute_with_arguments(
        &self,
        state: &[i64],
        arguments: &[i64],
        fuel: u64,
    ) -> Result<Dur3Outcome, Dur3ArgsError> {
        let expected = self.state_slots();
        if state.len().checked_add(arguments.len()) != Some(expected) {
            return Err(Dur3ArgsError::SlotCount {
                expected,
                state: state.len(),
                arguments: arguments.len(),
            });
        }
        if let Some((slot, pc, offset)) = self.first_argument_write(state.len()) {
            return Err(Dur3ArgsError::ReadOnlyWrite { slot, pc, offset });
        }
        if fuel > DUR3_MAX_FUEL {
            return Err(Dur3ArgsError::FuelLimit);
        }
        let mut scratch = Vec::with_capacity(expected);
        scratch.extend_from_slice(state);
        scratch.extend_from_slice(arguments);
        self.execute_scratch(scratch, state.len(), fuel)
            .map_err(|_| Dur3ArgsError::FuelLimit)
    }

    fn execute_scratch(
        &self,
        mut scratch: Vec<i64>,
        committed_slots: usize,
        fuel: u64,
    ) -> Result<Dur3Outcome, Dur2FuelLimit> {
        let outcome = loop_flow::execute_with_slots(&self.program, &mut scratch, fuel)?;
        let result = match outcome.result {
            Dur2Result::Returned(value) => {
                scratch.truncate(committed_slots);
                Dur3Result::Committed {
                    value,
                    state: scratch,
                }
            }
            Dur2Result::Trapped { code, pc, offset } => Dur3Result::RolledBack { code, pc, offset },
        };
        Ok(Dur3Outcome {
            fuel_used: outcome.fuel_used,
            result,
        })
    }
}

/// Admit only the distinct transactional wire. Old DUR0/1/2 programs do
/// not implicitly acquire initialized caller slots.
pub fn verify_dur3(code: &[u8]) -> Result<VerifiedDur3, Error> {
    if code.len() > MAX_BYTECODE_BYTES || !code.starts_with(MAGIC) {
        return Err(Error::new(0, "invalid DUR3 bytecode header or size"));
    }
    Ok(VerifiedDur3 {
        program: loop_flow::verify_seeded(code)?,
    })
}

pub fn encode_dur3_state(state: &[i64]) -> Result<Vec<u8>, Error> {
    if state.len() > DUR3_MAX_STATE_SLOTS {
        return Err(Error::new(4, "state slot limit"));
    }
    let mut out = Vec::with_capacity(8 + state.len() * 8);
    out.extend_from_slice(SNAPSHOT_MAGIC);
    out.extend_from_slice(&(state.len() as u32).to_le_bytes());
    for cell in state {
        out.extend_from_slice(&cell.to_le_bytes());
    }
    Ok(out)
}

pub fn decode_dur3_state(wire: &[u8]) -> Result<Vec<i64>, Error> {
    if wire.len() > DUR3_MAX_STATE_BYTES || !wire.starts_with(SNAPSHOT_MAGIC) {
        return Err(Error::new(0, "invalid DUR3 state header or size"));
    }
    let mut pos = SNAPSHOT_MAGIC.len();
    let raw = u32::from_le_bytes(read(wire, &mut pos)?);
    let count = usize::try_from(raw).map_err(|_| Error::new(4, "state slot limit"))?;
    if count > DUR3_MAX_STATE_SLOTS {
        return Err(Error::new(4, "state slot limit"));
    }
    if wire.len() != 8 + count * 8 {
        return Err(Error::new(4, "DUR3 state size does not match slot count"));
    }
    let mut result = Vec::with_capacity(count);
    for _ in 0..count {
        result.push(i64::from_le_bytes(read(wire, &mut pos)?));
    }
    Ok(result)
}
