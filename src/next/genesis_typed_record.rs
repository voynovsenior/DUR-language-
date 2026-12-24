//! Explicit flat immutable root record locals, erased into checked scalar
//! slots. This is not a record ABI, heap, aliasing or mutable memory profile.
use super::ast::{Expr, Program, Stmt, Type};
use std::collections::{BTreeMap, BTreeSet};
type R<T> = Result<T, String>;
type Fields = BTreeMap<String, String>;
type Slots = BTreeMap<String, Fields>;
type Layout = BTreeMap<String, Type>;
const MAX_FIELDS: usize = 8;
const MAX_RECORDS: usize = 32;

fn scalar(ty: &Type) -> bool {
    matches!(ty, Type::Int | Type::Bool)
}

fn expression(expr: &mut Expr, slots: &Slots) -> R<()> {
    match expr {
        Expr::Int(_) | Expr::Bool(_) => Ok(()),
        Expr::Name(name, _) => {
            if slots.contains_key(name) {
                return Err("IR8 record must be read by direct scalar field projection".into());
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
        Expr::Field(base, field, range) => {
            let Expr::Name(name, _) = base.as_ref() else {
                return Err("IR8 record field requires a named initialized root record".into());
            };
            let slot = slots
                .get(name)
                .and_then(|fields| fields.get(field))
                .ok_or("IR8 record field requires a valid initialized scalar slot")?;
            *expr = Expr::Name(slot.clone(), *range);
            Ok(())
        }
        _ => Err("IR8 record flattening permits only scalar expressions and named fields".into()),
    }
}
fn terminal(stmt: &mut Stmt, slots: &Slots) -> R<()> {
    match stmt {
        Stmt::Return(v, _) => expression(v, slots),
        Stmt::If { cond, yes, no, .. } => {
            let ([a], [b]) = (yes.as_mut_slice(), no.as_mut_slice()) else {
                return Err("IR8 record flattening requires terminal if/else".into());
            };
            expression(cond, slots)?;
            terminal(a, slots)?;
            terminal(b, slots)
        }
        _ => Err("IR8 record flattening requires terminal return or condition".into()),
    }
}

pub(super) fn flatten(program: &mut Program) -> R<()> {
    // Capture explicit named local declarations before inference resolves auto.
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
                            ty: Type::Named(_),
                            ..
                        }
                    )
                    .then_some(i)
                })
                .collect()
        })
        .collect();
    super::check_program(program).map_err(|why| why.message)?;
    if program.structs.len() > MAX_RECORDS
        || !program.record_templates.is_empty()
        || !program.enum_templates.is_empty()
        || !program.enums.is_empty()
        || !program.traits.is_empty()
        || !program.trait_parents.is_empty()
        || !program.static_methods.is_empty()
        || !program.associated_types.is_empty()
        || !program.impls.is_empty()
        || program.functions.iter().any(|f| {
            !f.type_params.is_empty() || !scalar(&f.ret) || f.params.iter().any(|(t, _)| !scalar(t))
        })
    {
        return Err("IR8 record flattening requires ordinary scalar function signatures and concrete flat records only".into());
    }
    let mut layouts = BTreeMap::<String, Layout>::new();
    for record in &program.structs {
        if !record.type_params.is_empty()
            || record.has_concrete_projections
            || !(1..=MAX_FIELDS).contains(&record.fields.len())
        {
            return Err("IR8 record requires 1..8 concrete scalar fields".into());
        }
        let mut layout = Layout::new();
        for (ty, field) in &record.fields {
            if !scalar(ty) || layout.insert(field.clone(), ty.clone()).is_some() {
                return Err("IR8 record requires unique int/bool fields".into());
            }
        }
        if layouts.insert(record.name.clone(), layout).is_some() {
            return Err("IR8 duplicate record type".into());
        }
    }
    let function_names: BTreeSet<_> = program.functions.iter().map(|f| f.name.clone()).collect();
    let mut used_records = BTreeSet::new();
    for (f, indices) in program.functions.iter_mut().zip(explicit) {
        if indices.is_empty() {
            continue;
        }
        let mut reserved = function_names.clone();
        reserved.extend(layouts.keys().cloned());
        reserved.extend(f.params.iter().map(|(_, n)| n.clone()));
        reserved.extend(f.body.iter().filter_map(|s| match s {
            Stmt::Let { name, .. } => Some(name.clone()),
            _ => None,
        }));
        let mut slots = Slots::new();
        let mut body = Vec::new();
        let Some((last, prefix)) = f.body.split_last_mut() else {
            return Err("IR8 record function requires terminal".into());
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
                return Err("IR8 record flattening permits only immutable root bindings".into());
            };
            if let Type::Named(kind) = ty {
                let Expr::Record(literal, entries) = value else {
                    return Err("IR8 record binding requires an explicit record literal".into());
                };
                let layout = layouts
                    .get(kind)
                    .ok_or("IR8 record binding requires a declared concrete struct")?;
                if kind != literal
                    || !indices.contains(&index)
                    || entries.len() != layout.len()
                    || slots.contains_key(name)
                {
                    return Err(
                        "IR8 record declaration/literal mismatch or duplicate root binding".into(),
                    );
                }
                let mut fields = Fields::new();
                // Literal order, not declaration order, is required by DUR.
                // Each expression initializes one fresh scalar slot exactly
                // once, including fields never subsequently read.
                for (field_index, (field, item)) in entries.iter_mut().enumerate() {
                    let field_type = layout.get(field).ok_or("IR8 unknown record field")?;
                    expression(item, &slots)?;
                    let generated = format!("genesis_record_{index}_{field_index}");
                    if !reserved.insert(generated.clone())
                        || super::check::name_ok(&generated, false).is_err()
                        || super::builtins::resolve(&generated).is_some()
                        || fields.insert(field.clone(), generated.clone()).is_some()
                    {
                        return Err(
                            "IR8 record generated local name collision or duplicate field".into(),
                        );
                    }
                    body.push(Stmt::Let {
                        mutable: false,
                        ty: field_type.clone(),
                        name: generated,
                        value: item.clone(),
                        initializer_range: *initializer_range,
                        binding_range: *binding_range,
                    });
                }
                used_records.insert(kind.clone());
                slots.insert(name.clone(), fields);
            } else {
                if !scalar(ty) || slots.contains_key(name) {
                    return Err(
                        "IR8 record flattening requires scalar non-shadowing root bindings".into(),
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
    // Do not silently erase declarations that did not participate in this
    // narrow storage construct; unsupported types cannot become invisible.
    if used_records.len() != layouts.len() {
        return Err(
            "IR8 every record declaration requires an explicit root literal binding".into(),
        );
    }
    program.structs.clear();
    Ok(())
}
