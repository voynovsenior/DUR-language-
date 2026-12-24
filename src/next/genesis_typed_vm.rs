//! Bounded deterministic execution of the opt-in typed Genesis scalar profile.
//! Int and Bool stay distinct at calls, locals, comparisons, branches, returns
//! and trace snapshots. This is not the legacy interchange VM or consensus DVM.
use super::genesis_typed::{Function, Module, Op, ScalarType};

const MAX_FUEL: u64 = 1_000_000;
const MAX_TRACE: usize = 4096;
const MAX_TRACE_CELLS: usize = 65_536;
const MAX_CALL_DEPTH: usize = 32;

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Value {
    Int(i64),
    Bool(bool),
}

impl Value {
    pub fn scalar_type(self) -> ScalarType {
        match self {
            Self::Int(_) => ScalarType::Int,
            Self::Bool(_) => ScalarType::Bool,
        }
    }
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
    Value(Value),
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
    pub locals: Vec<Value>,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct RunReport {
    pub outcome: Outcome,
    pub fuel_used: u64,
    pub trace: Vec<TraceEvent>,
    pub trace_truncated: bool,
}

/// Opt-in logical scalar-slot bounded execution report. Trace copies, host
/// allocator capacity, metadata, native stack bytes, and Rust temporaries are
/// outside this logical count. A refusal is an admission/invariant error.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct SlotRunReport {
    pub report: RunReport,
    pub static_bound: usize,
    pub peak_slots: usize,
}

// The module validator is the admission boundary. Defensive runtime checks
// still turn any invariant violation into Err rather than panicking or
// synthesizing a semantic trap.
enum ExecutionError {
    Trap(Trap),
    Invariant(&'static str),
}

type Exec<T> = Result<T, ExecutionError>;

fn invariant(message: &'static str) -> ExecutionError {
    ExecutionError::Invariant(message)
}

struct Run<'a> {
    module: &'a Module,
    fuel: u64,
    fuel_used: u64,
    max_trace: usize,
    trace: Vec<TraceEvent>,
    cells: usize,
    truncated: bool,
    slot_limit: Option<usize>,
    peak_slots: usize,
}

struct Frame<'a> {
    function: &'a Function,
    args: &'a [Value],
    pc: usize,
    depth: usize,
    stack: Vec<Value>,
    locals: Vec<Value>,
}

impl Frame<'_> {
    fn pop(&mut self) -> Exec<Value> {
        self.stack.pop().ok_or_else(|| invariant("stack underflow"))
    }

    fn pop_int(&mut self) -> Exec<i64> {
        match self.pop()? {
            Value::Int(value) => Ok(value),
            Value::Bool(_) => Err(invariant("expected Int operand")),
        }
    }

    fn pop_bool(&mut self) -> Exec<bool> {
        match self.pop()? {
            Value::Bool(value) => Ok(value),
            Value::Int(_) => Err(invariant("expected Bool operand")),
        }
    }

    fn integer_pair(&mut self) -> Exec<(i64, i64)> {
        let right = self.pop_int()?;
        let left = self.pop_int()?;
        Ok((left, right))
    }

    fn trap(&self, kind: TrapKind) -> ExecutionError {
        ExecutionError::Trap(Trap {
            kind,
            function: self.function.name.clone(),
            pc: self.pc,
            span: self.function.span,
        })
    }

    fn integer_binary(&mut self, op: Op) -> Exec<Value> {
        let (left, right) = self.integer_pair()?;
        let value = match op {
            Op::Add => left
                .checked_add(right)
                .ok_or_else(|| self.trap(TrapKind::Overflow))?,
            Op::Sub => left
                .checked_sub(right)
                .ok_or_else(|| self.trap(TrapKind::Overflow))?,
            Op::Mul => left
                .checked_mul(right)
                .ok_or_else(|| self.trap(TrapKind::Overflow))?,
            Op::Div | Op::Rem => {
                if right == 0 {
                    return Err(self.trap(TrapKind::DivisionByZero));
                }
                (if op == Op::Div {
                    left.checked_div(right)
                } else {
                    left.checked_rem(right)
                })
                .ok_or_else(|| self.trap(TrapKind::Overflow))?
            }
            Op::BitAnd => left & right,
            Op::BitOr => left | right,
            Op::BitXor => left ^ right,
            Op::Shl | Op::Shr => {
                if !(0..=63).contains(&right) {
                    return Err(self.trap(TrapKind::InvalidShift));
                }
                let count = right as u32;
                if op == Op::Shl {
                    // Mathematical signed product in i128 is representable
                    // for any i64 operand and admitted count. Check conversion
                    // rather than allowing discarded high bits.
                    i64::try_from(i128::from(left) * (1i128 << count))
                        .map_err(|_| self.trap(TrapKind::Overflow))?
                } else {
                    // Rust signed right shift extends the sign.
                    left >> count
                }
            }
            _ => return Err(invariant("unsupported integer binary operation")),
        };
        Ok(Value::Int(value))
    }
}

