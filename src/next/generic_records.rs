//! Bounded nominal monomorphization before ordinary record/enum checking.
//! Concrete instances reuse the existing layout, ownership and Rust paths.
use super::{ast::*, check::name_ok};
use std::collections::BTreeSet;

pub(super) const MAX_PARAMS: usize = 2;
const MAX_TEMPLATES: usize = 32;
// Keep the existing record symbol spelling. The resolved base is unique
// across both nominal kinds; source identifiers cannot forge this prefix.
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
    let records = program
        .structs
        .iter()
        .filter(|def| !def.type_params.is_empty())
        .count();
    let enums = program
        .enums
        .iter()
        .filter(|def| !def.type_params.is_empty())
        .count();
    if records == 0 && enums == 0 {
        return Ok(());
    }
    if records > MAX_TEMPLATES {
        return Err(format!("generic record template limit ({MAX_TEMPLATES})"));
    }
    if enums > MAX_TEMPLATES {
        return Err(format!("generic enum template limit ({MAX_TEMPLATES})"));
    }
    let mut seen: BTreeSet<_> = program
        .traits
        .iter()
        .map(String::as_str)
        .chain(
            program
                .enums
                .iter()
                .filter(|def| def.type_params.is_empty())
                .map(|def| def.name.as_str()),
        )
        .chain(program.functions.iter().map(|def| def.name.as_str()))
        .chain(
            program
                .structs
                .iter()
                .filter(|def| def.type_params.is_empty())
                .map(|def| def.name.as_str()),
        )
        .collect();
    let mut record_instances = Vec::new();
    for def in program
        .structs
        .iter()
        .filter(|def| !def.type_params.is_empty())
    {
        name_ok(&def.name, false)?;
        if !seen.insert(&def.name) {
            return Err(format!("duplicate generic record declaration {}", def.name));
        }
        validate_record(def)?;
        for_each_instance(def.type_params.len(), |signature, values| {
            record_instances.push(StructDef {
                name: application(&def.name, signature),
                type_params: Vec::new(),
                has_concrete_projections: false,
                fields: def
                    .fields
                    .iter()
                    .map(|(ty, field)| (substitute(ty, &def.type_params, values), field.clone()))
                    .collect(),
            });
        });
    }
    let mut enum_instances = Vec::new();
    for def in program
        .enums
        .iter()
        .filter(|def| !def.type_params.is_empty())
    {
        name_ok(&def.name, false)?;
        if !seen.insert(&def.name) {
            return Err(format!("duplicate generic enum declaration {}", def.name));
        }
        validate_enum(def)?;
        for_each_instance(def.type_params.len(), |signature, values| {
            enum_instances.push(EnumDef {
                name: application(&def.name, signature),
                type_params: Vec::new(),
                has_concrete_projections: false,
                variants: def
                    .variants
                    .iter()
                    .map(|(tag, types)| {
                        let supplied = types
                            .iter()
                            .map(|ty| substitute(ty, &def.type_params, values))
                            .collect();
                        (tag.clone(), supplied)
                    })
                    .collect(),
            });
        });
    }
    program.structs.retain(|def| def.type_params.is_empty());
    program.structs.extend(record_instances);
    program.enums.retain(|def| def.type_params.is_empty());
    program.enums.extend(enum_instances);
    Ok(())
}

fn for_each_instance(params: usize, mut insert: impl FnMut(&str, &[&Type])) {
    for (first_tag, first) in &SCALARS {
        if params == 1 {
            insert(first_tag, &[first]);
        } else {
            for (second_tag, second) in &SCALARS {
                let signature = format!("{first_tag},{second_tag}");
                insert(&signature, &[first, second]);
            }
        }
    }
}

