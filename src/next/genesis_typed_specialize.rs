//! Bounded explicit scalar specialization for typed IR8.
//! Each one- or two-parameter template may be selected at Bool and/or i64 outside
//! or inside other templates, with concrete Bool/i64 tags only. Original generic
//! checks precede all rewriting; the concrete
//! program then passes the unchanged deterministic frontend.
use super::ast::{Expr, Function, Program, Stmt, Type};
use std::collections::{BTreeMap, BTreeSet};

type R<T> = Result<T, String>;
const MAX_FUNCTIONS: usize = 128;
const MAX_NAME: usize = 128;

#[derive(Clone, Copy, Debug, Eq, Ord, PartialEq, PartialOrd)]
enum Scalar {
    Bool,
    Int,
}

impl Scalar {
    fn explicit(tag: &str) -> R<Self> {
        match super::associated::explicit_scalar(tag) {
            Some(Type::Bool) => Ok(Self::Bool),
            Some(Type::Int) => Ok(Self::Int),
            _ => Err("IR8 generic call requires one explicit i64 or Bool".into()),
        }
    }

    fn ty(self) -> Type {
        match self {
            Self::Bool => Type::Bool,
            Self::Int => Type::Int,
        }
    }

    fn suffix(self) -> &'static str {
        match self {
            Self::Bool => "__genesis_bool",
            Self::Int => "__genesis_i64",
        }
    }
}

type Choice = Vec<Scalar>;
type Choices = BTreeMap<String, BTreeSet<Choice>>;
type Names = BTreeMap<(String, Choice), String>;

fn explicit_choice(signature: &str) -> R<Choice> {
    let tags: Vec<_> = signature.split(',').collect();
    if !(1..=2).contains(&tags.len()) {
        return Err("IR8 generic call requires one or two explicit scalar arguments".into());
    }
    tags.into_iter().map(Scalar::explicit).collect()
}

