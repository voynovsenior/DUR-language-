//! Bounded, deterministic reference execution of admitted Genesis IR1–7.
//! This is an experimental interpreter, not the consensus DVM.
use super::genesis::{Function, Module, Op};

const MAX_FUEL: u64 = 1_000_000;
const MAX_TRACE: usize = 4096;
const MAX_TRACE_CELLS: usize = 65_536;

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Value {
    Int(i64),
    Bool(bool),
}
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Phase {
    Before,
    After,
}
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum TrapKind {
    Overflow,
    DivisionByZero,
    InvalidShift,
    FuelExhausted,
}
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct Trap {
    pub kind: TrapKind,
    pub function: String,
    pub pc: usize,
    pub span: (u32, u32),
}
#[derive(Clone, Debug, Eq, PartialEq)]
pub enum Outcome {
    Value(i64),
    Trap(Trap),
}
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct TraceEvent {
    pub function: String,
    pub pc: usize,
    pub span: (u32, u32),
    pub op: Op,
    pub phase: Phase,
    pub depth: usize,
    pub fuel_used: u64,
    pub stack: Vec<Value>,
    pub locals: Vec<i64>,
}
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct RunReport {
    pub outcome: Outcome,
    pub fuel_used: u64,
    pub trace: Vec<TraceEvent>,
    pub trace_truncated: bool,
}

struct Run<'a> {
    module: &'a Module,
    fuel: u64,
    fuel_used: u64,
    max_trace: usize,
    trace: Vec<TraceEvent>,
    cells: usize,
    truncated: bool,
}

struct Frame<'a> {
    function: &'a Function,
    pc: usize,
    depth: usize,
    args: &'a [i64],
    stack: Vec<Value>,
    locals: Vec<i64>,
}

impl Frame<'_> {
    // All stack/operand accesses follow the admitted IR's proven stack shape.
    fn pop_int(&mut self) -> i64 {
        match self.stack.pop().expect("validated stack") {
            Value::Int(i) => i,
            Value::Bool(_) => unreachable!("validated integer stack"),
        }
    }

    fn operands(&mut self) -> (i64, i64) {
        let right = self.pop_int();
        let left = self.pop_int();
        (left, right)
    }

    fn trap(&self, kind: TrapKind) -> Trap {
        Trap {
            kind,
            function: self.function.name.clone(),
            pc: self.pc,
            span: self.function.span,
        }
    }
}

