//! Conservative, opt-in integer/Boolean effect profile for checked DUR Next.
//! Inspect every loaded function (including unused helpers and dead branches).
//! There is no separate runtime or inferred effect annotation here.
use super::{ast::*, builtins};
use std::collections::BTreeSet;

pub(super) fn check(program: &Program) -> Result<(), String> {
    if !program.enums.is_empty() {
        return Err("enum declarations are not allowed in the scalar profile".into());
    }
    if !program.traits.is_empty() || !program.static_methods.is_empty() || !program.impls.is_empty()
    {
        return Err("trait declarations and implementations are not allowed".into());
    }
    if !program.structs.is_empty() {
        return Err("struct declarations are not allowed".into());
    }

    // Only ordinary functions in the linked project are allowed as call
    // targets. Scan every body rather than following calls: this covers
    // indirect calls, mutual recursion and unreachable code in one pass.
    let allowed: BTreeSet<_> = program
        .functions
        .iter()
        .map(|function| function.name.as_str())
        .collect();
    let allowed = |name: &str| allowed.contains(name);
    let profile = Profile {
        allowed: &allowed,
        record: &|_| false,
        native: false,
    };
    for function in &program.functions {
        profile
            .function(function)
            .map_err(|error| format!("{}: {error}", function.name))?;
    }
    Ok(())
}

/// Reuse the body subset without requiring all other declarations or callees
/// to be deterministic. Ordinary native emission has only verified their ABI.
pub(super) fn admits_scalar_body(
    function: &Function,
    allowed: impl Fn(&str) -> bool,
    record: impl Fn(&str) -> bool,
) -> bool {
    Profile {
        allowed: &allowed,
        record: &record,
        native: true,
    }
    .function(function)
    .is_ok()
}

struct Profile<'a> {
    allowed: &'a dyn Fn(&str) -> bool,
    record: &'a dyn Fn(&str) -> bool,
    native: bool,
}

