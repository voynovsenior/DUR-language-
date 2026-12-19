//! Bounded nominal record monomorphization, before ordinary record checking.
//! Concrete instances reuse the existing layout, ownership and Rust paths.
use super::{ast::*, check::name_ok};
use std::collections::BTreeSet;

pub(super) const MAX_PARAMS: usize = 2;
const MAX_TEMPLATES: usize = 32;
const MAX_FIELDS: usize = MAX_RECORD_FIELDS;
// A source identifier cannot forge this internal nominal identity.
const PREFIX: &str = "@record:";
const SCALARS: [(&str, Type); 3] = [
    ("int", Type::Int),
    ("bool", Type::Bool),
    ("float64", Type::Float),
];

pub(super) fn application(name: &str, signature: &str) -> String {
    format!("{PREFIX}{signature}:{name}")
}

pub(super) fn split_application(name: &str) -> Option<(&str, &str)> {
    let (signature, base) = name.strip_prefix(PREFIX)?.split_once(':')?;
    let mut args = signature.split(',');
    let valid = |arg: &str| SCALARS.iter().any(|(tag, _)| *tag == arg);
    if base.is_empty()
        || base.contains(':')
        || !args.next().is_some_and(valid)
        || args.next().is_some_and(|arg| !valid(arg))
        || args.next().is_some()
    {
        return None;
    }
    Some((base, signature))
}

pub(super) fn materialize(program: &mut Program) -> Result<(), String> {
    let count = program
        .structs
        .iter()
        .filter(|def| !def.type_params.is_empty())
        .count();
    if count == 0 {
        return Ok(());
    }
    if count > MAX_TEMPLATES {
        return Err(format!("generic record template limit ({MAX_TEMPLATES})"));
    }
    let mut seen: BTreeSet<_> = program
        .traits
        .iter()
        .map(String::as_str)
        .chain(program.enums.iter().map(|def| def.name.as_str()))
        .chain(program.functions.iter().map(|def| def.name.as_str()))
        .chain(
            program
                .structs
                .iter()
                .filter(|def| def.type_params.is_empty())
                .map(|def| def.name.as_str()),
        )
        .collect();
    let mut instances = Vec::with_capacity(count * SCALARS.len().pow(MAX_PARAMS as u32));
    for def in program
        .structs
        .iter()
        .filter(|def| !def.type_params.is_empty())
    {
        name_ok(&def.name, false)?;
        if !seen.insert(&def.name) {
            return Err(format!("duplicate generic record declaration {}", def.name));
        }
        validate(def)?;
        for (first_tag, first) in &SCALARS {
            if def.type_params.len() == 1 {
                instances.push(specialize(def, first_tag, &[first]));
            } else {
                for (second_tag, second) in &SCALARS {
                    let signature = format!("{first_tag},{second_tag}");
                    instances.push(specialize(def, &signature, &[first, second]));
                }
            }
        }
    }
    program.structs.retain(|def| def.type_params.is_empty());
    program.structs.extend(instances);
    Ok(())
}

fn validate(def: &StructDef) -> Result<(), String> {
    if def.type_params.len() > MAX_PARAMS {
        return Err(format!(
            "generic record {} exceeds {MAX_PARAMS} type parameters",
            def.name
        ));
    }
    if def.fields.len() > MAX_FIELDS {
        return Err(format!(
            "generic record {} exceeds {MAX_FIELDS} fields",
            def.name
        ));
    }
    let mut parameters = BTreeSet::new();
    for p in &def.type_params {
        name_ok(p, false)?;
        if p == "Self" || !parameters.insert(p.as_str()) {
            return Err(format!("invalid or duplicate generic record parameter {p}"));
        }
    }
    let mut used = BTreeSet::new();
    let mut fields = BTreeSet::new();
    for (ty, field) in &def.fields {
        name_ok(field, false)?;
        if !fields.insert(field.as_str()) {
            return Err(format!("duplicate field declaration {}.{field}", def.name));
        }
        match ty {
            Type::Int | Type::Bool | Type::Float => {}
            Type::Named(p) if parameters.contains(p.as_str()) => {
                used.insert(p.as_str());
            }
            _ => {
                return Err(format!(
                "generic record field {}.{field} requires a scalar or a declared type parameter",
                def.name
            ))
            }
        }
    }
    if let Some(unused) = parameters.difference(&used).next() {
        return Err(format!(
            "unused generic record type parameter {unused} in {}",
            def.name
        ));
    }
    Ok(())
}

fn specialize(def: &StructDef, signature: &str, substitutions: &[&Type]) -> StructDef {
    let fields = def
        .fields
        .iter()
        .map(|(ty, field)| {
            let ty = match ty {
                Type::Named(name) => {
                    let index = def
                        .type_params
                        .iter()
                        .position(|p| p == name)
                        .expect("validated parameter");
                    (*substitutions[index]).clone()
                }
                concrete => concrete.clone(),
            };
            (ty, field.clone())
        })
        .collect();
    StructDef {
        name: application(&def.name, signature),
        type_params: Vec::new(),
        fields,
    }
}