impl Run<'_> {
    fn record(&mut self, frame: &Frame<'_>, op: Op, phase: Phase) {
        if self.max_trace == 0 || self.truncated {
            return;
        }
        let cells = frame.stack.len() + frame.locals.len();
        if self.trace.len() == self.max_trace || cells > MAX_TRACE_CELLS - self.cells {
            self.truncated = true;
            return;
        }
        self.cells += cells;
        self.trace.push(TraceEvent {
            function: frame.function.name.clone(),
            pc: frame.pc,
            span: frame.function.span,
            op,
            phase,
            depth: frame.depth,
            fuel_used: self.fuel_used,
            stack: frame.stack.clone(),
            locals: frame.locals.clone(),
        });
    }

    fn call(&mut self, idx: usize, args: &[i64], depth: usize) -> Result<i64, Trap> {
        let mut frame = Frame {
            function: &self.module.functions[idx],
            pc: 0,
            depth,
            args,
            stack: Vec::new(),
            locals: Vec::new(),
        };
        while let Some(&op) = frame.function.ops.get(frame.pc) {
            self.record(&frame, op, Phase::Before);
            if self.fuel_used == self.fuel {
                return Err(frame.trap(TrapKind::FuelExhausted));
            }
            self.fuel_used += 1;
            let mut next = frame.pc + 1;
            let mut returned = None;
            match op {
                Op::Arg(i) => frame.stack.push(Value::Int(frame.args[i])),
                Op::Const(i) => frame.stack.push(Value::Int(i)),
                Op::Add | Op::Sub | Op::Mul | Op::Div | Op::Rem => {
                    let (left, right) = frame.operands();
                    if matches!(op, Op::Div | Op::Rem) && right == 0 {
                        return Err(frame.trap(TrapKind::DivisionByZero));
                    }
                    let value = match op {
                        Op::Add => left.checked_add(right),
                        Op::Sub => left.checked_sub(right),
                        Op::Mul => left.checked_mul(right),
                        Op::Div => left.checked_div(right),
                        Op::Rem => left.checked_rem(right),
                        _ => unreachable!(),
                    }
                    .ok_or_else(|| frame.trap(TrapKind::Overflow))?;
                    frame.stack.push(Value::Int(value));
                }
                Op::BitAnd | Op::BitOr | Op::BitXor => {
                    let (left, right) = frame.operands();
                    let value = match op {
                        Op::BitAnd => left & right,
                        Op::BitOr => left | right,
                        Op::BitXor => left ^ right,
                        _ => unreachable!(),
                    };
                    frame.stack.push(Value::Int(value));
                }
                Op::Shl | Op::Shr => {
                    let (left, right) = frame.operands();
                    if !(0..=63).contains(&right) {
                        return Err(frame.trap(TrapKind::InvalidShift));
                    }
                    let count = right as u32;
                    let value = if op == Op::Shl {
                        // ADR 0131: count checked above; the low word alone
                        // is insufficient. A sign-extending inverse shift
                        // recovers the original iff mathematical a*2^n fits.
                        let candidate = left.wrapping_shl(count);
                        if candidate >> count != left {
                            return Err(frame.trap(TrapKind::Overflow));
                        }
                        candidate
                    } else {
                        // Rust signed right shift extends the sign.
                        left >> count
                    };
                    frame.stack.push(Value::Int(value));
                }
                Op::BitNot => {
                    let value = !frame.pop_int();
                    frame.stack.push(Value::Int(value));
                }
                Op::Neg => {
                    let value = frame
                        .pop_int()
                        .checked_neg()
                        .ok_or_else(|| frame.trap(TrapKind::Overflow))?;
                    frame.stack.push(Value::Int(value));
                }
                Op::Bind(_) => {
                    let value = frame.pop_int();
                    frame.locals.push(value);
                }
                Op::Local(i) => frame.stack.push(Value::Int(frame.locals[i])),
                Op::Call(callee) => {
                    let n = self.module.functions[callee].params.len();
                    let mut args = Vec::with_capacity(n);
                    for _ in 0..n {
                        args.push(frame.pop_int());
                    }
                    args.reverse();
                    let value = self.call(callee, &args, depth + 1)?;
                    frame.stack.push(Value::Int(value));
                }
                Op::Eq | Op::Ne | Op::Lt | Op::Le | Op::Gt | Op::Ge => {
                    let (left, right) = frame.operands();
                    let value = match op {
                        Op::Eq => left == right,
                        Op::Ne => left != right,
                        Op::Lt => left < right,
                        Op::Le => left <= right,
                        Op::Gt => left > right,
                        Op::Ge => left >= right,
                        _ => unreachable!(),
                    };
                    frame.stack.push(Value::Bool(value));
                }
                Op::BranchFalse(target) => {
                    match frame.stack.pop().expect("validated branch stack") {
                        Value::Bool(false) => next = target,
                        Value::Bool(true) => (),
                        Value::Int(_) => unreachable!("validated Boolean branch"),
                    }
                }
                Op::Ret => returned = Some(frame.pop_int()),
            }
            self.record(&frame, op, Phase::After);
            if let Some(value) = returned {
                return Ok(value);
            }
            frame.pc = next;
        }
        // IR1/2 return their final integer operand without another fuel charge.
        Ok(frame.pop_int())
    }
}

/// Execute a named function with bounded fuel and optional snapshot prefix.
/// Admission errors are Err; runtime traps are distinct successful reports.
pub fn execute(
    module: &Module,
    function: &str,
    args: &[i64],
    fuel: u64,
    trace_limit: usize,
) -> Result<RunReport, String> {
    if fuel > MAX_FUEL {
        return Err("Genesis VM fuel limit exceeds 1000000".into());
    }
    if trace_limit > MAX_TRACE {
        return Err("Genesis VM trace limit exceeds 4096".into());
    }
    module.validate()?;
    let idx = module
        .functions
        .iter()
        .position(|f| f.name == function)
        .ok_or("Genesis VM unknown function")?;
    if args.len() != module.functions[idx].params.len() {
        return Err("Genesis VM argument arity mismatch".into());
    }
    let mut run = Run {
        module,
        fuel,
        fuel_used: 0,
        max_trace: trace_limit,
        trace: Vec::new(),
        cells: 0,
        truncated: false,
    };
    let outcome = match run.call(idx, args, 1) {
        Ok(value) => Outcome::Value(value),
        Err(trap) => Outcome::Trap(trap),
    };
    Ok(RunReport {
        outcome,
        fuel_used: run.fuel_used,
        trace: run.trace,
        trace_truncated: run.truncated,
    })
}
