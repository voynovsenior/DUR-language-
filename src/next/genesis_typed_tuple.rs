//! Bounded scalar flattening of explicitly declared immutable root tuples.
//! No tuple values cross a call boundary or survive in IR8. The original
//! frontend checks all source before rewriting, and the transformed program
//! must pass the unchanged deterministic profile and IR8 validation.
use super::ast::{Expr, Program, Stmt, Type};
use std::collections::{BTreeMap, BTreeSet};

type R<T> = Result<T, String>;
type Slots = BTreeMap<String, Vec<String>>;
const MAX_TUPLE_ITEMS: usize = 8;

pub(super) fn has_explicit_root(program: &Program) -> bool {
    program.functions.iter().any(|f| {
        f.body.iter().any(|s| {
            matches!(
                s,
                Stmt::Let {
                    ty: Type::Tuple(_),
                    ..
                }
            )
        })
    })
}

fn scalar(ty: &Type) -> bool {
    matches!(ty, Type::Int | Type::Bool)
}

fn expression(expr: &mut Expr, slots: &Slots) -> R<()> {
    match expr {
        Expr::Int(_) | Expr::Bool(_) => Ok(()),
        Expr::Name(name, _) => {
            if slots.contains_key(name) {
                return Err("IR8 tuple must be read by direct scalar projection".into());
            }
            Ok(())
        }
        Expr::Unary(_, value) => expression(value, slots),
        Expr::Binary(_, left, right) => {
            expression(left, slots)?;
            expression(right, slots)
        }
        Expr::Call(_, args, _) => {
            for arg in args {
                expression(arg, slots)?;
            }
            Ok(())
        }
        Expr::TupleIndex(value, idx) => {
            let Expr::Name(root, range) = value.as_ref() else {
                return Err("IR8 tuple projection requires a named initialized root tuple".into());
            };
            let name = slots
                .get(root)
                .and_then(|fields| fields.get(*idx))
                .ok_or("IR8 tuple projection requires a valid initialized scalar slot")?;
            *expr = Expr::Name(name.clone(), *range);
            Ok(())
        }
        _ => {
            Err("IR8 tuple flattening only admits scalar expressions and named projections".into())
        }
    }
}

fn terminal(stmt: &mut Stmt, slots: &Slots) -> R<()> {
    match stmt {
        Stmt::Return(v, _) => expression(v, slots),
        Stmt::If { cond, yes, no, .. } => {
            let ([a], [b]) = (yes.as_mut_slice(), no.as_mut_slice()) else {
                return Err("IR8 tuple flattening requires terminal if/else".into());
            };
            expression(cond, slots)?;
            terminal(a, slots)?;
            terminal(b, slots)
        }
        _ => Err("IR8 tuple flattening requires terminal return or condition".into()),
    }
}

pub(super) fn flatten(program: &mut Program) -> R<()> {
    // Remember explicit declarations before check_program resolves auto types.
    let explicit: Vec<BTreeSet<usize>> = program
        .functions
        .iter()
        .map(|f| {
            f.body
                .iter()
                .enumerate()
                .filter_map(|(i, s)| {
                    matches!(
                        s,
                        Stmt::Let {
                            ty: Type::Tuple(_),
                            ..
                        }
                    )
                    .then_some(i)
                })
                .collect()
        })
        .collect();
    super::check_program(program).map_err(|why| why.message)?;
    if program.functions.iter().any(|f| !f.type_params.is_empty()) {
        return Err("IR8 tuple flattening does not combine with generic templates".into());
    }
    let function_names: BTreeSet<_> = program.functions.iter().map(|f| f.name.clone()).collect();
    for (f, tuple_indices) in program.functions.iter_mut().zip(explicit) {
        if tuple_indices.is_empty() {
            continue;
        }
        let mut reserved = function_names.clone();
        reserved.extend(f.params.iter().map(|(_, n)| n.clone()));
        reserved.extend(f.body.iter().filter_map(|s| match s {
            Stmt::Let { name, .. } => Some(name.clone()),
            _ => None,
        }));
        let mut slots = Slots::new();
        let mut body = Vec::new();
        let Some((last, prefix)) = f.body.split_last_mut() else {
            return Err("IR8 tuple function requires terminal".into());
        };
        for (index, stmt) in prefix.iter_mut().enumerate() {
            let Stmt::Let {
                mutable: false,
                ty,
                name,
                value,
                initializer_range,
                binding_range,
            } = stmt
            else {
                return Err("IR8 tuple flattening permits only immutable root bindings".into());
            };
            if let Type::Tuple(types) = ty {
                let Expr::Tuple(values) = value else {
                    return Err("IR8 tuple binding requires an explicit tuple literal".into());
                };
                if !tuple_indices.contains(&index)
                    || !(1..=MAX_TUPLE_ITEMS).contains(&types.len())
                    || types.len() != values.len()
                    || !types.iter().all(scalar)
                {
                    return Err(
                        "IR8 tuple must be explicitly declared with 1..8 int/bool fields".into(),
                    );
                }
                if slots.contains_key(name) {
                    return Err("IR8 tuple root binding cannot be repeated".into());
                }
                let mut fields = Vec::with_capacity(types.len());
                // Every source element is evaluated exactly once in written
                // order, even when no projection ever reads this field.
                // The tuple name is introduced only after all initializers.
                for (field, (kind, item)) in types.iter().zip(values.iter_mut()).enumerate() {
                    expression(item, &slots)?;
                    let generated = format!("genesis_tuple_{index}_{field}");
                    if !reserved.insert(generated.clone())
                        || super::check::name_ok(&generated, false).is_err()
                        || super::builtins::resolve(&generated).is_some()
                    {
                        return Err("IR8 tuple generated local name collision".into());
                    }
                    fields.push(generated.clone());
                    body.push(Stmt::Let {
                        mutable: false,
                        ty: kind.clone(),
                        name: generated,
                        value: item.clone(),
                        initializer_range: *initializer_range,
                        binding_range: *binding_range,
                    });
                }
                slots.insert(name.clone(), fields);
            } else {
                if !scalar(ty) || slots.contains_key(name) {
                    return Err(
                        "IR8 tuple flattening requires scalar non-shadowing root bindings".into(),
                    );
                }
                expression(value, &slots)?;
                body.push(stmt.clone());
            }
        }
        terminal(last, &slots)?;
        body.push(last.clone());
        f.body = body;
    }
    Ok(())
}
