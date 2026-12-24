//! Explicit immutable fixed-size scalar array locals, erased into checked
//! scalar slots. Constant literal in-range indexes only; no array ABI or heap.
use super::ast::{Expr, Program, Stmt, Type};
use std::collections::{BTreeMap, BTreeSet};
type R<T> = Result<T, String>;
type Slots = BTreeMap<String, Vec<String>>;
const MAX_ITEMS: usize = 64;

pub(super) fn has_explicit_root(program: &Program) -> bool {
    program.functions.iter().any(|f| {
        f.body.iter().any(|s| {
            matches!(
                s,
                Stmt::Let {
                    ty: Type::Array(..),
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
                return Err("IR8 array must be read by a direct literal scalar index".into());
            }
            Ok(())
        }
        Expr::Unary(_, value) => expression(value, slots),
        Expr::Binary(_, a, b) => {
            expression(a, slots)?;
            expression(b, slots)
        }
        Expr::Call(_, args, _) => {
            for arg in args {
                expression(arg, slots)?;
            }
            Ok(())
        }
        Expr::Index(base, index) => {
            let Expr::Name(root, range) = base.as_ref() else {
                return Err("IR8 array index requires a named initialized root array".into());
            };
            let Expr::Int(n) = index.as_ref() else {
                return Err("IR8 array index must be a nonnegative literal int".into());
            };
            let n = usize::try_from(*n).map_err(|_| "IR8 array index must be nonnegative")?;
            let slot = slots
                .get(root)
                .and_then(|items| items.get(n))
                .ok_or("IR8 array index outside initialized scalar slots")?;
            *expr = Expr::Name(slot.clone(), *range);
            Ok(())
        }
        _ => Err(
            "IR8 array flattening permits only scalar expressions and named literal indexing"
                .into(),
        ),
    }
}
fn terminal(stmt: &mut Stmt, slots: &Slots) -> R<()> {
    match stmt {
        Stmt::Return(v, _) => expression(v, slots),
        Stmt::If { cond, yes, no, .. } => {
            let ([a], [b]) = (yes.as_mut_slice(), no.as_mut_slice()) else {
                return Err("IR8 array flattening requires terminal if/else".into());
            };
            expression(cond, slots)?;
            terminal(a, slots)?;
            terminal(b, slots)
        }
        _ => Err("IR8 array flattening requires terminal return or condition".into()),
    }
}
pub(super) fn flatten(program: &mut Program) -> R<()> {
    // Capture explicit declarations before original type inference, so an
    // inferred array cannot accidentally enter this narrow source profile.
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
                            ty: Type::Array(..),
                            ..
                        }
                    )
                    .then_some(i)
                })
                .collect()
        })
        .collect();
    super::check_program(program).map_err(|why| why.message)?;
    if program.functions.iter().any(|f| {
        !f.type_params.is_empty() || !scalar(&f.ret) || f.params.iter().any(|(t, _)| !scalar(t))
    }) {
        return Err(
            "IR8 array flattening requires ordinary scalar function signatures without generics"
                .into(),
        );
    }
    let function_names: BTreeSet<_> = program.functions.iter().map(|f| f.name.clone()).collect();
    for (f, indices) in program.functions.iter_mut().zip(explicit) {
        if indices.is_empty() {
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
            return Err("IR8 array function requires terminal".into());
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
                return Err("IR8 array flattening permits only immutable root bindings".into());
            };
            if let Type::Array(kind, count) = ty {
                let Expr::Array(entries) = value else {
                    return Err("IR8 array binding requires an explicit fixed array literal".into());
                };
                if !indices.contains(&index)
                    || !scalar(kind)
                    || !(1..=MAX_ITEMS).contains(count)
                    || *count != entries.len()
                    || slots.contains_key(name)
                {
                    return Err("IR8 array requires 1..64 exact int/bool literal elements and unique root binding".into());
                }
                let mut fields = Vec::with_capacity(*count);
                // Evaluate each written initializer once, including unused
                // elements. Array name enters scope only after the walk.
                for (field_index, item) in entries.iter_mut().enumerate() {
                    expression(item, &slots)?;
                    let generated = format!("genesis_array_{index}_{field_index}");
                    if !reserved.insert(generated.clone())
                        || super::check::name_ok(&generated, false).is_err()
                        || super::builtins::resolve(&generated).is_some()
                    {
                        return Err("IR8 array generated local name collision".into());
                    }
                    fields.push(generated.clone());
                    body.push(Stmt::Let {
                        mutable: false,
                        ty: kind.as_ref().clone(),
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
                        "IR8 array flattening requires scalar non-shadowing root bindings".into(),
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
