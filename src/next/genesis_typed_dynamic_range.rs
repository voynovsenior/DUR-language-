//! Guard-proved finite dynamic range lowering. IR8 still has no runtime
//! loop opcode: a source-written guard proves which literal count is safe.
use super::ast::{Binary, Expr, Program, Stmt, TextRange, Type, Unary};
use std::collections::BTreeSet;
type R<T> = Result<T, String>;
const MAX_UPPER: i64 = 7;
fn scalar(ty: &Type) -> bool {
    matches!(ty, Type::Int | Type::Bool)
}
fn range_parts(stmt: &Stmt) -> Option<&[Stmt]> {
    match stmt {
        Stmt::Block(parts) if matches!(parts.first(),Some(Stmt::Let{name,..}) if name.starts_with("@range:")) => {
            Some(parts)
        }
        _ => None,
    }
}
fn literal(expr: &Expr) -> bool {
    matches!(expr, Expr::Int(_))
        || matches!(expr,Expr::Unary(Unary::Neg,v) if matches!(v.as_ref(),Expr::Int(_)))
}
fn dynamic(stmt: &Stmt) -> bool {
    matches!(range_parts(stmt).and_then(|parts|parts.get(1)),Some(Stmt::Let{value,..}) if !literal(value))
}
fn contains_candidate(f: &super::ast::Function) -> bool {
    matches!(f.body.last(),Some(Stmt::If{yes,..}) if yes.iter().any(dynamic))
}
fn guard(cond: &Expr) -> R<(&str, i64)> {
    let Expr::Binary(Binary::And, a, b) = cond else {
        return Err("Genesis guarded range requires canonical n>=0 && n<=K guard".into());
    };
    let (Expr::Binary(Binary::Ge, l, z), Expr::Binary(Binary::Le, r, k)) = (a.as_ref(), b.as_ref())
    else {
        return Err("Genesis guarded range requires canonical n>=0 && n<=K guard".into());
    };
    let (Expr::Name(n, _), Expr::Int(0), Expr::Name(m, _), Expr::Int(k)) =
        (l.as_ref(), z.as_ref(), r.as_ref(), k.as_ref())
    else {
        return Err("Genesis guarded range requires integer parameter and literal bounds".into());
    };
    if n != m || !(1..=MAX_UPPER).contains(k) {
        return Err("Genesis guarded range upper bound must be 1..7 on the same parameter".into());
    }
    Ok((n, *k))
}
fn reserve(body: &[Stmt], names: &mut BTreeSet<String>) {
    for stmt in body {
        match stmt {
            Stmt::Let { name, .. } => {
                names.insert(name.clone());
            }
            Stmt::If { yes, no, .. } => {
                reserve(yes, names);
                reserve(no, names);
            }
            Stmt::Block(body) | Stmt::While { body, .. } | Stmt::Loop(body) => reserve(body, names),
            Stmt::Match { arms, .. } => {
                for arm in arms {
                    names.extend(arm.bindings.iter().cloned());
                    reserve(&arm.body, names);
                }
            }
            _ => {}
        }
    }
}
pub(super) fn flatten(p: &mut Program) -> R<()> {
    let sites = p
        .functions
        .iter()
        .enumerate()
        .filter_map(|(i, f)| contains_candidate(f).then_some(i))
        .collect::<Vec<_>>();
    if sites.is_empty() {
        return Ok(());
    }
    if sites.len() != 1 {
        return Err("Genesis guarded dynamic range supports one site per module".into());
    }
    // Check original source with real dynamic range and guard before erasing
    // any scope or substituting literal bounds. The legacy checker owns
    // type/ownership/assignment validity, not this optimization.
    super::check_program(&mut p.clone()).map_err(|why| why.message)?;
    let fi = sites[0];
    let original = p.functions[fi].clone();
    if !original.type_params.is_empty()
        || !scalar(&original.ret)
        || original.params.iter().any(|(t, _)| !scalar(t))
        || original.return_borrow.is_some()
    {
        return Err("Genesis guarded range requires ordinary scalar function signatures".into());
    }
    let [Stmt::If {
        cond,
        cond_range,
        yes,
        no,
    }] = original.body.as_slice()
    else {
        return Err("Genesis guarded range requires one root terminal if/else".into());
    };
    let (bound, upper) = guard(cond)?;
    if !original
        .params
        .iter()
        .any(|(t, n)| *t == Type::Int && n == bound)
    {
        return Err("Genesis guarded range bound must be immutable int parameter".into());
    }
    let [Stmt::Return(..)] = no.as_slice() else {
        return Err("Genesis guarded range requires explicit user fallback return".into());
    };
    let Some((Stmt::Return(_, ret_range), prefix)) = yes.split_last() else {
        return Err("Genesis guarded range true branch requires terminal scalar return".into());
    };
    let loop_sites = prefix
        .iter()
        .enumerate()
        .filter_map(|(i, s)| range_parts(s).map(|_| i))
        .collect::<Vec<_>>();
    let [loop_site] = loop_sites.as_slice() else {
        return Err("Genesis guarded range requires exactly one true-branch range".into());
    };
    for (i, s) in prefix.iter().enumerate() {
        if i == *loop_site {
            continue;
        }
        match s {
            Stmt::Let{ty,name,..} if scalar(ty)&&!original.params.iter().any(|(_,n)|n==name)=>{},
            Stmt::Assign{name,..} if name!=bound=>{},
            _=>return Err("Genesis guarded range prefix permits explicit scalar local bindings/assignments without parameter shadowing".into()),
        }
    }
    let parts = range_parts(&prefix[*loop_site]).ok_or("Genesis guarded range missing root")?;
    let [Stmt::Let {
        value: Expr::Int(0),
        ..
    }, Stmt::Let {
        value: Expr::Name(end, _),
        ..
    }, Stmt::While { .. }] = parts
    else {
        return Err("Genesis guarded range must be literal 0..bound parameter".into());
    };
    if end != bound {
        return Err("Genesis guarded range bound must be the guarded parameter".into());
    }
    let mut names = p
        .functions
        .iter()
        .map(|f| f.name.clone())
        .collect::<BTreeSet<_>>();
    for f in &p.functions {
        names.extend(f.params.iter().map(|(_, n)| n.clone()));
        reserve(&f.body, &mut names);
    }
    let mut helpers = Vec::new();
    let mut helper_names = Vec::new();
    for count in 0..=upper {
        let name = format!("dur_genesis_guarded_range_{fi}_{count}");
        if !names.insert(name.clone()) {
            return Err("Genesis guarded range generated helper collision".into());
        }
        let mut helper = original.clone();
        helper.name = name.clone();
        helper.body = yes.clone();
        let Stmt::Block(parts) = &mut helper.body[*loop_site] else {
            unreachable!()
        };
        let Stmt::Let { value, .. } = &mut parts[1] else {
            unreachable!()
        };
        *value = Expr::Int(count);
        // Existing literal range pass re-checks canonical cursor, assignment
        // body, exact count, zero-count restrictions and budgets independently.
        helper_names.push(name);
        helpers.push(helper);
    }
    let ret_call = |count: usize, range: TextRange| {
        Stmt::Return(
            Expr::Call(
                helper_names[count].clone(),
                original
                    .params
                    .iter()
                    .map(|(_, n)| Expr::Name(n.clone(), range))
                    .collect(),
                range,
            ),
            range,
        )
    };
    // Within the true arm, n is known to satisfy 0<=n<=K. After testing 0
    // through K-1 in order, the final else must be exactly K. Outside the
    // guard, only the user's original fallback runs. No saturation/clamping.
    let mut selected = ret_call(upper as usize, *ret_range);
    for i in (0..upper).rev() {
        selected = Stmt::If {
            cond: Expr::Binary(
                Binary::Eq,
                Box::new(Expr::Name(bound.to_owned(), *cond_range)),
                Box::new(Expr::Int(i)),
            ),
            cond_range: *cond_range,
            yes: vec![ret_call(i as usize, *ret_range)],
            no: vec![selected],
        };
    }
    p.functions[fi].body = vec![Stmt::If {
        cond: cond.clone(),
        cond_range: *cond_range,
        yes: vec![selected],
        no: no.clone(),
    }];
    p.functions.extend(helpers);
    Ok(())
}
