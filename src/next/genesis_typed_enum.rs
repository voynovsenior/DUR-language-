//! Typed source-only lowering for a local closed, fieldless enum. No
//! fabricated external tag values: only checked nominal constructors inhabit
//! the root, and it cannot escape the function or be passed as a scalar.
use super::ast::{AssignOp, Binary, Expr, Program, Stmt, Type};
use std::collections::{BTreeMap, BTreeSet};

type R<T> = Result<T, String>;
fn scalar(t: &Type) -> bool {
    matches!(t, Type::Int | Type::Bool)
}
fn scalar_expr(e: &Expr, root: &str) -> bool {
    match e {
        Expr::Int(_) | Expr::Bool(_) => true,
        Expr::Name(n, _) => n != root,
        Expr::Call(_, args, _) => args.iter().all(|e| scalar_expr(e, root)),
        Expr::Unary(_, v) => scalar_expr(v, root),
        Expr::Binary(_, x, y) => scalar_expr(x, root) && scalar_expr(y, root),
        _ => false,
    }
}
fn tag(e: &Expr, kind: &str, variants: &[String]) -> R<Expr> {
    if let Expr::Variant(owner, name, args) = e {
        if owner == kind && args.is_empty() {
            if let Some(i) = variants.iter().position(|v| v == name) {
                return Ok(Expr::Int(i as i64));
            }
        }
    }
    Err("IR8 enum requires an explicit matching fieldless constructor".into())
}
pub(super) fn flatten(p: &mut Program) -> R<()> {
    // Check an independent AST: inference and normalization of the original
    // must not widen admission for unrelated functions after tag lowering.
    super::check_program(&mut p.clone()).map_err(|e| e.message)?;
    if p.enums.len() > 8
        || !p.structs.is_empty()
        || !p.record_templates.is_empty()
        || !p.enum_templates.is_empty()
        || !p.traits.is_empty()
        || !p.impls.is_empty()
        || p.functions.iter().any(|f| {
            !f.type_params.is_empty() || !scalar(&f.ret) || f.params.iter().any(|(t, _)| !scalar(t))
        })
    {
        return Err(
            "IR8 enum profile requires concrete fieldless enums and scalar function boundaries"
                .into(),
        );
    }
    let mut layouts = BTreeMap::new();
    for def in &p.enums {
        if !def.type_params.is_empty()
            || def.has_concrete_projections
            || !(2..=8).contains(&def.variants.len())
            || def.variants.iter().any(|(_, t)| !t.is_empty())
        {
            return Err("IR8 enum profile requires 2..8 concrete fieldless variants".into());
        }
        layouts.insert(
            def.name.clone(),
            def.variants
                .iter()
                .map(|(n, _)| n.clone())
                .collect::<Vec<_>>(),
        );
    }
    let mut used = BTreeSet::new();
    for f in &mut p.functions {
        if !matches!(
            f.body.first(),
            Some(Stmt::Let {
                ty: Type::Named(_),
                ..
            })
        ) {
            continue;
        }
        let Some((decl, rest)) = f.body.split_first_mut() else {
            unreachable!()
        };
        let Stmt::Let {
            ty,
            value,
            name: root,
            ..
        } = decl
        else {
            unreachable!()
        };
        let Type::Named(kind) = ty else {
            return Err("IR8 enum explicit type changed".into());
        };
        let variants = layouts
            .get(kind)
            .ok_or("IR8 enum root needs a declared enum")?;
        let kind = kind.clone();
        *value = tag(value, &kind, variants)?;
        *ty = Type::Int;
        let (terminal, prefix) = rest
            .split_last_mut()
            .ok_or("IR8 enum requires terminal match")?;
        if let [Stmt::If { cond, yes, no, .. }] = prefix {
            if !scalar_expr(cond, root) {
                return Err("IR8 enum branch condition must be scalar".into());
            }
            for body in [yes, no] {
                match &mut body[..] {
                    [Stmt::Assign {
                        name,
                        op: AssignOp::Set,
                        value,
                        ..
                    }] if name == root => *value = tag(value, &kind, variants)?,
                    _ => {
                        return Err(
                            "IR8 enum selection needs one explicit constructor assignment per arm"
                                .into(),
                        )
                    }
                }
            }
        } else if !prefix.is_empty() {
            return Err("IR8 enum permits one optional selecting if".into());
        }
        let Stmt::Match {
            value: Expr::Name(n, range),
            arms,
        } = terminal
        else {
            return Err("IR8 enum requires terminal match on its named root".into());
        };
        if n != root {
            return Err("IR8 enum scrutinee must be its initialized root".into());
        }
        let mut tail = None;
        // Frontend already checked exhaustiveness, disjoint arms, and wildcard
        // position. Recheck coverage here before eliding the final comparison.
        let mut seen = BTreeSet::new();
        let mut wildcard = false;
        for (i, arm) in arms.iter().enumerate() {
            if arm.wildcard() {
                if i + 1 != arms.len() {
                    return Err("IR8 enum wildcard must be last".into());
                }
                wildcard = true;
            } else if arm.enum_name != kind
                || !seen.insert(arm.variant.as_str())
                || !variants.contains(&arm.variant)
            {
                return Err("IR8 enum invalid nominal arm".into());
            }
            if !arm.bindings.is_empty()
                || !matches!(&arm.body[..], [Stmt::Return(e,_)] if scalar_expr(e,root))
            {
                return Err("IR8 enum arms require one scalar return without bindings".into());
            }
        }
        if !wildcard && seen.len() != variants.len() {
            return Err("IR8 enum nonexhaustive match".into());
        }
        for arm in arms.iter().rev() {
            let body = arm.body[0].clone();
            tail = Some(match tail {
                None => body,
                Some(other) => {
                    let i = variants
                        .iter()
                        .position(|v| *v == arm.variant)
                        .ok_or("IR8 enum unknown variant")?;
                    Stmt::If {
                        cond: Expr::Binary(
                            Binary::Eq,
                            Box::new(Expr::Name(root.clone(), *range)),
                            Box::new(Expr::Int(i as i64)),
                        ),
                        cond_range: *range,
                        yes: vec![body],
                        no: vec![other],
                    }
                }
            });
        }
        *terminal = tail.ok_or("IR8 enum empty match")?;
        used.insert(kind);
    }
    if layouts.len() != used.len() {
        return Err("IR8 enum declarations must be used by explicit local matches".into());
    }
    p.enums.clear();
    Ok(())
}
