//! Bounded evaluation of typed local integer and bool constant initializers.
//! The existing expression tree size/depth cap also bounds this evaluator.
use super::ast::{Binary, Expr, NarrowInt, Type, Unary};

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(super) enum Value {
    Int(i64),
    Narrow(NarrowInt, i64),
    Bool(bool),
}

impl Value {
    pub(super) fn ty(self) -> Type {
        match self {
            Self::Int(_) => Type::Int,
            Self::Narrow(kind, _) => Type::Narrow(kind),
            Self::Bool(_) => Type::Bool,
        }
    }

    pub(super) fn expression(self) -> Expr {
        match self {
            Self::Int(value) => Expr::Int(value),
            Self::Narrow(kind, value) => Expr::Narrow(kind, value),
            Self::Bool(value) => Expr::Bool(value),
        }
    }

    fn int(self) -> Result<(i64, Option<NarrowInt>), String> {
        match self {
            Self::Int(value) => Ok((value, None)),
            Self::Narrow(kind, value) => Ok((value, Some(kind))),
            _ => Err("expected int operand".into()),
        }
    }

    fn boolean(self) -> Result<bool, String> {
        match self {
            Self::Bool(value) => Ok(value),
            _ => Err("expected bool operand".into()),
        }
    }
}

fn integer(op: Binary, a: i64, b: i64) -> Result<Value, String> {
    use Binary::*;
    let checked = match op {
        Add => a.checked_add(b).ok_or("addition overflow"),
        Sub => a.checked_sub(b).ok_or("subtraction overflow"),
        Mul => a.checked_mul(b).ok_or("multiplication overflow"),
        Div if b == 0 => Err("division by zero"),
        Div => a.checked_div(b).ok_or("division overflow"),
        Rem if b == 0 => Err("remainder by zero"),
        Rem => a.checked_rem(b).ok_or("remainder overflow"),
        BitAnd => Ok(a & b),
        BitXor => Ok(a ^ b),
        BitOr => Ok(a | b),
        Shl | Shr => {
            if !(0..64).contains(&b) {
                return Err("shift count out of range".into());
            }
            let count = b as u32;
            if op == Shr {
                Ok(a.wrapping_shr(count))
            } else {
                let candidate = a.wrapping_shl(count);
                (candidate.wrapping_shr(count) == a)
                    .then_some(candidate)
                    .ok_or("left shift overflow")
            }
        }
        Lt => return Ok(Value::Bool(a < b)),
        Le => return Ok(Value::Bool(a <= b)),
        Gt => return Ok(Value::Bool(a > b)),
        Ge => return Ok(Value::Bool(a >= b)),
        Eq | Ne | And | Or => return Err("internal constant operator kind".into()),
    };
    checked.map(Value::Int).map_err(str::to_owned)
}

fn narrow_bits(kind: NarrowInt) -> u32 {
    match kind {
        NarrowInt::I8 | NarrowInt::U8 => 8,
        NarrowInt::I16 | NarrowInt::U16 => 16,
        NarrowInt::I32 | NarrowInt::U32 => 32,
    }
}

fn checked_value(kind: Option<NarrowInt>, value: i64, context: &str) -> Result<Value, String> {
    match kind {
        None => Ok(Value::Int(value)),
        Some(kind) if kind.admits(value) => Ok(Value::Narrow(kind, value)),
        Some(_) => Err(context.into()),
    }
}

fn checked_binary(
    op: Binary, left: (i64, Option<NarrowInt>), right: (i64, Option<NarrowInt>), active: bool,
) -> Result<Value, String> {
    use Binary::*;
    let (a, kind) = left;
    let (b, other) = right;
    if kind != other {
        return Err("integer operands must have the same scalar type".into());
    }
    if !active {
        return if matches!(op, Lt | Le | Gt | Ge) {
            Ok(Value::Bool(false))
        } else {
            checked_value(kind, 0, "inactive constant operand")
        };
    }
    if let Some(kind) = kind {
        if matches!(op, Shl | Shr) && !(0..i64::from(narrow_bits(kind))).contains(&b) {
            return Err("shift count out of range".into());
        }
        if matches!(op, Div | Rem) && b == -1 && !kind.admits(-a) {
            return Err(if op == Div { "division overflow" } else { "remainder overflow" }.into());
        }
    }
    match integer(op, a, b)? {
        Value::Int(n) => checked_value(kind, n, match op {
            Add => "addition overflow", Sub => "subtraction overflow", Mul => "multiplication overflow",
            Shl => "left shift overflow", _ => "narrow integer overflow",
        }),
        comparison => Ok(comparison),
    }
}

pub(super) fn evaluate(
    expr: &Expr,
    resolve: &impl Fn(&str) -> Option<Value>,
    active: bool,
) -> Result<Value, String> {
    use Binary::*;
    Ok(match expr {
        Expr::Int(value) => Value::Int(*value),
        Expr::Narrow(kind, value) => Value::Narrow(*kind, *value),
        Expr::Bool(value) => Value::Bool(*value),
        Expr::Name(name, _) => resolve(name)
            .ok_or_else(|| format!("{name} is not a preceding visible local constant"))?,
        Expr::Unary(op, inner) => {
            let item = evaluate(inner, resolve, active)?;
            match op {
                Unary::Not => Value::Bool(!item.boolean()?),
                Unary::BitNot => {
                    let (value, kind) = item.int()?;
                    let bits = kind.filter(|kind| kind.unsigned()).map(narrow_bits);
                    let result = bits.map_or(!value, |bits| !value & ((1i64 << bits) - 1));
                    checked_value(kind, result, "bitwise constant overflow")?
                }
                Unary::Neg => {
                    let (value, kind) = item.int()?;
                    let value = if active {
                        value.checked_neg().ok_or("negation overflow")?
                    } else {
                        0
                    };
                    checked_value(kind, value, "negation overflow")?
                }
            }
        }
        Expr::Binary(op @ (And | Or), lhs, rhs) => {
            let left = evaluate(lhs, resolve, active)?.boolean()?;
            // Inactive operands still undergo constant-subset and type
            // checks but cannot trigger evaluated arithmetic failures.
            let run_right = active && if *op == And { left } else { !left };
            let right = evaluate(rhs, resolve, run_right)?.boolean()?;
            Value::Bool(if *op == And {
                left && right
            } else {
                left || right
            })
        }
        Expr::Binary(op @ (Eq | Ne), lhs, rhs) => {
            let left = evaluate(lhs, resolve, active)?;
            let right = evaluate(rhs, resolve, active)?;
            if left.ty() != right.ty() {
                return Err("equality operands must have the same scalar type".into());
            }
            Value::Bool(if *op == Eq {
                left == right
            } else {
                left != right
            })
        }
        Expr::Binary(op, lhs, rhs) => {
            let left = evaluate(lhs, resolve, active)?.int()?;
            let right = evaluate(rhs, resolve, active)?.int()?;
            checked_binary(*op, left, right, active)?
        }
        _ => {
            return Err(
                "unsupported constant expression (use supported integer/bool literals and operators)".into(),
            )
        }
    })
}