fn args_match(function: &Function, args: &[Value]) -> bool {
    function.params.len() == args.len()
        && function
            .params
            .iter()
            .zip(args)
            .all(|((_, ty), value)| *ty == value.scalar_type())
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

    fn measure(&mut self, frame: &Frame<'_>, ancestors: usize) -> Exec<usize> {
        let live = ancestors
            .checked_add(frame.args.len())
            .and_then(|n| n.checked_add(frame.locals.len()))
            .and_then(|n| n.checked_add(frame.stack.len()))
            .ok_or_else(|| invariant("logical scalar slot count overflow"))?;
        if let Some(cap) = self.slot_limit {
            if live > cap {
                return Err(invariant("logical scalar slot budget exceeded"));
            }
            self.peak_slots = self.peak_slots.max(live);
        }
        Ok(live)
    }

    fn call(&mut self, idx: usize, args: &[Value], depth: usize, ancestors: usize) -> Exec<Value> {
        if depth > MAX_CALL_DEPTH {
            return Err(invariant("call-depth bound exceeded"));
        }
        let function = self
            .module
            .functions
            .get(idx)
            .ok_or_else(|| invariant("invalid call target"))?;
        if !args_match(function, args) {
            return Err(invariant("invalid typed call arguments"));
        }
        let mut frame = Frame {
            function,
            args,
            pc: 0,
            depth,
            stack: Vec::new(),
            locals: Vec::new(),
        };
        while let Some(&op) = frame.function.ops.get(frame.pc) {
            if self.slot_limit.is_some() {
                self.measure(&frame, ancestors)?;
            }
            // Trace the next instruction even when the remaining budget is
            // zero. It has no matching After event if it cannot complete.
            self.record(&frame, op, Phase::Before);
            if self.fuel_used >= self.fuel {
                return Err(frame.trap(TrapKind::FuelExhausted));
            }
            self.fuel_used += 1;
            let mut next = frame.pc + 1;
            let mut returned = None;
            match op {
                Op::Arg(index) => {
                    let value = *frame
                        .args
                        .get(index)
                        .ok_or_else(|| invariant("invalid argument index"))?;
                    frame.stack.push(value);
                }
                Op::Const(value) => frame.stack.push(Value::Int(value)),
                Op::Bool(value) => frame.stack.push(Value::Bool(value)),
                Op::Add
                | Op::Sub
                | Op::Mul
                | Op::Div
                | Op::Rem
                | Op::BitAnd
                | Op::BitOr
                | Op::BitXor
                | Op::Shl
                | Op::Shr => {
                    let value = frame.integer_binary(op)?;
                    frame.stack.push(value);
                }
                Op::BitNot => {
                    let value = !frame.pop_int()?;
                    frame.stack.push(Value::Int(value));
                }
                Op::Neg => {
                    let value = frame
                        .pop_int()?
                        .checked_neg()
                        .ok_or_else(|| frame.trap(TrapKind::Overflow))?;
                    frame.stack.push(Value::Int(value));
                }
                Op::Not => {
                    let value = !frame.pop_bool()?;
                    frame.stack.push(Value::Bool(value));
                }
                Op::Bind(index) => {
                    if index != frame.locals.len() {
                        return Err(invariant("nonsequential immutable local"));
                    }
                    let value = frame.pop()?;
                    frame.locals.push(value);
                }
                Op::Local(index) => {
                    let value = *frame
                        .locals
                        .get(index)
                        .ok_or_else(|| invariant("invalid local index"))?;
                    frame.stack.push(value);
                }
                Op::Call(callee) => {
                    let count = self
                        .module
                        .functions
                        .get(callee)
                        .ok_or_else(|| invariant("invalid call target"))?
                        .params
                        .len();
                    let mut call_args = Vec::with_capacity(count);
                    for _ in 0..count {
                        call_args.push(frame.pop()?);
                    }
                    call_args.reverse();
                    let parent_live = if self.slot_limit.is_some() {
                        self.measure(&frame, ancestors)?
                    } else {
                        0
                    };
                    let value = self.call(callee, &call_args, depth + 1, parent_live)?;
                    frame.stack.push(value);
                }
                Op::Eq | Op::Ne => {
                    let right = frame.pop()?;
                    let left = frame.pop()?;
                    if left.scalar_type() != right.scalar_type() {
                        return Err(invariant("mixed comparison operand types"));
                    }
                    let equal = left == right;
                    frame
                        .stack
                        .push(Value::Bool(if op == Op::Eq { equal } else { !equal }));
                }
                Op::Lt | Op::Le | Op::Gt | Op::Ge => {
                    let (left, right) = frame.integer_pair()?;
                    let value = match op {
                        Op::Lt => left < right,
                        Op::Le => left <= right,
                        Op::Gt => left > right,
                        Op::Ge => left >= right,
                        _ => return Err(invariant("invalid ordered comparison")),
                    };
                    frame.stack.push(Value::Bool(value));
                }
                Op::BranchFalse(target) => {
                    let condition = frame.pop_bool()?;
                    if target <= frame.pc || target >= frame.function.ops.len() {
                        return Err(invariant("invalid forward branch target"));
                    }
                    if !frame.stack.is_empty() {
                        return Err(invariant("unexpected branch stack value"));
                    }
                    if !condition {
                        next = target;
                    }
                }
                Op::Ret => {
                    let value = frame.pop()?;
                    if value.scalar_type() != frame.function.ret || !frame.stack.is_empty() {
                        return Err(invariant("invalid typed return value"));
                    }
                    returned = Some(value);
                }
            }
            if self.slot_limit.is_some() {
                self.measure(&frame, ancestors)?;
            }
            self.record(&frame, op, Phase::After);
            if let Some(value) = returned {
                return Ok(value);
            }
            frame.pc = next;
        }
        // Unlike older IR1/2, every typed exit has a charged explicit return.
        Err(invariant("typed function fell through without Ret"))
    }
}

