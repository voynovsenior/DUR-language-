//! Bounded nominal monomorphization before ordinary record/enum checking.
//! Concrete instances reuse the existing layout, ownership and Rust paths.
use super::{ast::*, check::name_ok};
use std::collections::{BTreeMap, BTreeSet};

pub(super) const MAX_PARAMS: usize = 2;
const MAX_TEMPLATES: usize = 32;
const MAX_INSTANCES: usize = 576; // old full 32 × 9 expansion of each nominal kind
// Keep the existing record symbol spelling. The resolved base is unique
// across both nominal kinds; source identifiers cannot forge this prefix.
const PREFIX: &str = "@record:";
pub(super) fn application(name: &str, signature: &str) -> String {
    format!("{PREFIX}{signature}:{name}")
}

pub(super) fn split_application(name: &str) -> Option<(&str, &str)> {
    let (signature, base) = name.strip_prefix(PREFIX)?.split_once(':')?;
    let mut args = signature.split(',');
    let valid = |arg: &str| ScalarPlace::from_canonical_source(arg).is_some();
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
    let mut requested = Requests::default();
    requested.program(program);
    let candidates = program
        .structs
        .iter()
        .map(|def| (&def.name, def.type_params.len()))
        .chain(
            program
                .enums
                .iter()
                .map(|def| (&def.name, def.type_params.len())),
        )
        .filter(|(_, params)| *params != 0)
        .map(|(name, params)| requested.count(name, params))
        .sum::<usize>();
    if candidates > MAX_INSTANCES {
        return Err(format!("generic nominal instance limit ({MAX_INSTANCES})"));
    }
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
        requested.visit(&def.name, def.type_params.len(), |signature, values| {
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
        requested.visit(&def.name, def.type_params.len(), |signature, values| {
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
    // Keep declaration identity even when no concrete specialization is needed:
    // an ordinary binding may not shadow an unused nominal template.
    program.record_templates.extend(
        program
            .structs
            .iter()
            .filter(|def| !def.type_params.is_empty())
            .map(|def| def.name.clone()),
    );
    program.enum_templates.extend(
        program
            .enums
            .iter()
            .filter(|def| !def.type_params.is_empty())
            .map(|def| def.name.clone()),
    );
    program.structs.retain(|def| def.type_params.is_empty());
    program.structs.extend(record_instances);
    program.enums.retain(|def| def.type_params.is_empty());
    program.enums.extend(enum_instances);
    Ok(())
}

#[derive(Default)]
struct Requests(BTreeMap<String, BTreeSet<String>>);

impl Requests {
    fn add(&mut self, symbol: &str) {
        if let Some((base, signature)) = split_application(symbol) {
            self.0
                .entry(base.to_owned())
                .or_default()
                .insert(signature.to_owned());
        }
    }

    fn count(&self, name: &str, params: usize) -> usize {
        self.0
            .get(name)
            .into_iter()
            .flatten()
            .filter(|signature| signature.split(',').count() == params)
            .count()
    }

    fn visit(&self, name: &str, params: usize, mut insert: impl FnMut(&str, &[&Type])) {
        if let Some(signatures) = self.0.get(name) {
            for signature in signatures {
                let values = signature
                    .split(',')
                    .map(|tag| {
                        ScalarPlace::from_canonical_source(tag)
                            .expect("known nominal scalar tag")
                            .value_type()
                    })
                    .collect::<Vec<_>>();
                let values: Vec<_> = values.iter().collect();
                if values.len() == params {
                    insert(signature, &values);
                }
            }
        }
    }

    fn ty(&mut self, t: &Type) {
        match t {
            Type::Named(symbol) | Type::RecordRef(symbol, _) => self.add(symbol),
            Type::Tuple(items) => { for item in items {self.ty(item);} }
            Type::Array(inner, _) | Type::Option(inner) => self.ty(inner),
            Type::Result(first, second) => {
                self.ty(first);
                self.ty(second);
            }
            _ => {}
        }
    }

    fn static_ty(&mut self, t: &StaticType) {
        if let StaticType::Concrete(t) = t {
            self.ty(t);
        }
    }

    fn expr(&mut self, e: &Expr) {
        match e {
            Expr::Record(name, fields) => {
                self.add(name);
                for (_, e) in fields {
                    self.expr(e);
                }
            }
            Expr::Variant(name, _, items) => {
                self.add(name);
                for item in items {
                    self.expr(item);
                }
            }
            Expr::StdVariant(t, _, args) => {
                self.ty(t);
                for item in args {
                    self.expr(item);
                }
            }
            Expr::Call(_, items, _) | Expr::Array(items) | Expr::Tuple(items) | Expr::VectorOp(_, items) => {
                for item in items {
                    self.expr(item);
                }
            }
            Expr::Cast(t, item) => {
                self.ty(t);
                self.expr(item);
            }
            Expr::Unary(_, item)
            | Expr::Try(item)
            | Expr::TupleIndex(item, _)
            | Expr::Field(item, _, _)
            | Expr::CodePoint(item)
            | Expr::ArrayLen(item) => self.expr(item),
            Expr::Binary(_, left, right)
            | Expr::Index(left, right)
            | Expr::ArrayGet(left, right) => {
                self.expr(left);
                self.expr(right);
            }
            _ => {}
        }
    }

    fn body(&mut self, body: &[Stmt]) {
        for statement in body {
            match statement {
                Stmt::Let { ty, value, .. } => {
                    self.ty(ty);
                    self.expr(value);
                }
                Stmt::Assign { value, .. }
                | Stmt::AssignField { value, .. }
                | Stmt::AssignDeref { value, .. }
                | Stmt::Return(value, _)
                | Stmt::Drop(value)
                | Stmt::CallStatement(value) => self.expr(value),
                Stmt::AssignIndex { index, value, .. } => {
                    self.expr(index);
                    self.expr(value);
                }
                Stmt::If { cond, yes, no, .. } => {
                    self.expr(cond);
                    self.body(yes);
                    self.body(no);
                }
                Stmt::While { cond, body, .. } => {
                    self.expr(cond);
                    self.body(body);
                }
                Stmt::Block(nested) | Stmt::Loop(nested) => self.body(nested),
                Stmt::Match { value, arms } => {
                    self.expr(value);
                    for arm in arms {
                        self.add(&arm.enum_name);
                        self.body(&arm.body);
                    }
                }
                Stmt::UninitOwner { .. } | Stmt::Break | Stmt::Continue => {}
            }
        }
    }

    fn program(&mut self, program: &Program) {
        for record in &program.structs {
            for (field, _) in &record.fields {
                self.ty(field);
            }
        }
        for item in &program.enums {
            for (_, payloads) in &item.variants {
                for payload in payloads {
                    self.ty(payload);
                }
            }
        }
        for function in &program.functions {
            self.ty(&function.ret);
            for (param, _) in &function.params {
                self.ty(param);
            }
            for equality in &function.bound_equalities {
                self.ty(&equality.ty);
            }
            self.body(&function.body);
        }
        for method in &program.static_methods {
            self.static_ty(&method.ret);
            for (param, _) in &method.params {
                self.static_ty(param);
            }
            if let Some(body) = &method.default_body {
                self.body(body);
            }
        }
        for implementation in &program.impls {
            self.ty(&implementation.ty);
            for (_, binding) in &implementation.associated_types {
                self.ty(binding);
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

fn shape_cells<'a>(
    ty: &'a Type,
    parameters: &BTreeSet<&str>,
    used: &mut BTreeSet<&'a str>,
    depth: usize,
) -> Option<usize> {
    match ty {
        t if t.is_copy_atom() => Some(1),
        Type::Named(p) if parameters.contains(p.as_str()) => {
            used.insert(p.as_str());
            Some(1)
        }
        Type::Option(item) if depth < MAX_STANDARD_TYPE_DEPTH => {
            Some(1 + shape_cells(item, parameters, used, depth + 1)?)
        }
        Type::Result(ok, err) if depth < MAX_STANDARD_TYPE_DEPTH => Some(
            1 + shape_cells(ok, parameters, used, depth + 1)?
                .max(shape_cells(err, parameters, used, depth + 1)?),
        ),
        Type::Tuple(items) if depth < MAX_STANDARD_TYPE_DEPTH
            && (1..=MAX_TUPLE_ITEMS).contains(&items.len()) =>
        {
            let mut cells = 0;
            for item in items {
                cells += shape_cells(item, parameters, used, depth + 1)?;
                if cells > MAX_TUPLE_CELLS {
                    return None;
                }
            }
            Some(cells)
        }
        _ => None,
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
        if *ty != Type::OwnBytes && shape_cells(ty, &params, &mut used, 0).is_none() {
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
                .any(|ty| shape_cells(ty, &params, &mut used, 0).is_none())
        {
            return Err(format!(
                "generic enum payload {}::{tag} requires up to {MAX_PAYLOADS} bounded Copy payloads with declared type parameters",
                def.name
            ));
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
        Type::Tuple(items) => Type::Tuple(items.iter().map(|item| substitute(item, params, substitutions)).collect()),
        Type::Option(item) => Type::Option(Box::new(substitute(item, params, substitutions))),
        Type::Result(ok, err) => Type::Result(
            Box::new(substitute(ok, params, substitutions)),
            Box::new(substitute(err, params, substitutions)),
        ),
        concrete => concrete.clone(),
    }
}