enum Pass<'a> {
    Collect(&'a mut Choices),
    Rewrite(&'a Names),
}

fn scalar(ty: &mut Type, params: &[(String, Scalar)]) -> R<()> {
    if matches!(ty, Type::Int | Type::Bool) {
        return Ok(());
    }
    for (name, value) in params {
        if matches!(ty, Type::Param(t)|Type::Named(t) if t==name) {
            *ty = value.ty();
            return Ok(());
        }
    }
    Err("IR8 generic specialization requires direct Bool/i64 or a declared scalar parameter".into())
}

fn expression(
    expr: &mut Expr,
    templates: &BTreeSet<String>,
    pass: &mut Pass<'_>,
    template: Option<&str>,
) -> R<()> {
    match expr {
        Expr::Int(_) | Expr::Bool(_) | Expr::Name(..) => Ok(()),
        Expr::Unary(_, v) => expression(v, templates, pass, template),
        Expr::Binary(_, l, r) => {
            expression(l, templates, pass, template)?;
            expression(r, templates, pass, template)
        }
        Expr::Call(name, args, _) => {
            if let Some((callee, sig)) = super::associated::explicit_call_parts(name) {
                if !templates.contains(callee) {
                    return Err("IR8 generic call must select a known template".into());
                }
                if template == Some(callee) {
                    return Err("IR8 recursive generic template call".into());
                }
                let choice = explicit_choice(sig)?;
                match pass {
                    Pass::Collect(choices) => {
                        choices.entry(callee.to_owned()).or_default().insert(choice);
                    }
                    Pass::Rewrite(names) => {
                        *name = names
                            .get(&(callee.to_owned(), choice))
                            .ok_or("IR8 missing prevalidated specialization")?
                            .clone();
                    }
                }
            } else if templates.contains(name) {
                return Err("IR8 generic call requires an explicit scalar argument".into());
            }
            for arg in args {
                expression(arg, templates, pass, template)?;
            }
            Ok(())
        }
        _ => Err("IR8 generic specialization does not represent this expression".into()),
    }
}

fn terminal(
    stmt: &mut Stmt,
    templates: &BTreeSet<String>,
    pass: &mut Pass<'_>,
    template: Option<&str>,
) -> R<()> {
    match stmt {
        Stmt::Return(v, _) => expression(v, templates, pass, template),
        Stmt::If { cond, yes, no, .. } => {
            let ([a], [b]) = (yes.as_mut_slice(), no.as_mut_slice()) else {
                return Err("IR8 generic specialization requires terminal if/else".into());
            };
            expression(cond, templates, pass, template)?;
            terminal(a, templates, pass, template)?;
            terminal(b, templates, pass, template)
        }
        _ => Err("IR8 generic specialization requires terminal return or condition".into()),
    }
}

fn walk_body(
    f: &mut Function,
    templates: &BTreeSet<String>,
    pass: &mut Pass<'_>,
    template: Option<&str>,
) -> R<()> {
    let Some((last, prefix)) = f.body.split_last_mut() else {
        return Err("IR8 generic profile needs terminal body".into());
    };
    for s in prefix {
        match s {
            Stmt::Let {
                mutable: false,
                value,
                ..
            } => expression(value, templates, pass, template)?,
            _ => return Err("IR8 generic profile permits immutable root bindings only".into()),
        }
    }
    terminal(last, templates, pass, template)
}

fn concrete(f: &mut Function, choice: &[Scalar], name: String) -> R<()> {
    if f.type_params.len() != choice.len() {
        return Err("IR8 specialization arity mismatch".into());
    }
    let params: Vec<_> = f
        .type_params
        .iter()
        .cloned()
        .zip(choice.iter().copied())
        .collect();
    scalar(&mut f.ret, &params)?;
    for (ty, _) in &mut f.params {
        scalar(ty, &params)?;
    }
    for stmt in &mut f.body {
        if let Stmt::Let { ty, .. } = stmt {
            scalar(ty, &params)?;
        }
    }
    f.type_params.clear();
    f.type_bounds.clear();
    f.name = name;
    Ok(())
}

type MarkerImpls = BTreeSet<(String, Scalar)>;

fn collect_markers(program: &Program) -> R<MarkerImpls> {
    if !program.trait_parents.is_empty()
        || !program.static_methods.is_empty()
        || !program.associated_types.is_empty()
    {
        return Err("IR8 supports only empty marker trait bounds".into());
    }
    let used: BTreeSet<_> = program
        .functions
        .iter()
        .flat_map(|f| f.type_bounds.iter().map(|(_, marker)| marker.as_str()))
        .collect();
    if program
        .traits
        .iter()
        .any(|marker| !used.contains(marker.as_str()))
        || used
            .iter()
            .any(|marker| !program.traits.iter().any(|name| name == marker))
    {
        return Err("IR8 marker declarations must be used by a generic bound".into());
    }
    let mut result = MarkerImpls::new();
    for imp in &program.impls {
        if !imp.methods.is_empty()
            || !imp.associated_types.is_empty()
            || !used.contains(imp.trait_name.as_str())
        {
            return Err("IR8 supports only empty direct marker implementations".into());
        }
        let scalar = match imp.ty {
            Type::Bool => Scalar::Bool,
            Type::Int => Scalar::Int,
            _ => return Err("IR8 marker implementations require Bool or i64".into()),
        };
        if !result.insert((imp.trait_name.clone(), scalar)) {
            return Err("IR8 duplicate marker implementation".into());
        }
    }
    Ok(result)
}

fn verify_marker_choice(f: &Function, choice: &[Scalar], impls: &MarkerImpls) -> R<()> {
    for (param, marker) in &f.type_bounds {
        let index = f
            .type_params
            .iter()
            .position(|name| name == param)
            .ok_or("IR8 marker bound references unknown parameter")?;
        let concrete = choice
            .get(index)
            .ok_or("IR8 marker specialization arity mismatch")?;
        if !impls.contains(&(marker.clone(), *concrete)) {
            return Err(format!(
                "IR8 specialization {} does not satisfy marker trait {marker}",
                f.name
            ));
        }
    }
    Ok(())
}

pub(super) fn specialize(program: &mut Program) -> R<()> {
    // This may materialize originally inferred local types. Do not collect
    // or rewrite any selection before the original generic frontend succeeds.
    super::check_program(program).map_err(|why| why.message)?;

    // Only compile-time empty marker declarations and direct scalar impls
    // are erasable. Non-empty method/associated/inherited traits remain
    // outside the typed IR8 profile even after ordinary validation.
    let marker_impls = collect_markers(program)?;
    let templates: BTreeSet<_> = program
        .functions
        .iter()
        .filter(|f| !f.type_params.is_empty())
        .map(|f| f.name.clone())
        .collect();
    let mut choices = Choices::new();
    let mut reserved: BTreeSet<String> = program.traits.iter().cloned().collect();

    for f in &mut program.functions {
        let generic = templates.contains(&f.name);
        reserved.insert(f.name.clone());
        reserved.extend(f.params.iter().map(|(_, name)| name.clone()));
        reserved.extend(f.body.iter().filter_map(|s| match s {
            Stmt::Let { name, .. } => Some(name.clone()),
            _ => None,
        }));
        if generic
            && (!(1..=2).contains(&f.type_params.len())
                || !f.bound_equalities.is_empty()
                || f.return_borrow.is_some()
                || f.has_concrete_projections
                || !f.type_params.iter().all(|name| {
                    f.params
                        .iter()
                        .any(|(ty, _)| matches!(ty, Type::Param(t)|Type::Named(t) if t==name))
                }))
        {
            return Err("IR8 generic specialization requires one or two direct scalar input parameters with empty marker bounds only".into());
        }

        let template_name = f.name.clone();
        walk_body(
            f,
            &templates,
            &mut Pass::Collect(&mut choices),
            generic.then_some(template_name.as_str()),
        )?;
    }

    // Compute a complete deterministic mapping before rewriting. Existing
    // one-selection names are unchanged. Multi-selection names are injective
    // for the two suffixes and no collision with any original binding/name
    // or other generated name is silently resolved.
    let mut names = Names::new();
    let mut generated = BTreeSet::new();
    let mut count = program.functions.len() - templates.len();
    for template in &templates {
        let set = choices
            .get(template)
            .ok_or("IR8 generic template must be explicitly specialized")?;
        count = count
            .checked_add(set.len())
            .ok_or("IR8 specialization function count overflow")?;
        if count > MAX_FUNCTIONS {
            return Err("IR8 specialization exceeds 128 concrete functions".into());
        }
        for choice in set {
            let name = if set.len() == 1 {
                template.clone()
            } else {
                let suffix = if choice.len() == 1 {
                    choice[0].suffix().to_owned()
                } else {
                    let tags = choice
                        .iter()
                        .map(|t| match t {
                            Scalar::Bool => "bool",
                            Scalar::Int => "i64",
                        })
                        .collect::<Vec<_>>()
                        .join("_");
                    format!("__genesis_{tags}")
                };
                let name = format!("{template}{suffix}");
                if name.len() > MAX_NAME
                    || reserved.contains(&name)
                    || !generated.insert(name.clone())
                    || super::check::name_ok(&name, true).is_err()
                    || super::builtins::resolve(&name).is_some()
                {
                    return Err(format!(
                        "IR8 specialization generated name collision or limit: {name}"
                    ));
                }
                name
            };
            names.insert((template.clone(), choice.clone()), name);
        }
    }

    let mut functions = Vec::with_capacity(count);
    for f in &program.functions {
        if templates.contains(&f.name) {
            let set = &choices[&f.name];
            for choice in set {
                verify_marker_choice(f, choice, &marker_impls)?;
                // Source locations are not synthesized: both concrete
                // functions retain the verified original template locations.
                let mut instance = f.clone();
                // Rewrite explicit concrete calls using the prevalidated global
                // inventory before names and types are changed. Dependent tags
                // and inferred calls never enter the inventory.
                walk_body(
                    &mut instance,
                    &templates,
                    &mut Pass::Rewrite(&names),
                    Some(f.name.as_str()),
                )?;
                concrete(
                    &mut instance,
                    choice,
                    names[&(f.name.clone(), choice.clone())].clone(),
                )?;
                functions.push(instance);
            }
        } else {
            let mut ordinary = f.clone();
            walk_body(&mut ordinary, &templates, &mut Pass::Rewrite(&names), None)?;
            functions.push(ordinary);
        }
    }
    program.functions = functions;
    // All marker obligations were checked on the original program and again
    // on every concrete instance; no runtime meaning remains in empty markers.
    program.traits.clear();
    program.impls.clear();
    Ok(())
}