impl Profile<'_> {
    fn scalar(&self, value: &Type, context: &str) -> Result<(), String> {
        let admitted = match value {
            Type::Int | Type::Bool => true,
            Type::Float | Type::Float32 | Type::Char | Type::UInt | Type::Narrow(_) | Type::Wide(_) | Type::Uint256 | Type::CastError => self.native,
            Type::Void | Type::Never => self.native && context == "return type",
            Type::Named(name) => self.native && (self.record)(name),
            Type::Tuple(items) if self.native => super::scalar_ir::admits_flat_tuple(items),
            Type::Array(item, len) if self.native => {
                (1..=64).contains(len)
                    && matches!(**item, Type::Int | Type::UInt | Type::Narrow(_) | Type::Wide(_) | Type::Uint256 | Type::Bool | Type::Float | Type::Float32 | Type::Char)
            }
            kind if self.native => super::scalar_ir::admits_scalar_sum(kind),
            _ => false,
        };
        if admitted {
            Ok(())
        } else {
            Err(format!("{context} must use int or bool, found {value:?}"))
        }
    }

    fn function(&self, function: &Function) -> Result<(), String> {
        if !function.type_params.is_empty() || !function.type_bounds.is_empty() {
            return Err("generic functions are not allowed".into());
        }
        self.scalar(&function.ret, "return type")?;
        for (kind, _) in &function.params {
            self.scalar(kind, "parameter type")?;
        }
        self.body(&function.body)
    }

    fn body(&self, statements: &[Stmt]) -> Result<(), String> {
        for statement in statements {
            match statement {
                Stmt::Let { ty, value, .. } => {
                    self.scalar(ty, "binding type")?;
                    self.expression(value)?;
                }
                Stmt::Assign { value, .. } | Stmt::Return(value, _) => self.expression(value)?,
                Stmt::AssignField { value, .. } if self.native => self.expression(value)?,
                Stmt::AssignIndex { index, value, .. } if self.native => {
                    self.expression(index)?;
                    self.expression(value)?;
                }
                Stmt::If { cond, yes, no, .. } => {
                    self.expression(cond)?;
                    self.body(yes)?;
                    self.body(no)?;
                }
                Stmt::Match { value, arms }
                    if self.native
                        && arms
                            .iter()
                            .all(|arm| arm.wildcard()
                                || matches!(arm.enum_name.as_str(), "Option" | "Result"))
                        && arms.iter().any(|arm| !arm.wildcard()) =>
                {
                    self.expression(value)?;
                    for arm in arms {
                        self.body(&arm.body)?;
                    }
                }
                Stmt::While { cond, body, .. } => {
                    self.expression(cond)?;
                    self.body(body)?;
                }
                Stmt::Block(body) | Stmt::Loop(body) => self.body(body)?,
                Stmt::CallStatement(call) if self.native => self.expression(call)?,
                Stmt::Break | Stmt::Continue => {}
                _ => {
                    return Err("unsupported statement; only scalar control flow is allowed".into());
                }
            }
        }
        Ok(())
    }

    fn expression(&self, expression: &Expr) -> Result<(), String> {
        match expression {
            Expr::Int(_) | Expr::Bool(_) | Expr::Name(..) => Ok(()),
            Expr::Float(_) | Expr::Float32(_) | Expr::Char(_) | Expr::UInt(_) | Expr::Narrow(..) | Expr::Wide(..) | Expr::Uint256(..) | Expr::Unit | Expr::CastError if self.native => Ok(()),
            Expr::Cast(target, value) if self.native => {
                self.scalar(target, "cast target")?;
                self.expression(value)
            }
            Expr::CodePoint(value) | Expr::ArrayLen(value) if self.native => self.expression(value),
            Expr::Tuple(items) if self.native => {
                for item in items {
                    self.expression(item)?;
                }
                Ok(())
            }
            Expr::TupleIndex(value, _) if self.native => self.expression(value),
            Expr::Array(items) if self.native => {
                for item in items {
                    self.expression(item)?;
                }
                Ok(())
            }
            Expr::Try(value) if self.native => self.expression(value),
            Expr::StdVariant(kind, _, args) if self.native => {
                self.scalar(kind, "constructor type")?;
                for arg in args {
                    self.expression(arg)?;
                }
                Ok(())
            }
            Expr::Record(name, fields) if self.native && (self.record)(name) => {
                for (_, value) in fields {
                    self.expression(value)?;
                }
                Ok(())
            }
            Expr::Field(value, _, _) if self.native => self.expression(value),
            Expr::Index(array, index) | Expr::ArrayGet(array, index) if self.native => {
                self.expression(array)?;
                self.expression(index)
            }
            Expr::Float(_) => Err("Float literals are not allowed".into()),
            Expr::Unary(Unary::Neg | Unary::Not | Unary::BitNot, operand) => {
                self.expression(operand)
            }
            Expr::Binary(
                Binary::Add
                | Binary::Sub
                | Binary::Mul
                | Binary::Div
                | Binary::Rem
                | Binary::Shl
                | Binary::Shr
                | Binary::BitAnd
                | Binary::BitXor
                | Binary::BitOr
                | Binary::Eq
                | Binary::Ne
                | Binary::Lt
                | Binary::Le
                | Binary::Gt
                | Binary::Ge
                | Binary::And
                | Binary::Or,
                left,
                right,
            ) => {
                self.expression(left)?;
                self.expression(right)
            }
            Expr::Call(name, args, _) => {
                if builtins::Wrapping::for_name(name).is_some_and(|op| self.native || !op.unsigned) {
                    for arg in args {
                        self.expression(arg)?;
                    }
                    return Ok(());
                }
                if builtins::resolve(name).is_some() {
                    return Err(format!("host/runtime call '{name}' is not allowed"));
                }
                if !(self.allowed)(name) {
                    return Err(format!("call '{name}' is not a project function"));
                }
                for arg in args {
                    self.expression(arg)?;
                }
                Ok(())
            }
            _ => Err("unsupported expression; only int and bool values are allowed".into()),
        }
    }
}
