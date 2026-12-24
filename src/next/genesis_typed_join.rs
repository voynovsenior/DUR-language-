//! Bounded sequence of nonterminal scalar branches with shared continuations. IR8 cannot
//! bind within a terminal arm: use two ordinary scalar continuation helpers.
//! Only the selected helper executes; its local versioning preserves each
//! assignment/RHS/trap. The synthetic calls have ordinary IR8 fuel costs.
use super::ast::{Expr, Function, Program, Stmt, TextRange, Type};
use std::collections::BTreeSet;
type R<T> = Result<T, String>;
// Count all expanded decision nodes (including cloned continuations).
const MAX_JOINS: usize = 8;
const MAX_SEQUENCE: usize = 3;
const MAX_CAPTURES: usize = 16;
const MAX_ROOT_STATEMENTS: usize = 32;
const MAX_FUNCTIONS: usize = 128;
fn scalar(ty: &Type) -> bool {
    matches!(ty, Type::Int | Type::Bool)
}
fn join_sites(f: &Function) -> Vec<usize> {
    f.body
        .iter()
        .enumerate()
        .take(f.body.len().saturating_sub(1))
        .filter_map(|(i, s)| matches!(s, Stmt::If { .. }).then_some(i))
        .collect()
}
pub(super) fn has_join(program: &Program) -> bool {
    program.functions.iter().any(|f|join_sites(f).iter().any(|&i|matches!(&f.body[i],Stmt::If{yes,no,..} if yes.iter().chain(no).any(|s|matches!(s,Stmt::Assign{..})))))
}
struct Capture {
    kind: Type,
    name: String,
    mutable: bool,
    range: TextRange,
}
fn reserve(reserved: &mut BTreeSet<String>, name: String) -> R<String> {
    if !reserved.insert(name.clone())
        || super::check::name_ok(&name, false).is_err()
        || super::builtins::resolve(&name).is_some()
    {
        return Err("IR8 join generated name collision".into());
    }
    Ok(name)
}
fn simple_prefix(body: &[Stmt]) -> bool {
    body.len() <= MAX_ROOT_STATEMENTS
        && body
            .iter()
            .all(|s| matches!(s,Stmt::Let{ty,..} if scalar(ty)) || matches!(s, Stmt::Assign { .. }))
}
fn simple_continuation(body: &[Stmt]) -> bool {
    body.len() <= MAX_ROOT_STATEMENTS
        && body.iter().all(|s| {
            matches!(s, Stmt::Let{ty,..} if scalar(ty))
                || matches!(s, Stmt::Assign { .. } | Stmt::If { .. })
        })
}
pub(super) fn flatten(program: &mut Program) -> R<()> {
    // Reject inferred mutable declarations before original checking can
    // erase Auto. Check *all* original declarations, including dead paths.
    if program.functions.iter().any(|f| {
        !f.type_params.is_empty()
            || f.body
                .iter()
                .any(|s| matches!(s,Stmt::Let{mutable:true,ty,..} if !scalar(ty)))
    }) {
        return Err("IR8 join requires explicit mutable scalar types; no generic templates".into());
    }
    super::check_program(program).map_err(|why| why.message)?;
    if program
        .functions
        .iter()
        .any(|f| !scalar(&f.ret) || f.params.iter().any(|(t, _)| !scalar(t)))
    {
        return Err("IR8 join requires scalar function signatures".into());
    }
    let mut reserved: BTreeSet<_> = program.functions.iter().map(|f| f.name.clone()).collect();
    for f in &program.functions {
        reserved.extend(f.params.iter().map(|(_, n)| n.clone()));
        reserved.extend(f.body.iter().filter_map(|s| match s {
            Stmt::Let { name, .. } => Some(name.clone()),
            _ => None,
        }));
    }
    let original_count = program.functions.len();
    let mut count = 0;
    // Breadth-first worklist: original declarations retain their positions;
    // children are appended in deterministic true/false order. The first
    // join of a previously admitted program generates the exact same names
    // and bodies. Further joins in a selected continuation are transformed
    // only in their cloned helper, never executed speculatively.
    let mut f_index = 0;
    while f_index < program.functions.len() {
        let mut helpers = Vec::new();
        let f = &mut program.functions[f_index];
        let sites = join_sites(f);
        if sites.is_empty() {
            f_index += 1;
            continue;
        }
        if sites.len() > MAX_SEQUENCE {
            return Err(
                "IR8 at most three sequential nonterminal root joins per original function".into(),
            );
        }
        let at = sites[0];
        count += 1;
        if count > MAX_JOINS || original_count + count * 2 > MAX_FUNCTIONS {
            return Err("IR8 join expansion function limit".into());
        }
        let (prefix, rest) = f.body.split_at(at);
        let Some((branch, tail)) = rest.split_first() else {
            return Err("IR8 missing root join".into());
        };
        let Stmt::If {
            cond,
            cond_range,
            yes,
            no,
        } = branch
        else {
            return Err("IR8 invalid root join".into());
        };
        let Some((last, continuation)) = tail.split_last() else {
            return Err("IR8 join requires a common terminal continuation".into());
        };
        if !simple_prefix(prefix)
            || !simple_continuation(continuation)
            || !matches!(last, Stmt::Return(..) | Stmt::If { .. })
        {
            return Err(
                "IR8 join requires bounded scalar prefixes and terminal continuation".into(),
            );
        }
        if yes.len() > MAX_ROOT_STATEMENTS
            || no.len() > MAX_ROOT_STATEMENTS
            || yes.is_empty() && no.is_empty()
        {
            return Err("IR8 join arm statement limit or missing assignment".into());
        }
        let mut captures: Vec<Capture> = f
            .params
            .iter()
            .map(|(kind, name)| Capture {
                kind: kind.clone(),
                name: name.clone(),
                mutable: false,
                range: *cond_range,
            })
            .collect();
        let mut mutable = BTreeSet::new();
        for stmt in prefix {
            if let Stmt::Let {
                mutable: is_mut,
                ty,
                name,
                binding_range,
                ..
            } = stmt
            {
                if *is_mut {
                    mutable.insert(name.clone());
                }
                captures.push(Capture {
                    kind: ty.clone(),
                    name: name.clone(),
                    mutable: *is_mut,
                    range: *binding_range,
                });
            }
        }
        if captures.len() > MAX_CAPTURES {
            return Err("IR8 join capture limit exceeds 16 scalar slots".into());
        }
        for stmt in yes.iter().chain(no) {
            if !matches!(stmt,Stmt::Assign{name,..} if mutable.contains(name)) {
                return Err("IR8 join arms permit only assignments to initialized pre-join mutable scalar roots".into());
            }
        }
        let mut returns = Vec::new();
        for (arm_no, arm) in [yes, no].into_iter().enumerate() {
            let name = reserve(&mut reserved, format!("genesis_join_{f_index}_{arm_no}"))?;
            let mut params = Vec::with_capacity(captures.len());
            let mut body = Vec::new();
            let mut args = Vec::with_capacity(captures.len());
            for (i, capture) in captures.iter().enumerate() {
                // Immutable captures are ordinary parameters. Mutable captures
                // get a distinct parameter and a local initialized version.
                let param = if capture.mutable {
                    reserve(
                        &mut reserved,
                        format!("genesis_join_arg_{f_index}_{arm_no}_{i}"),
                    )?
                } else {
                    capture.name.clone()
                };
                params.push((capture.kind.clone(), param.clone()));
                args.push(Expr::Name(capture.name.clone(), capture.range));
                if capture.mutable {
                    body.push(Stmt::Let {
                        mutable: true,
                        ty: capture.kind.clone(),
                        name: capture.name.clone(),
                        value: Expr::Name(param, capture.range),
                        initializer_range: capture.range,
                        binding_range: capture.range,
                    });
                }
            }
            // Exactly one helper executes. Both syntactic continuations are
            // included in the subsequent admission and static cost checks.
            body.extend(arm.iter().cloned());
            body.extend(tail.iter().cloned());
            let mut helper = f.clone();
            helper.name = name.clone();
            helper.params = params;
            helper.body = body;
            helpers.push(helper);
            returns.push(Stmt::Return(
                Expr::Call(name, args, *cond_range),
                *cond_range,
            ));
        }
        let mut body = prefix.to_vec();
        body.push(Stmt::If {
            cond: cond.clone(),
            cond_range: *cond_range,
            yes: vec![returns.remove(0)],
            no: vec![returns.remove(0)],
        });
        f.body = body;
        program.functions.extend(helpers);
        f_index += 1;
    }
    Ok(())
}
