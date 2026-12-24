//! Bounded linear mutable scalar root bindings, lowered into immutable
//! versioned slots. No joins, loops, mutable aggregate, reference or ABI.
use super::ast::{AssignOp, Binary, Expr, Program, Stmt, Type};
use std::collections::{BTreeMap, BTreeSet};
type R<T> = Result<T, String>;
struct Version {
    kind: Type,
    name: String,
}
type Versions = BTreeMap<String, Version>;
fn scalar(ty: &Type) -> bool {
    matches!(ty, Type::Int | Type::Bool)
}
fn needs_rewrite(body: &[Stmt]) -> bool {
    body.iter()
        .any(|s| matches!(s, Stmt::Let { mutable: true, .. } | Stmt::Assign { .. }))
}
pub(super) fn has_root(program: &Program) -> bool {
    program.functions.iter().any(|f| needs_rewrite(&f.body))
}
fn expression(expr: &mut Expr, versions: &Versions) -> R<()> {
    match expr {
        Expr::Int(_) | Expr::Bool(_) => Ok(()),
        Expr::Name(name, _) => {
            if let Some(current) = versions.get(name) {
                *name = current.name.clone();
            }
            Ok(())
        }
        Expr::Unary(_, value) => expression(value, versions),
        Expr::Binary(_, left, right) => {
            expression(left, versions)?;
            expression(right, versions)
        }
        Expr::Call(_, args, _) => {
            for arg in args {
                expression(arg, versions)?;
            }
            Ok(())
        }
        _ => Err("IR8 linear mutation permits only scalar expressions".into()),
    }
}
fn terminal(stmt: &mut Stmt, versions: &Versions) -> R<()> {
    match stmt {
        Stmt::Return(v, _) => expression(v, versions),
        Stmt::If { cond, yes, no, .. } => {
            let ([a], [b]) = (yes.as_mut_slice(), no.as_mut_slice()) else {
                return Err("IR8 linear mutation requires terminal if/else without joins".into());
            };
            expression(cond, versions)?;
            terminal(a, versions)?;
            terminal(b, versions)
        }
        _ => Err("IR8 linear mutation requires terminal return or condition".into()),
    }
}
fn compound(op: AssignOp) -> Option<Binary> {
    Some(match op {
        AssignOp::Set => return None,
        AssignOp::Add => Binary::Add,
        AssignOp::Sub => Binary::Sub,
        AssignOp::Mul => Binary::Mul,
        AssignOp::Div => Binary::Div,
        AssignOp::Rem => Binary::Rem,
        AssignOp::BitAnd => Binary::BitAnd,
        AssignOp::BitXor => Binary::BitXor,
        AssignOp::BitOr => Binary::BitOr,
        AssignOp::Shl => Binary::Shl,
        AssignOp::Shr => Binary::Shr,
    })
}
pub(super) fn flatten(program: &mut Program) -> R<()> {
    // Record which original mutable declarations were explicitly scalar,
    // before ordinary frontend inference can erase auto placeholders.
    let explicit: Vec<BTreeSet<usize>> = program
        .functions
        .iter()
        .map(|f| {
            f.body
                .iter()
                .enumerate()
                .filter_map(|(i, s)| {
                    matches!(s,Stmt::Let{mutable:true,ty,..} if scalar(ty)).then_some(i)
                })
                .collect()
        })
        .collect();
    super::check_program(program).map_err(|why| why.message)?;
    if program.functions.iter().any(|f| {
        !f.type_params.is_empty() || !scalar(&f.ret) || f.params.iter().any(|(t, _)| !scalar(t))
    }) {
        return Err(
            "IR8 linear mutation requires ordinary scalar function signatures without generics"
                .into(),
        );
    }
    let function_names: BTreeSet<_> = program.functions.iter().map(|f| f.name.clone()).collect();
    for (f, decls) in program.functions.iter_mut().zip(explicit) {
        if !needs_rewrite(&f.body) {
            continue;
        }
        let mut reserved = function_names.clone();
        reserved.extend(f.params.iter().map(|(_, n)| n.clone()));
        reserved.extend(f.body.iter().filter_map(|s| match s {
            Stmt::Let { name, .. } => Some(name.clone()),
            _ => None,
        }));
        let mut versions = Versions::new();
        let mut body = Vec::new();
        let Some((last, prefix)) = f.body.split_last_mut() else {
            return Err("IR8 linear mutation requires final terminal".into());
        };
        for (index, stmt) in prefix.iter_mut().enumerate() {
            match stmt {
                Stmt::Let {
                    mutable,
                    ty,
                    name,
                    value,
                    ..
                } => {
                    if !scalar(ty) || versions.contains_key(name) {
                        return Err(
                            "IR8 linear mutation requires scalar non-shadowing root bindings"
                                .into(),
                        );
                    }
                    expression(value, &versions)?;
                    if *mutable {
                        if !decls.contains(&index) {
                            return Err("IR8 mutable root must have explicit int/bool type".into());
                        }
                        versions.insert(
                            name.clone(),
                            Version {
                                kind: ty.clone(),
                                name: name.clone(),
                            },
                        );
                        *mutable = false;
                    }
                    body.push(stmt.clone());
                }
                Stmt::Assign {
                    name,
                    range,
                    op,
                    value,
                } => {
                    let current = versions.get(name).ok_or(
                        "IR8 assignment requires an initialized explicit mutable scalar root",
                    )?;
                    expression(value, &versions)?;
                    // For a compound operation, capture the *previous* slot
                    // first and evaluate the rewritten RHS exactly once. Set
                    // uses only RHS. No mutation, alias or join remains in IR8.
                    let value = if let Some(bin) = compound(*op) {
                        if current.kind != Type::Int {
                            return Err("IR8 compound assignment requires int".into());
                        }
                        Expr::Binary(
                            bin,
                            Box::new(Expr::Name(current.name.clone(), *range)),
                            Box::new(value.clone()),
                        )
                    } else {
                        value.clone()
                    };
                    let generated = format!("genesis_mut_{index}");
                    if !reserved.insert(generated.clone())
                        || super::check::name_ok(&generated, false).is_err()
                        || super::builtins::resolve(&generated).is_some()
                    {
                        return Err("IR8 mutable version generated local name collision".into());
                    }
                    let kind = current.kind.clone();
                    body.push(Stmt::Let {
                        mutable: false,
                        ty: kind.clone(),
                        name: generated.clone(),
                        value,
                        initializer_range: *range,
                        binding_range: *range,
                    });
                    versions.insert(
                        name.clone(),
                        Version {
                            kind,
                            name: generated,
                        },
                    );
                }
                _ => {
                    return Err(
                        "IR8 linear mutation permits only root scalar declarations and assignments"
                            .into(),
                    );
                }
            }
        }
        terminal(last, &versions)?;
        body.push(last.clone());
        f.body = body;
    }
    Ok(())
}
