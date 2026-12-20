//! Bounded evaluation of typed local ordinary scalar constant initializers.
//! The existing expression tree size/depth cap also bounds this evaluator.
use super::ast::{Binary, Expr, NarrowInt, Type, Unary, WideInt};
use ethnum::U256;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(super) enum Value {
    Int(i64),
    UInt(u64),
    Int128(i128),
    Uint128(u128),
    Uint256(U256),
    Float64(u64),
    Float32(u32),
    Char(char),
    Narrow(NarrowInt, i64),
    Bool(bool),
}

impl Value {
    pub(super) fn ty(self) -> Type {
        match self {
            Self::Int(_) => Type::Int,
            Self::UInt(_) => Type::UInt,
            Self::Int128(_) => Type::Wide(WideInt::I128),
            Self::Uint128(_) => Type::Wide(WideInt::U128),
            Self::Uint256(_) => Type::Uint256,
            Self::Float64(_) => Type::Float,
            Self::Float32(_) => Type::Float32,
            Self::Char(_) => Type::Char,
            Self::Narrow(kind, _) => Type::Narrow(kind),
            Self::Bool(_) => Type::Bool,
        }
    }

    pub(super) fn expression(self) -> Expr {
        match self {
            Self::Int(value) => Expr::Int(value),
            Self::UInt(value) => Expr::UInt(value),
            Self::Int128(value) => Expr::Wide(WideInt::I128, u128::from_ne_bytes(value.to_ne_bytes())),
            Self::Uint128(value) => Expr::Wide(WideInt::U128, value),
            Self::Uint256(value) => {
                let (high, low) = value.into_words();
                Expr::Uint256(high, low)
            }
            Self::Narrow(kind, value) => Expr::Narrow(kind, value),
            Self::Float64(bits) => Expr::Float(f64::from_bits(bits)),
            Self::Float32(bits) => Expr::Float32(f32::from_bits(bits)),
            Self::Char(value) => Expr::Char(value),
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

macro_rules! float_operators {
    ($implementation:ident, $ty:ty, $value:ident) => {
        fn $implementation(op: Binary, a: $ty, b: $ty, active: bool) -> Result<Value, String> {
            use Binary::*;
            if !matches!(op, Add | Sub | Mul | Div | Rem | Lt | Le | Gt | Ge) {
                return Err("expected int operand".into());
            }
            if !active {
                return Ok(if matches!(op, Lt | Le | Gt | Ge) {
                    Value::Bool(false)
                } else {
                    Value::$value(0)
                });
            }
            let (value, overflow) = match op {
                Add => (a + b, "addition overflow"),
                Sub => (a - b, "subtraction overflow"),
                Mul => (a * b, "multiplication overflow"),
                Div if b == 0.0 => return Err("division by zero".into()),
                Rem if b == 0.0 => return Err("remainder by zero".into()),
                Div => (a / b, "division overflow"),
                Rem => (a % b, "remainder overflow"),
                Lt => return Ok(Value::Bool(a < b)),
                Le => return Ok(Value::Bool(a <= b)),
                Gt => return Ok(Value::Bool(a > b)),
                Ge => return Ok(Value::Bool(a >= b)),
                _ => unreachable!("checked float constant operator"),
            };
            value.is_finite().then_some(Value::$value(value.to_bits())).ok_or_else(|| overflow.into())
        }
    };
}

float_operators!(binary64, f64, Float64);
float_operators!(binary32, f32, Float32);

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

macro_rules! width_operators {
    ($implementation:ident, $ty:ty, $value:ident, $zero:expr) => {
        fn $implementation(op: Binary, a: $ty, b: $ty, active: bool) -> Result<Value, String> {
            use Binary::*;
            if !active {
                return Ok(if matches!(op, Lt | Le | Gt | Ge) {
                    Value::Bool(false)
                } else {
                    Value::$value($zero)
                });
            }
            let result = match op {
                Add => a.checked_add(b).ok_or("addition overflow"),
                Sub => a.checked_sub(b).ok_or("subtraction overflow"),
                Mul => a.checked_mul(b).ok_or("multiplication overflow"),
                Div if b == $zero => Err("division by zero"),
                Div => a.checked_div(b).ok_or("division overflow"),
                Rem if b == $zero => Err("remainder by zero"),
                Rem => a.checked_rem(b).ok_or("remainder overflow"),
                BitAnd => Ok(a & b),
                BitXor => Ok(a ^ b),
                BitOr => Ok(a | b),
                Shl | Shr => {
                    let count = u32::try_from(b).ok().filter(|&n| n < <$ty>::BITS)
                        .ok_or("shift count out of range")?;
                    if op == Shr {
                        Ok(a.wrapping_shr(count))
                    } else {
                        let shifted = a.wrapping_shl(count);
                        (shifted.wrapping_shr(count) == a).then_some(shifted)
                            .ok_or("left shift overflow")
                    }
                }
                Lt => return Ok(Value::Bool(a < b)),
                Le => return Ok(Value::Bool(a <= b)),
                Gt => return Ok(Value::Bool(a > b)),
                Ge => return Ok(Value::Bool(a >= b)),
                Eq | Ne | And | Or => return Err("internal constant operator kind".into()),
            };
            result.map(Value::$value).map_err(str::to_owned)
        }
    };
}

width_operators!(unsigned_word, u64, UInt, 0);
width_operators!(wide_signed, i128, Int128, 0);
width_operators!(wide_unsigned, u128, Uint128, 0);
width_operators!(word256, U256, Uint256, U256::ZERO);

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
        Expr::UInt(value) => Value::UInt(*value),
        Expr::Wide(WideInt::I128, value) => Value::Int128(i128::from_ne_bytes(value.to_ne_bytes())),
        Expr::Wide(WideInt::U128, value) => Value::Uint128(*value),
        Expr::Uint256(hi, lo) => Value::Uint256(U256::from_words(*hi, *lo)),

        Expr::Narrow(kind, value) => Value::Narrow(*kind, *value),
        Expr::Float(value) if value.is_finite() => Value::Float64(value.to_bits()),
        Expr::Float32(value) if value.is_finite() => Value::Float32(value.to_bits()),
        Expr::Char(value) => Value::Char(*value),
        Expr::Bool(value) => Value::Bool(*value),
        Expr::Name(name, _) => resolve(name)
            .ok_or_else(|| format!("{name} is not a preceding visible local constant"))?,
        Expr::Unary(op, inner) => {
            let item = evaluate(inner, resolve, active)?;
            match op {
                Unary::Not => Value::Bool(!item.boolean()?),
                Unary::BitNot if matches!(item, Value::UInt(_) | Value::Int128(_) | Value::Uint128(_) | Value::Uint256(_)) => {
                    match item {
                        Value::UInt(value) => Value::UInt(!value),
                        Value::Int128(value) => Value::Int128(!value),
                        Value::Uint128(value) => Value::Uint128(!value),
                        Value::Uint256(value) => Value::Uint256(!value),
                        _ => unreachable!("checked wide integer variant"),
                    }
                }
                Unary::BitNot => {
                    let (value, kind) = item.int()?;
                    let bits = kind.filter(|kind| kind.unsigned()).map(narrow_bits);
                    let result = bits.map_or(!value, |bits| !value & ((1i64 << bits) - 1));
                    checked_value(kind, result, "bitwise constant overflow")?
                }
                Unary::Neg if matches!(item, Value::Float64(_) | Value::Float32(_)) => {
                    match item {
                        Value::Float64(bits) => Value::Float64((-f64::from_bits(bits)).to_bits()),
                        Value::Float32(bits) => Value::Float32((-f32::from_bits(bits)).to_bits()),
                        _ => unreachable!("checked float constant variant"),
                    }
                }
                Unary::Neg if matches!(item, Value::UInt(_) | Value::Int128(_) | Value::Uint128(_) | Value::Uint256(_)) => {
                    match item {
                        Value::UInt(value) => Value::UInt(if active { value.checked_neg().ok_or("negation overflow")? } else { 0 }),
                        Value::Int128(value) => Value::Int128(if active { value.checked_neg().ok_or("negation overflow")? } else { 0 }),
                        Value::Uint128(value) => Value::Uint128(if active { value.checked_neg().ok_or("negation overflow")? } else { 0 }),
                        Value::Uint256(value) => Value::Uint256(if active { value.checked_neg().ok_or("negation overflow")? } else { U256::ZERO }),
                        _ => unreachable!("checked wide integer variant"),
                    }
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
            let equal = match (left, right) {
                (Value::Float64(a), Value::Float64(b)) => f64::from_bits(a) == f64::from_bits(b),
                (Value::Float32(a), Value::Float32(b)) => f32::from_bits(a) == f32::from_bits(b),
                (a, b) => a == b,
            };
            Value::Bool(if *op == Eq { equal } else { !equal })
        }
        Expr::Binary(op, lhs, rhs) => {
            let left = evaluate(lhs, resolve, active)?;
            let right = evaluate(rhs, resolve, active)?;
            match (left, right) {
                (Value::Float64(a), Value::Float64(b)) => {
                    return binary64(*op, f64::from_bits(a), f64::from_bits(b), active);
                }
                (Value::Float32(a), Value::Float32(b)) => {
                    return binary32(*op, f32::from_bits(a), f32::from_bits(b), active);
                }
                _ => {}
            }
            let left_type = left.ty();
            let right_type = right.ty();
            if !left_type.integer() || !right_type.integer() {
                return Err("expected int operand".into());
            }
            if left_type != right_type {
                return Err("integer operands must have the same scalar type".into());
            }
            match (left, right) {
                (Value::UInt(a), Value::UInt(b)) => unsigned_word(*op, a, b, active)?,
                (Value::Int128(a), Value::Int128(b)) => wide_signed(*op, a, b, active)?,
                (Value::Uint128(a), Value::Uint128(b)) => wide_unsigned(*op, a, b, active)?,
                (Value::Uint256(a), Value::Uint256(b)) => word256(*op, a, b, active)?,
                (a, b) => checked_binary(*op, a.int()?, b.int()?, active)?,
            }
        }
        _ => {
            return Err(
                "unsupported constant expression (use supported scalar literals and operators)".into(),
            )
        }
    })
}
