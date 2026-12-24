//! Bounded scalar flattening of explicitly declared immutable root tuples.
//! No tuple values cross a call boundary or survive in IR8. The original
//! frontend checks all source before rewriting, and the transformed program
//! must pass the unchanged deterministic profile and IR8 validation.
use super::ast::{Expr, Program, Stmt, TextRange, Type};
use std::collections::{BTreeMap, BTreeSet};

type R<T> = Result<T, String>;
type Fields = BTreeMap<Vec<usize>, String>;
type Slots = BTreeMap<String, Fields>;
const MAX_TUPLE_ITEMS: usize = 8;
const MAX_TUPLE_DEPTH: usize = 3;
const MAX_TUPLE_LEAVES: usize = 32;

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
        Expr::TupleIndex(..) => {
            let mut path = Vec::new();
            let mut cursor: &Expr = expr;
            while let Expr::TupleIndex(value, idx) = cursor {
                if path.len() == MAX_TUPLE_DEPTH {
                    return Err("IR8 tuple projection depth limit".into());
                }
                path.push(*idx);
                cursor = value.as_ref();
            }
            let Expr::Name(root, range) = cursor else {
                return Err("IR8 tuple projection requires a named initialized root tuple".into());
            };
            path.reverse();
            let name = slots
                .get(root)
                .and_then(|fields| fields.get(&path))
                .ok_or("IR8 tuple projection requires a valid initialized scalar leaf")?;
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

struct Binding<'a> {
    root_index: usize,
    slots: &'a Slots,
    reserved: &'a mut BTreeSet<String>,
    body: &'a mut Vec<Stmt>,
    fields: Fields,
    initializer_range: TextRange,
    binding_range: TextRange,
}

impl Binding<'_> {
    // Depth-first leaves in literal order. The new tuple becomes visible
    // only after the complete walk, preserving all initializer evaluation.
    fn walk(&mut self, ty: &Type, value: &mut Expr, path: &mut Vec<usize>) -> R<()> {
        if let Type::Tuple(types) = ty {
            let Expr::Tuple(values) = value else {
                return Err("IR8 tuple binding requires an explicit nested tuple literal".into());
            };
            if path.len() >= MAX_TUPLE_DEPTH
                || !(1..=MAX_TUPLE_ITEMS).contains(&types.len())
                || types.len() != values.len()
            {
                return Err("IR8 tuple shape exceeds depth or item bounds".into());
            }
            for (i, (kind, item)) in types.iter().zip(values.iter_mut()).enumerate() {
                path.push(i);
                self.walk(kind, item, path)?;
                path.pop();
            }
            return Ok(());
        }
        if !scalar(ty) || path.is_empty() || self.fields.len() >= MAX_TUPLE_LEAVES {
            return Err("IR8 tuple requires int/bool leaves within scalar leaf bound".into());
        }
        expression(value, self.slots)?;
        let mut generated = format!("genesis_tuple_{}", self.root_index);
        for i in path.iter() {
            generated.push_str(&format!("_{i}"));
        }
        if !self.reserved.insert(generated.clone())
            || super::check::name_ok(&generated, false).is_err()
            || super::builtins::resolve(&generated).is_some()
        {
            return Err("IR8 tuple generated local name collision".into());
        }
        self.fields.insert(path.clone(), generated.clone());
        self.body.push(Stmt::Let {
            mutable: false,
            ty: ty.clone(),
            name: generated,
            value: value.clone(),
            initializer_range: self.initializer_range,
            binding_range: self.binding_range,
        });
        Ok(())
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
            if matches!(ty, Type::Tuple(_)) {
                if !tuple_indices.contains(&index) {
                    return Err("IR8 tuple must be explicitly declared".into());
                }
                if slots.contains_key(name) {
                    return Err("IR8 tuple root binding cannot be repeated".into());
                }
                let mut binding = Binding {
                    root_index: index,
                    slots: &slots,
                    reserved: &mut reserved,
                    body: &mut body,
                    fields: Fields::new(),
                    initializer_range: *initializer_range,
                    binding_range: *binding_range,
                };
                binding.walk(ty, value, &mut Vec::new())?;
                slots.insert(name.clone(), binding.fields);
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