/// Execute a named function using a validated typed module, an exact typed
/// argument tuple, and one shared bounded fuel budget. Arithmetic traps and
/// fuel exhaustion are successful execution reports; admission errors are Err.
pub fn execute(
    module: &Module,
    function: &str,
    args: &[Value],
    fuel: u64,
    trace_limit: usize,
) -> Result<RunReport, String> {
    execute_impl(module, function, args, fuel, trace_limit, None).map(|(report, _)| report)
}

/// The conservative static slot budget gates execution before instructions run;
/// the VM additionally measures the live logical values across recursive frames.
/// Trace snapshots are excluded from the logical budget; disable them in this mode.
pub fn execute_with_slot_budget(
    module: &Module,
    function: &str,
    args: &[Value],
    fuel: u64,
    budget: usize,
) -> Result<SlotRunReport, String> {
    let plan = super::genesis_typed_aux::plan(module, function)?;
    plan.require_slot_budget(budget)?;
    let (report, peak_slots) = execute_impl(module, function, args, fuel, 0, Some(budget))?;
    Ok(SlotRunReport {
        report,
        static_bound: plan.max_live_scalar_slots,
        peak_slots,
    })
}
fn execute_impl(
    module: &Module,
    function: &str,
    args: &[Value],
    fuel: u64,
    trace_limit: usize,
    slot_limit: Option<usize>,
) -> Result<(RunReport, usize), String> {
    if fuel > MAX_FUEL {
        return Err("Genesis typed VM fuel limit exceeds 1000000".into());
    }
    if trace_limit > MAX_TRACE {
        return Err("Genesis typed VM trace limit exceeds 4096".into());
    }
    module.validate()?;
    let index = module
        .functions
        .iter()
        .position(|f| f.name == function)
        .ok_or("Genesis typed VM unknown function")?;
    let target = &module.functions[index];
    if args.len() != target.params.len() {
        return Err("Genesis typed VM argument arity mismatch".into());
    }
    if !args_match(target, args) {
        return Err("Genesis typed VM argument type mismatch".into());
    }
    let mut run = Run {
        module,
        fuel,
        fuel_used: 0,
        max_trace: trace_limit,
        trace: Vec::new(),
        cells: 0,
        truncated: false,
        slot_limit,
        peak_slots: 0,
    };
    let outcome = match run.call(index, args, 1, 0) {
        Ok(value) => Outcome::Value(value),
        Err(ExecutionError::Trap(trap)) => Outcome::Trap(trap),
        Err(ExecutionError::Invariant(message)) => {
            return Err(format!("Genesis typed VM invariant violation: {message}"));
        }
    };
    Ok((
        RunReport {
            outcome,
            fuel_used: run.fuel_used,
            trace: run.trace,
            trace_truncated: run.truncated,
        },
        run.peak_slots,
    ))
}

#[cfg(test)]
mod slot_budget_tests {
    use super::*;
    #[test]
    fn runtime_counter_refuses_without_static_admission() {
        let m = super::super::genesis_typed::lower("int leaf(int a,int b){int c=a+b;return c*2;} int f(int a){int saved=a+1;return saved+leaf(saved,2);} int main(){return f(12);}").unwrap();
        // Bypass only the admission pass inside this unit test, proving the
        // actual VM runtime guard also rejects a too-small logical budget.
        let err = execute_impl(&m, "main", &[], 100, 0, Some(7)).unwrap_err();
        assert!(err.contains("logical scalar slot budget exceeded"));
        let (_, peak) = execute_impl(&m, "main", &[], 100, 0, Some(8)).unwrap();
        assert_eq!(peak, 8);
    }
}
