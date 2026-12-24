//! Bounded explicit scalar specialization for typed IR8.
//! Each one-parameter template may be selected at Bool and/or i64 outside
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

type Choices = BTreeMap<String, BTreeSet<Scalar>>;
type Names = BTreeMap<(String, Scalar), String>;

enum Pass<'a> {
    Collect(&'a mut Choices),
    Rewrite(&'a Names),
}

fn scalar(ty: &mut Type, param: (&str, Scalar)) -> R<()> {
    if matches!(ty, Type::Int | Type::Bool) {
        return Ok(());
    }
    if matches!(ty, Type::Param(t)|Type::Named(t) if t==param.0) {
        *ty = param.1.ty();
        return Ok(());
    }
    Err("IR8 generic specialization requires direct Bool/i64 or one parameter".into())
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
                let choice = Scalar::explicit(sig)?;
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

fn concrete(f: &mut Function, choice: Scalar, name: String) -> R<()> {
    let parameter = f.type_params[0].clone();
    let param = (parameter.as_str(), choice);
    scalar(&mut f.ret, param)?;
    for (ty, _) in &mut f.params {
        scalar(ty, param)?;
    }
    for stmt in &mut f.body {
        if let Stmt::Let { ty, .. } = stmt {
            scalar(ty, param)?;
        }
    }
    f.type_params.clear();
    f.name = name;
    Ok(())
}

pub(super) fn specialize(program: &mut Program) -> R<()> {
    // This may materialize originally inferred local types. Do not collect
    // or rewrite any selection before the original generic frontend succeeds.
    super::check_program(program).map_err(|why| why.message)?;

    let templates: BTreeSet<_> = program
        .functions
        .iter()
        .filter(|f| !f.type_params.is_empty())
        .map(|f| f.name.clone())
        .collect();
    let mut choices = Choices::new();
    let mut reserved = BTreeSet::new();

    for f in &mut program.functions {
        let generic = templates.contains(&f.name);
        reserved.insert(f.name.clone());
        reserved.extend(f.params.iter().map(|(_, name)| name.clone()));
        reserved.extend(f.body.iter().filter_map(|s| match s {
            Stmt::Let { name, .. } => Some(name.clone()),
            _ => None,
        }));
        if generic {
            match f.type_params.as_slice() {
                [name] if f.type_bounds.is_empty() && f.bound_equalities.is_empty()
                    && f.return_borrow.is_none() && !f.has_concrete_projections
                    && f.params.iter().any(|(ty,_)| matches!(ty, Type::Param(t)|Type::Named(t) if t==name)) => (),
                _ => return Err("IR8 generic specialization requires one unbounded direct scalar input parameter".into()),
            }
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
        for &choice in set {
            let name = if set.len() == 1 {
                template.clone()
            } else {
                let name = format!("{template}{}", choice.suffix());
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
            names.insert((template.clone(), choice), name);
        }
    }

    let mut functions = Vec::with_capacity(count);
    for f in &program.functions {
        if templates.contains(&f.name) {
            let set = &choices[&f.name];
            for &choice in set {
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
                    names[&(f.name.clone(), choice)].clone(),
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
    Ok(())
}
