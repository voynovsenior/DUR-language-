//! Explicit immutable fixed-size scalar array locals, erased into checked
//! scalar slots. Constant literal in-range indexes only; no array ABI or heap.
use super::ast::{Binary, Expr, Program, Stmt, Type};
use std::collections::{BTreeMap, BTreeSet};
type R<T> = Result<T, String>;
type Slots = BTreeMap<String, Vec<String>>;
const MAX_ITEMS: usize = 64;
const MAX_CHECKED_ITEMS: usize = 8;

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
// Lower bounded terminal elimination of array_get's Option result. Index
// executes once. Equality with a valid scalar slot selects Some; all other
// signed indexes select None. No new bounds trap is fabricated.
fn is_checked_access(stmt: &Stmt) -> bool {
    matches!(
        stmt,
        Stmt::Match {
            value: Expr::ArrayGet(..),
            ..
        }
    )
}
fn substitute_payload(expr: &mut Expr, binding: &str, slot: &str) {
    match expr {
        Expr::Name(name, _) if name == binding => *name = slot.to_owned(),
        Expr::Unary(_, value) => substitute_payload(value, binding, slot),
        Expr::Binary(_, a, b) | Expr::Index(a, b) => {
            substitute_payload(a, binding, slot);
            substitute_payload(b, binding, slot);
        }
        Expr::Call(_, args, _) => {
            for a in args {
                substitute_payload(a, binding, slot);
            }
        }
        _ => {}
    }
}
fn checked_access(
    stmt: &Stmt,
    slots: &Slots,
    reserved: &mut BTreeSet<String>,
    body: &mut Vec<Stmt>,
) -> R<Stmt> {
    let Stmt::Match {
        value: Expr::ArrayGet(array, index),
        arms,
    } = stmt
    else {
        return Err("Genesis checked array access requires terminal array_get match".into());
    };
    let Expr::Name(root, range) = array.as_ref() else {
        return Err(
            "Genesis checked array access requires named initialized immutable array root".into(),
        );
    };
    let fields = slots
        .get(root)
        .ok_or("Genesis checked array access unknown root")?;
    if !(1..=MAX_CHECKED_ITEMS).contains(&fields.len()) {
        return Err("Genesis checked array access supports 1..8 slots".into());
    }
    if arms.len() != 2 {
        return Err("Genesis checked array access requires explicit Some and None arms".into());
    }
    let mut some = None;
    let mut none = None;
    for arm in arms {
        let [Stmt::Return(value, ret_range)] = arm.body.as_slice() else {
            return Err("Genesis checked array access arms require one scalar return".into());
        };
        match (
            arm.enum_name.as_str(),
            arm.variant.as_str(),
            arm.bindings.as_slice(),
        ) {
            ("Option", "Some", [binding]) if some.is_none() => {
                some = Some((binding, value, *ret_range))
            }
            ("Option", "None", []) if none.is_none() => none = Some((value, *ret_range)),
            _ => {
                return Err(
                    "Genesis checked array access requires unique explicit Some and None patterns"
                        .into(),
                )
            }
        }
    }
    let (binding, some_expr, some_range) =
        some.ok_or("Genesis checked array access missing Some arm")?;
    let (none_expr, none_range) = none.ok_or("Genesis checked array access missing None arm")?;
    let name = "genesis_array_get_index".to_owned();
    if !reserved.insert(name.clone()) {
        return Err("Genesis checked array index temporary collision".into());
    }
    let mut index = index.as_ref().clone();
    expression(&mut index, slots)?;
    body.push(Stmt::Let {
        mutable: false,
        ty: Type::Int,
        name: name.clone(),
        value: index,
        initializer_range: *range,
        binding_range: *range,
    });
    let mut fallback = none_expr.clone();
    expression(&mut fallback, slots)?;
    let mut tail = Stmt::Return(fallback, none_range);
    for (i, slot) in fields.iter().enumerate().rev() {
        let mut selected = some_expr.clone();
        if binding != "_" {
            substitute_payload(&mut selected, binding, slot);
        }
        expression(&mut selected, slots)?;
        tail = Stmt::If {
            cond: Expr::Binary(
                Binary::Eq,
                Box::new(Expr::Name(name.clone(), *range)),
                Box::new(Expr::Int(i as i64)),
            ),
            cond_range: *range,
            yes: vec![Stmt::Return(selected, some_range)],
            no: vec![tail],
        };
    }
    Ok(tail)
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
        if let Stmt::Match {
            value: Expr::ArrayGet(..),
            arms,
        } = last
        {
            reserved.extend(
                arms.iter()
                    .flat_map(|arm| arm.bindings.iter().filter(|n| n.as_str() != "_").cloned()),
            );
        }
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
        if is_checked_access(last) {
            let terminal = checked_access(last, &slots, &mut reserved, &mut body)?;
            body.push(terminal);
        } else {
            terminal(last, &slots)?;
            body.push(last.clone());
        }
        f.body = body;
    }
    Ok(())
}
