//! Bounded independent explicitly resolved pure static scalar traits in typed IR8.
//! Ordinary trait signature/effect/ownership checking precedes all erasure.
use super::ast::{self, Expr, Program, StaticType, Stmt, Type};
use std::collections::{BTreeMap, BTreeSet};

type R<T> = Result<T, String>;
const MAX_NAME: usize = 128;

fn scalar(kind: &StaticType) -> bool {
    matches!(
        kind,
        StaticType::SelfType | StaticType::Concrete(Type::Int | Type::Bool)
    )
}

fn rewrite_expr(
    expr: &mut Expr,
    names: &BTreeMap<String, String>,
    used: &mut BTreeSet<String>,
) -> R<()> {
    match expr {
        Expr::Int(_) | Expr::Bool(_) | Expr::Name(..) => Ok(()),
        Expr::Unary(_, value) => rewrite_expr(value, names, used),
        Expr::Binary(_, left, right) => {
            rewrite_expr(left, names, used)?;
            rewrite_expr(right, names, used)
        }
        Expr::Call(name, args, _) => {
            if let Some(resolved) = names.get(name) {
                used.insert(name.clone());
                *name = resolved.clone();
            } else if name.starts_with('@') {
                return Err("IR8 trait call requires an explicit declared scalar receiver".into());
            }
            for arg in args {
                rewrite_expr(arg, names, used)?;
            }
            Ok(())
        }
        _ => Err("IR8 trait profile permits only scalar expressions".into()),
    }
}

fn terminal(
    stmt: &mut Stmt,
    names: &BTreeMap<String, String>,
    used: &mut BTreeSet<String>,
) -> R<()> {
    match stmt {
        Stmt::Return(value, _) => rewrite_expr(value, names, used),
        Stmt::If { cond, yes, no, .. } => {
            let ([a], [b]) = (yes.as_mut_slice(), no.as_mut_slice()) else {
                return Err("IR8 trait profile requires terminal if/else".into());
            };
            rewrite_expr(cond, names, used)?;
            terminal(a, names, used)?;
            terminal(b, names, used)
        }
        _ => Err("IR8 trait profile requires terminal return or condition".into()),
    }
}

pub(super) fn lower(program: &mut Program) -> R<()> {
    // No method defaults, generic combinations, inheritance, associated items,
    // borrows, non-scalar implementations or inferred dispatch in this profile.
    if !(1..=4).contains(&program.traits.len())
        || !(1..=8).contains(&program.static_methods.len())
        || program.impls.is_empty()
        || program.impls.len() > 8
        || !program.trait_parents.is_empty()
        || !program.associated_types.is_empty()
        || !program.structs.is_empty()
        || !program.enums.is_empty()
        || !program.record_templates.is_empty()
        || !program.enum_templates.is_empty()
        || program.functions.iter().any(|f| {
            !f.type_params.is_empty()
                || !f.type_bounds.is_empty()
                || !f.bound_equalities.is_empty()
                || f.return_borrow.is_some()
                || f.has_concrete_projections
        })
    {
        return Err("IR8 supports up to four independent pure static scalar traits with one or two methods each, without generic or aggregate combinations".into());
    }
    let mut methods: BTreeMap<String, BTreeSet<&str>> = program
        .traits
        .iter()
        .map(|name| (name.clone(), BTreeSet::new()))
        .collect();
    if methods.len() != program.traits.len() {
        return Err("IR8 duplicate scalar trait declaration".into());
    }
    for sig in &program.static_methods {
        let set = methods.get_mut(&sig.trait_name).ok_or("IR8 undeclared static trait")?;
        if !sig.pure
            || sig.default_body.is_some()
            || !scalar(&sig.ret)
            || sig.params.is_empty()
            || sig.params.len() > 8
            || !matches!(sig.params[0].0, StaticType::SelfType)
            || sig.params.iter().any(|(t, _)| !scalar(t))
            || !set.insert(sig.method.as_str())
        {
            return Err("IR8 requires explicitly implemented pure static value methods".into());
        }
    }
    if methods.values().any(|set| !(1..=2).contains(&set.len())) {
        return Err("IR8 requires one or two pure static methods per trait".into());
    }
    let mut implemented = BTreeSet::new();
    let mut names = BTreeMap::new();
    let mut reserved = BTreeSet::new();
    reserved.extend(program.traits.iter().cloned());
    reserved.extend(program.functions.iter().map(|f| f.name.clone()));
    for f in &program.functions {
        reserved.extend(f.params.iter().map(|(_, n)| n.clone()));
        reserved.extend(f.body.iter().filter_map(|s| match s {
            Stmt::Let { name, .. } => Some(name.clone()),
            _ => None,
        }));
    }
    for imp in &program.impls {
        let tag = match imp.ty {
            Type::Int => "i64",
            Type::Bool => "bool",
            _ => return Err("IR8 trait implementations require Bool or i64".into()),
        };
        let actual: BTreeSet<_> = imp.methods.iter().map(String::as_str).collect();
        let expected = methods.get(&imp.trait_name).ok_or("IR8 undeclared implemented trait")?;
        implemented.insert(imp.trait_name.as_str());
        if &actual != expected
            || actual.len() != imp.methods.len()
            || !imp.associated_types.is_empty()
        {
            return Err(
                "IR8 requires the exact static method set in each scalar implementation".into(),
            );
        }
        for method in expected {
            let symbol = ast::method_symbol(&imp.trait_name, &imp.ty, method)
                .ok_or("IR8 invalid static symbol")?;
            let name = format!("__genesis_trait_{}_{tag}_{method}", imp.trait_name);
            if name.len() > MAX_NAME
                || !reserved.insert(name.clone())
                || super::check::name_ok(&name, true).is_err()
                || super::builtins::resolve(&name).is_some()
                || names.insert(symbol, name).is_some()
            {
                return Err("IR8 trait generated name collision or limit".into());
            }
        }
    }

    if implemented.len() != methods.len() {
        return Err("IR8 requires at least one concrete implementation per trait".into());
    }

    // Validate the unmodified original source before renaming any implementation
    // or call. Pure method effects and exact receiver/signature obligations are
    // checked by the real frontend, including dead functions/branches.
    super::check_program(program).map_err(|why| why.message)?;

    let mut used = BTreeSet::new();
    for f in &mut program.functions {
        if let Some(name) = names.get(&f.name) {
            f.name = name.clone();
            f.pure = true;
        }
        let Some((last, prefix)) = f.body.split_last_mut() else {
            return Err("IR8 trait profile needs terminal body".into());
        };
        for s in prefix {
            match s {
                Stmt::Let {
                    mutable: false,
                    value,
                    ..
                } => rewrite_expr(value, &names, &mut used)?,
                _ => return Err("IR8 trait profile permits immutable root bindings only".into()),
            }
        }
        terminal(last, &names, &mut used)?;
    }
    if names.keys().any(|symbol| !used.contains(symbol)) {
        return Err("IR8 trait implementations must be explicitly selected".into());
    }
    // Erase only the verified pure static metadata. The unchanged deterministic
    // frontend subsequently validates concrete signatures, calls, control and
    // all checked scalar operations before IR8 emission.
    program.traits.clear();
    program.static_methods.clear();
    program.impls.clear();
    Ok(())
}