fn parameters<'a>(
    kind: &str,
    name: &str,
    params: &'a [String],
) -> Result<BTreeSet<&'a str>, String> {
    if params.len() > MAX_PARAMS {
        return Err(format!(
            "generic {kind} {name} exceeds {MAX_PARAMS} type parameters"
        ));
    }
    let mut parameters = BTreeSet::new();
    for p in params {
        name_ok(p, false)?;
        if p == "Self" || !parameters.insert(p.as_str()) {
            return Err(format!("invalid or duplicate generic {kind} parameter {p}"));
        }
    }
    Ok(parameters)
}

fn admissible<'a>(
    ty: &'a Type,
    parameters: &BTreeSet<&str>,
    used: &mut BTreeSet<&'a str>,
    depth: usize,
) -> bool {
    match ty {
        t if t.is_copy_atom() => true,
        Type::Named(p) if parameters.contains(p.as_str()) => {
            used.insert(p.as_str());
            true
        }
        Type::Option(item) if depth < MAX_STANDARD_TYPE_DEPTH => {
            admissible(item, parameters, used, depth + 1)
        }
        Type::Result(ok, err) if depth < MAX_STANDARD_TYPE_DEPTH => {
            admissible(ok, parameters, used, depth + 1)
                && admissible(err, parameters, used, depth + 1)
        }
        _ => false,
    }
}

fn require_used(
    kind: &str,
    name: &str,
    params: &BTreeSet<&str>,
    used: &BTreeSet<&str>,
) -> Result<(), String> {
    if let Some(unused) = params.difference(used).next() {
        return Err(format!(
            "unused generic {kind} type parameter {unused} in {name}"
        ));
    }
    Ok(())
}

fn validate_record(def: &StructDef) -> Result<(), String> {
    let params = parameters("record", &def.name, &def.type_params)?;
    if def.fields.len() > MAX_RECORD_FIELDS {
        return Err(format!(
            "generic record {} exceeds {MAX_RECORD_FIELDS} fields",
            def.name
        ));
    }
    let mut used = BTreeSet::new();
    let mut fields = BTreeSet::new();
    for (ty, field) in &def.fields {
        name_ok(field, false)?;
        if !fields.insert(field.as_str()) {
            return Err(format!("duplicate field declaration {}.{field}", def.name));
        }
        if *ty != Type::OwnBytes && !admissible(ty, &params, &mut used, 0) {
            return Err(format!(
                "generic record field {}.{field} requires a bounded Copy shape or a declared type parameter, or a direct own Bytes field",
                def.name
            ));
        }
    }
    require_used("record", &def.name, &params, &used)
}

fn validate_enum(def: &EnumDef) -> Result<(), String> {
    let params = parameters("enum", &def.name, &def.type_params)?;
    if !(1..=MAX_VARIANTS).contains(&def.variants.len()) {
        return Err(format!(
            "generic enum {} requires 1..={MAX_VARIANTS} variants",
            def.name
        ));
    }
    let mut tags = BTreeSet::new();
    let mut used = BTreeSet::new();
    for (tag, types) in &def.variants {
        name_ok(tag, false)?;
        if !tags.insert(tag.as_str()) {
            return Err(format!("duplicate enum variant {}::{tag}", def.name));
        }
        if types.len() > MAX_PAYLOADS
            || types
                .iter()
                .any(|ty| !admissible(ty, &params, &mut used, 0))
        {
            return Err(format!("generic enum payload {}::{tag} requires up to {MAX_PAYLOADS} bounded Copy payloads with declared type parameters", def.name));
        }
    }
    require_used("enum", &def.name, &params, &used)
}

fn substitute(ty: &Type, params: &[String], substitutions: &[&Type]) -> Type {
    match ty {
        Type::Named(name) => {
            let index = params
                .iter()
                .position(|p| p == name)
                .expect("validated parameter");
            (*substitutions[index]).clone()
        }
        Type::Option(item) => Type::Option(Box::new(substitute(item, params, substitutions))),
        Type::Result(ok, err) => Type::Result(
            Box::new(substitute(ok, params, substitutions)),
            Box::new(substitute(err, params, substitutions)),
        ),
        concrete => concrete.clone(),
    }
}
