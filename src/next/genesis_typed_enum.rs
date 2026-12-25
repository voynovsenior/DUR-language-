//! Typed source-only lowering for a local closed enum. No
//! fabricated external tag values: only checked nominal constructors inhabit
//! the root, and it cannot escape the function or be passed as a scalar.
use super::ast::{AssignOp, Binary, Expr, Function, Program, Stmt, Type};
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
// Payload roots have exactly one known constructor, with runtime scalar
// payloads. We bind each argument in source order even if its pattern ignores
// it. Only the matching arm runs, and its bindings are replaced by fresh
// immutable scalar slots. Nominal values never reach the scalar ABI.
fn payload_root(
    f: &mut Function,
    kind: &str,
    variants: &[(String, Vec<Type>)],
    function_names: &BTreeSet<String>,
) -> R<()> {
    let [
        Stmt::Let {
            mutable: false,
            name: root,
            value: Expr::Variant(owner, selected, args),
            initializer_range,
            binding_range,
            ..
        },
        Stmt::Match {
            value: Expr::Name(scrutinee, _),
            arms,
        },
    ] = &f.body[..]
    else {
        return Err(
            "IR8 payload enum requires immutable constructor followed by terminal match".into(),
        );
    };
    if owner != kind || root != scrutinee {
        return Err("IR8 payload enum nominal root mismatch".into());
    }
    let (_, types) = variants
        .iter()
        .find(|(n, _)| n == selected)
        .ok_or("IR8 unknown payload constructor")?;
    if types.len() != args.len() {
        return Err("IR8 payload constructor arity".into());
    }
    // Require supported expressions even in dead arms. No builtin calls or
    // values of nominal type may disappear merely by selecting the arm.
    fn expr(e: &Expr, root: &str, functions: &BTreeSet<String>, outer: &BTreeSet<String>) -> bool {
        match e {
            Expr::Int(_) | Expr::Bool(_) => true,
            Expr::Name(n, _) => n != root && outer.contains(n),
            Expr::Call(n, a, _) => {
                functions.contains(n) && a.iter().all(|e| expr(e, root, functions, outer))
            }
            Expr::Unary(_, v) => expr(v, root, functions, outer),
            Expr::Binary(Binary::And | Binary::Or, _, _) => false,
            Expr::Binary(_, a, b) => {
                expr(a, root, functions, outer) && expr(b, root, functions, outer)
            }
            _ => false,
        }
    }
    fn substitute(e: &mut Expr, slots: &BTreeMap<String, String>) {
        match e {
            Expr::Name(n, _) => {
                if let Some(slot) = slots.get(n) {
                    *n = slot.clone();
                }
            }
            Expr::Call(_, a, _) => {
                for e in a {
                    substitute(e, slots);
                }
            }
            Expr::Unary(_, v) => substitute(v, slots),
            Expr::Binary(_, a, b) => {
                substitute(a, slots);
                substitute(b, slots);
            }
            _ => {}
        }
    }
    let params: BTreeSet<_> = f.params.iter().map(|(_, n)| n.clone()).collect();
    let mut reserved = params.clone();
    reserved.extend(function_names.iter().cloned());
    reserved.insert(root.clone());
    reserved.extend(arms.iter().flat_map(|a| a.bindings.iter().cloned()));
    let mut body = Vec::new();
    let mut names = Vec::new();
    for (i, (ty, e)) in types.iter().zip(args).enumerate() {
        if !expr(e, root, function_names, &params) {
            return Err("IR8 payload initializer must be a scalar expression".into());
        }
        let name = format!("genesis_enum_payload_{i}");
        if !reserved.insert(name.clone())
            || super::builtins::resolve(&name).is_some()
            || super::check::name_ok(&name, false).is_err()
        {
            return Err("IR8 payload generated local collision".into());
        }
        names.push(name.clone());
        body.push(Stmt::Let {
            mutable: false,
            ty: ty.clone(),
            name,
            value: e.clone(),
            initializer_range: *initializer_range,
            binding_range: *binding_range,
        });
    }
    let mut used = BTreeSet::new();
    let mut chosen = None;
    let mut wildcard = false;
    for (index, a) in arms.iter().enumerate() {
        let is_selected = if a.wildcard() {
            if index + 1 != arms.len() {
                return Err("IR8 payload wildcard must be final".into());
            }
            wildcard = true;
            chosen.is_none()
        } else {
            let (_, types) = variants
                .iter()
                .find(|(n, _)| n == &a.variant)
                .ok_or("IR8 unknown payload match arm")?;
            if a.enum_name != kind || !used.insert(&a.variant) || types.len() != a.bindings.len() {
                return Err("IR8 payload invalid match arm".into());
            }
            &a.variant == selected
        };
        let mut visible = params.clone();
        let mut slots = BTreeMap::new();
        for (i, n) in a.bindings.iter().enumerate() {
            if n == "_" {
                continue;
            }
            if n == root || !visible.insert(n.clone()) {
                return Err("IR8 payload pattern must not shadow parameters or root".into());
            }
            if is_selected {
                slots.insert(
                    n.clone(),
                    names.get(i).ok_or("IR8 payload binding index")?.clone(),
                );
            }
        }
        let [Stmt::Return(e, range)] = &a.body[..] else {
            return Err("IR8 payload arm requires one scalar return".into());
        };
        // A dead arm is erased before IR8's graph validator. Do not allow
        // a call edge there to evade the conservative recursion/budget gate.
        // Selected-arm calls remain ordinary IR8 calls and are checked there.
        let empty = BTreeSet::new();
        let allowed_calls = if is_selected { function_names } else { &empty };
        if !expr(e, root, allowed_calls, &visible) {
            return Err("IR8 payload arm requires a supported scalar expression".into());
        }
        if is_selected {
            let mut e = e.clone();
            substitute(&mut e, &slots);
            chosen = Some(Stmt::Return(e, *range));
        }
    }
    if !wildcard && used.len() != variants.len() {
        return Err("IR8 payload match is nonexhaustive".into());
    }
    body.push(chosen.ok_or("IR8 payload match missing selected constructor")?);
    f.body = body;
    Ok(())
}
// A single selecting if can replace an initialized mutable nominal root.
// Typed private slots hold each variant's scalar payload; slots for inactive
// variants are never observed. The ordinary scalar join pass preserves ordered
// initializer/assignment evaluation, laziness, and the conservative call graph.
fn dynamic_payload_root(
    f: &mut Function,
    kind: &str,
    variants: &[(String, Vec<Type>)],
    functions: &BTreeSet<String>,
) -> R<()> {
    let [
        Stmt::Let {
            mutable: true,
            name: root,
            value: initial,
            initializer_range,
            binding_range,
            ..
        },
        Stmt::If {
            cond,
            cond_range,
            yes,
            no,
        },
        Stmt::Match {
            value: Expr::Name(scrutinee, range),
            arms,
        },
    ] = f.body.as_slice()
    else {
        return Err("IR8 dynamic payload enum requires mutable constructor, one selecting if, terminal match".into());
    };
    if scrutinee != root || variants.iter().map(|(_, t)| t.len()).sum::<usize>() > 8 {
        return Err("IR8 dynamic payload enum root mismatch or slot limit (8)".into());
    }
    let params: BTreeSet<_> = f.params.iter().map(|(_, n)| n.clone()).collect();
    let mut reserved = params.clone();
    reserved.extend(functions.iter().cloned());
    reserved.insert(root.clone());
    reserved.extend(arms.iter().flat_map(|a| a.bindings.iter().cloned()));
    fn expr(e: &Expr, visible: &BTreeSet<String>, functions: &BTreeSet<String>) -> bool {
        match e {
            Expr::Int(_) | Expr::Bool(_) => true,
            Expr::Name(n, _) => visible.contains(n),
            Expr::Call(n, a, _) => {
                functions.contains(n) && a.iter().all(|e| expr(e, visible, functions))
            }
            Expr::Unary(_, v) => expr(v, visible, functions),
            Expr::Binary(Binary::And | Binary::Or, _, _) => false,
            Expr::Binary(_, x, y) => expr(x, visible, functions) && expr(y, visible, functions),
            _ => false,
        }
    }
    fn substitute(e: &mut Expr, slots: &BTreeMap<String, String>) {
        match e {
            Expr::Name(n, _) => {
                if let Some(slot) = slots.get(n) {
                    *n = slot.clone();
                }
            }
            Expr::Call(_, args, _) => {
                for a in args {
                    substitute(a, slots);
                }
            }
            Expr::Unary(_, v) => substitute(v, slots),
            Expr::Binary(_, x, y) => {
                substitute(x, slots);
                substitute(y, slots);
            }
            _ => {}
        }
    }
    let constructor = |e: &Expr| -> R<(usize, Vec<Expr>)> {
        let Expr::Variant(owner, name, args) = e else {
            return Err("IR8 dynamic payload requires explicit constructor".into());
        };
        let v = variants
            .iter()
            .position(|(n, _)| n == name)
            .ok_or("IR8 dynamic payload unknown variant")?;
        if owner != kind
            || variants[v].1.len() != args.len()
            || !args.iter().all(|a| expr(a, &params, functions))
        {
            return Err(
                "IR8 dynamic payload constructor has unsupported type or expression".into(),
            );
        }
        Ok((v, args.clone()))
    };
    if !expr(cond, &params, functions) {
        return Err("IR8 dynamic payload condition must be scalar".into());
    }
    let (initial_tag, initial_args) = constructor(initial)?;
    let mut body = Vec::new();
    let mut names = Vec::new();
    for (v, (_, types)) in variants.iter().enumerate() {
        let mut slots = Vec::new();
        for (i, ty) in types.iter().enumerate() {
            let name = format!("genesis_enum_dynamic_{v}_{i}");
            if !reserved.insert(name.clone())
                || super::builtins::resolve(&name).is_some()
                || super::check::name_ok(&name, false).is_err()
            {
                return Err("IR8 dynamic payload generated local collision".into());
            }
            let value = if v == initial_tag {
                initial_args[i].clone()
            } else if *ty == Type::Int {
                Expr::Int(0)
            } else {
                Expr::Bool(false)
            };
            body.push(Stmt::Let {
                mutable: true,
                ty: ty.clone(),
                name: name.clone(),
                value,
                initializer_range: *initializer_range,
                binding_range: *binding_range,
            });
            slots.push(name);
        }
        names.push(slots);
    }
    body.push(Stmt::Let {
        mutable: true,
        ty: Type::Int,
        name: root.clone(),
        value: Expr::Int(initial_tag as i64),
        initializer_range: *initializer_range,
        binding_range: *binding_range,
    });
    let arm = |stmts: &[Stmt]| -> R<Vec<Stmt>> {
        let [
            Stmt::Assign {
                name,
                range,
                op: AssignOp::Set,
                value,
            },
        ] = stmts
        else {
            return Err(
                "IR8 dynamic payload branch requires exactly one constructor assignment".into(),
            );
        };
        if name != root {
            return Err("IR8 dynamic payload assignment root mismatch".into());
        }
        let (tag, args) = constructor(value)?;
        let mut out: Vec<_> = names[tag]
            .iter()
            .zip(args)
            .map(|(name, value)| Stmt::Assign {
                name: name.clone(),
                range: *range,
                op: AssignOp::Set,
                value,
            })
            .collect();
        out.push(Stmt::Assign {
            name: root.clone(),
            range: *range,
            op: AssignOp::Set,
            value: Expr::Int(tag as i64),
        });
        Ok(out)
    };
    body.push(Stmt::If {
        cond: cond.clone(),
        cond_range: *cond_range,
        yes: arm(yes)?,
        no: arm(no)?,
    });
    let mut used = BTreeSet::new();
    let mut wildcard = false;
    let mut terminal = Vec::new();
    for (index, a) in arms.iter().enumerate() {
        let tag = if a.wildcard() {
            if index + 1 != arms.len() || !a.bindings.is_empty() {
                return Err("IR8 dynamic payload wildcard must be final".into());
            }
            wildcard = true;
            None
        } else {
            let tag = variants
                .iter()
                .position(|(n, _)| n == &a.variant)
                .ok_or("IR8 dynamic payload unknown match variant")?;
            if a.enum_name != kind || !used.insert(tag) || variants[tag].1.len() != a.bindings.len()
            {
                return Err("IR8 dynamic payload invalid match pattern".into());
            }
            Some(tag)
        };
        let mut visible = params.clone();
        let mut slots = BTreeMap::new();
        if let Some(tag) = tag {
            for (i, n) in a.bindings.iter().enumerate() {
                if n == "_" {
                    continue;
                }
                if n == root || !visible.insert(n.clone()) {
                    return Err("IR8 dynamic payload binding shadow".into());
                }
                slots.insert(n.clone(), names[tag][i].clone());
            }
        }
        let [Stmt::Return(e, ret_range)] = a.body.as_slice() else {
            return Err("IR8 dynamic payload match arms require one scalar return".into());
        };
        if !expr(e, &visible, functions) {
            return Err("IR8 dynamic payload unsupported arm expression".into());
        }
        let mut e = e.clone();
        substitute(&mut e, &slots);
        terminal.push((tag, Stmt::Return(e, *ret_range)));
    }
    if !wildcard && used.len() != variants.len() {
        return Err("IR8 dynamic payload match nonexhaustive".into());
    }
    let mut tail = None;
    for (tag, ret) in terminal.into_iter().rev() {
        tail = Some(match tail {
            None => ret,
            Some(other) => Stmt::If {
                cond: Expr::Binary(
                    Binary::Eq,
                    Box::new(Expr::Name(root.clone(), *range)),
                    Box::new(Expr::Int(
                        tag.ok_or("IR8 dynamic payload wildcard order")? as i64
                    )),
                ),
                cond_range: *range,
                yes: vec![ret],
                no: vec![other],
            },
        });
    }
    body.push(tail.ok_or("IR8 dynamic payload empty match")?);
    f.body = body;
    Ok(())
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
            "IR8 enum profile requires concrete local scalar-payload enums and scalar function boundaries"
                .into(),
        );
    }
    let mut layouts = BTreeMap::new();
    for def in &p.enums {
        if !def.type_params.is_empty()
            || def.has_concrete_projections
            || !(2..=8).contains(&def.variants.len())
            || def
                .variants
                .iter()
                .any(|(_, t)| t.len() > 4 || t.iter().any(|ty| !scalar(ty)))
        {
            return Err(
                "IR8 enum profile requires 2..8 concrete variants with at most 4 int/bool payloads"
                    .into(),
            );
        }
        layouts.insert(
            def.name.clone(),
            def.variants
                .iter()
                .map(|(n, _)| n.clone())
                .collect::<Vec<_>>(),
        );
    }
    let payloads: BTreeMap<_, _> = p
        .enums
        .iter()
        .filter(|d| d.variants.iter().any(|(_, t)| !t.is_empty()))
        .map(|d| (d.name.clone(), d.variants.clone()))
        .collect();
    let functions = p.functions.iter().map(|f| f.name.clone()).collect();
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
        if let Some(Stmt::Let {
            ty: Type::Named(kind),
            ..
        }) = f.body.first()
        {
            if let Some(variants) = payloads.get(kind) {
                let kind = kind.clone();
                if matches!(f.body.first(), Some(Stmt::Let { mutable: true, .. }))
                    && f.body.len() == 3
                {
                    dynamic_payload_root(f, &kind, variants, &functions)?;
                } else {
                    payload_root(f, &kind, variants, &functions)?;
                }
                used.insert(kind);
                continue;
            }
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
                    [
                        Stmt::Assign {
                            name,
                            op: AssignOp::Set,
                            value,
                            ..
                        },
                    ] if name == root => *value = tag(value, &kind, variants)?,
                    _ => {
                        return Err(
                            "IR8 enum selection needs one explicit constructor assignment per arm"
                                .into(),
                        );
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

/// The ordinary frontend already has Option/Result. Genesis IR8 now admits a
/// bounded local subset via the same checked nominal payload flattening used
/// above. No standard sum representation crosses the scalar function ABI.
fn standard(ty: &Type) -> bool {
    matches!(ty, Type::Option(_) | Type::Result(..))
}
fn standard_root(stmt: &Stmt) -> bool {
    matches!(stmt, Stmt::Let {ty,..} if standard(ty))
}
fn contains_standard(stmt: &Stmt) -> bool {
    if standard_root(stmt) {
        return true;
    }
    match stmt {
        Stmt::If { yes, no, .. } => yes.iter().chain(no).any(contains_standard),
        Stmt::Block(body) | Stmt::While { body, .. } | Stmt::Loop(body) => {
            body.iter().any(contains_standard)
        }
        Stmt::Match { arms, .. } => arms.iter().any(|a| a.body.iter().any(contains_standard)),
        _ => false,
    }
}
fn std_constructor(value: &mut Expr, expected: &Type, kind: &str) -> R<()> {
    let Expr::StdVariant(actual, tag, args) = value else {
        return Err(
            "Genesis standard sum requires explicit matching Option/Result constructor".into(),
        );
    };
    if actual != expected {
        return Err("Genesis standard sum constructor type mismatch".into());
    }
    *value = Expr::Variant(kind.to_owned(), tag.clone(), std::mem::take(args));
    Ok(())
}
pub(super) fn flatten_standard(p: &mut Program) -> R<()> {
    if !p
        .functions
        .iter()
        .any(|f| f.body.iter().any(contains_standard))
    {
        return Ok(());
    }
    // Validate the unmodified standard types and every arm, even if a known
    // constructor will eliminate the arm in the scalar representation.
    super::check_program(&mut p.clone()).map_err(|e| e.message)?;
    if !p.enums.is_empty()
        || !p.structs.is_empty()
        || !p.record_templates.is_empty()
        || !p.enum_templates.is_empty()
        || !p.traits.is_empty()
        || !p.impls.is_empty()
        || p.functions.iter().any(|f| {
            !f.type_params.is_empty() || !scalar(&f.ret) || f.params.iter().any(|(t, _)| !scalar(t))
        })
    {
        return Err("Genesis standard sum profile requires scalar function boundaries and no mixed nominal declarations".into());
    }
    let functions = p
        .functions
        .iter()
        .map(|f| f.name.clone())
        .collect::<BTreeSet<_>>();
    let mut count = 0;
    for f in &mut p.functions {
        if !f.body.iter().any(contains_standard) {
            continue;
        }
        count += 1;
        if count > 8 {
            return Err("Genesis standard sum root limit exceeds 8".into());
        }
        let Some((first, rest)) = f.body.split_first_mut() else {
            unreachable!()
        };
        if !standard_root(first) || rest.iter().any(contains_standard) {
            return Err(
                "Genesis standard sum requires one explicit first root per function".into(),
            );
        }
        let Stmt::Let {
            ty,
            name,
            mutable,
            value,
            ..
        } = first
        else {
            unreachable!()
        };
        let Some((kind, cases)) = ty.standard_cases() else {
            return Err("Genesis standard sum type unsupported".into());
        };
        if cases
            .iter()
            .any(|(_, payload)| payload.iter().any(|ty| !scalar(ty)))
        {
            return Err("Genesis standard sum payload must be concrete Bool/i64".into());
        }
        let layouts = cases
            .iter()
            .map(|(tag, payload)| (tag.to_string(), payload.to_vec()))
            .collect::<Vec<_>>();
        let expected = ty.clone();
        std_constructor(value, &expected, kind)?;
        let dynamic = *mutable;
        if dynamic {
            let [Stmt::If { yes, no, .. }, Stmt::Match {
                value: Expr::Name(scrutinee, _),
                ..
            }] = rest
            else {
                return Err("Genesis standard sum mutable root requires one selecting if and terminal match".into());
            };
            if scrutinee != name {
                return Err("Genesis standard sum scrutinee must be its initialized root".into());
            }
            for body in [yes, no] {
                let [Stmt::Assign {
                    name: target,
                    op: AssignOp::Set,
                    value,
                    ..
                }] = body.as_mut_slice()
                else {
                    return Err(
                        "Genesis standard sum selecting branch requires one assignment".into(),
                    );
                };
                if target != name {
                    return Err("Genesis standard sum selecting branch target mismatch".into());
                }
                std_constructor(value, &expected, kind)?;
            }
        } else if !matches!(rest,[Stmt::Match{value:Expr::Name(scrutinee,_),..}] if scrutinee==name)
        {
            return Err(
                "Genesis standard sum immutable root requires terminal match on its named root"
                    .into(),
            );
        }
        // Both existing lowering paths independently recheck constructor and
        // pattern identities, all payload expressions and selected arm shape.
        if dynamic {
            dynamic_payload_root(f, kind, &layouts, &functions)?;
        } else {
            payload_root(f, kind, &layouts, &functions)?;
        }
    }
    Ok(())
}
