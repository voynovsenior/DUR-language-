//! Explicit single-instantiation scalar specialization for typed IR8.
//! Original generic frontend checks precede any specialization; the concrete
//! program then passes the normal deterministic frontend. Not general generics.
use super::ast::{Expr, Program, Stmt, Type};
use std::collections::{BTreeMap, BTreeSet};

type R<T> = Result<T, String>;

fn scalar(ty: &mut Type, param: Option<(&str, &Type)>) -> R<()> {
    if matches!(ty, Type::Int | Type::Bool) {
        return Ok(());
    }
    if let Some((name, value)) = param {
        if matches!(ty, Type::Param(t)|Type::Named(t) if t==name) {
            *ty = value.clone();
            return Ok(());
        }
    }
    Err("IR8 generic specialization requires direct Bool/i64 or one parameter".into())
}

fn expression(
    expr: &mut Expr,
    templates: &BTreeSet<String>,
    choices: &mut BTreeMap<String, Type>,
    within_template: bool,
) -> R<()> {
    match expr {
        Expr::Int(_) | Expr::Bool(_) | Expr::Name(..) => Ok(()),
        Expr::Unary(_, v) => expression(v, templates, choices, within_template),
        Expr::Binary(_, l, r) => {
            expression(l, templates, choices, within_template)?;
            expression(r, templates, choices, within_template)
        }
        Expr::Call(name, args, _) => {
            if let Some((callee, sig)) = super::associated::explicit_call_parts(name) {
                if within_template || !templates.contains(callee) {
                    return Err("IR8 generic calls require explicit selection outside templates".into());
                }
                let ty = super::associated::explicit_scalar(sig)
                    .filter(|t| matches!(t, Type::Int | Type::Bool))
                    .ok_or("IR8 generic call requires one explicit i64 or Bool")?;
                if choices.get(callee).is_some_and(|existing| existing != &ty) {
                    return Err("IR8 permits only one concrete scalar instantiation per template".into());
                }
                choices.insert(callee.to_owned(), ty);
                *name = callee.to_owned();
            } else if templates.contains(name) {
                return Err("IR8 generic call requires an explicit scalar argument".into());
            }
            for arg in args {
                expression(arg, templates, choices, within_template)?;
            }
            Ok(())
        }
        _ => Err("IR8 generic specialization does not represent this expression".into()),
    }
}

fn terminal(
    stmt: &mut Stmt,
    templates: &BTreeSet<String>,
    choices: &mut BTreeMap<String, Type>,
    within_template: bool,
) -> R<()> {
    match stmt {
        Stmt::Return(v, _) => expression(v, templates, choices, within_template),
        Stmt::If { cond, yes, no, .. } => {
            let ([a], [b]) = (yes.as_mut_slice(), no.as_mut_slice()) else {
                return Err("IR8 generic specialization requires terminal if/else".into());
            };
            expression(cond, templates, choices, within_template)?;
            terminal(a, templates, choices, within_template)?;
            terminal(b, templates, choices, within_template)
        }
        _ => Err("IR8 generic specialization requires terminal return or condition".into()),
    }
}

pub(super) fn specialize(program: &mut Program) -> R<()> {
    super::check_program(program).map_err(|why| why.message)?;
    let templates: BTreeSet<_> = program.functions.iter()
        .filter(|f| !f.type_params.is_empty()).map(|f| f.name.clone()).collect();
    let mut choices=BTreeMap::new();
    for f in &mut program.functions {
        let generic=templates.contains(&f.name);
        if generic {
            match f.type_params.as_slice() {
                [name] if f.type_bounds.is_empty() && f.bound_equalities.is_empty()
                    && f.return_borrow.is_none() && !f.has_concrete_projections
                    && f.params.iter().any(|(ty,_)| matches!(ty, Type::Param(t)|Type::Named(t) if t==name)) => (),
                _ => return Err("IR8 generic specialization requires one unbounded direct scalar input parameter".into()),
            }
        }
        let Some((last, prefix))=f.body.split_last_mut() else { return Err("IR8 generic profile needs terminal body".into()); };
        for s in prefix {
            match s {
                Stmt::Let {mutable:false,value,..}=>expression(value,&templates,&mut choices,generic)?,
                _=>return Err("IR8 generic profile permits immutable root bindings only".into())
            }
        }
        terminal(last,&templates,&mut choices,generic)?;
    }
    for f in &mut program.functions {
        if !templates.contains(&f.name) { continue; }
        let concrete=choices.get(&f.name).ok_or("IR8 generic template must be explicitly specialized")?;
        let parameter=f.type_params[0].clone();
        let param=Some((parameter.as_str(),concrete));
        scalar(&mut f.ret,param)?;
        for (ty,_) in &mut f.params { scalar(ty,param)?; }
        for stmt in &mut f.body {
            if let Stmt::Let {ty,..}=stmt { scalar(ty,param)?; }
        }
        f.type_params.clear();
    }
    Ok(())
}
