//! Bounded direct local scalar loans, lexical scopes and explicit shared reborrows after original CFG ownership validation.
//! No references cross the IR8 scalar ABI; aliases disappear only after
//! original source type/loan checking. Reads/writes target the exact owner.
use super::ast::{AssignOp, Expr, Program, ScalarPlace, Stmt, Type};
use std::collections::{BTreeMap, BTreeSet};
type R<T> = Result<T, String>;
const MAX_FN_LOANS: usize = 16;
const MAX_MODULE_LOANS: usize = 32;
const MAX_SHARED_REBORROW_DEPTH: usize = 4;
fn scalar(ty: &Type) -> bool {
    matches!(ty, Type::Int | Type::Bool)
}
fn plain_block(stmt: &Stmt) -> bool {
    matches!(stmt,Stmt::Block(items) if !matches!(items.first(),Some(Stmt::Let{name,..}) if name.starts_with("@range:")||name.starts_with("@match:")))
}
fn loan_count(body: &[Stmt]) -> usize {
    body.iter()
        .map(|s| {
            if direct_ref(s) {
                1
            } else if let Stmt::Block(nested) = s {
                if plain_block(s) {
                    loan_count(nested)
                } else {
                    0
                }
            } else if let Stmt::If { yes, no, .. } = s {
                loan_count(yes) + loan_count(no)
            } else {
                0
            }
        })
        .sum()
}
fn direct_ref(stmt: &Stmt) -> bool {
    matches!(
        stmt,
        Stmt::Let {
            ty: Type::ScalarRef(..),
            ..
        }
    )
}
#[derive(Clone, Debug)]
struct Owner {
    kind: ScalarPlace,
    mutable: bool,
}
#[derive(Clone, Debug)]
struct Loan {
    owner: String,
    exclusive: bool,
    depth: usize,
}
type Owners = BTreeMap<String, Owner>;
type Loans = BTreeMap<String, Loan>;
fn expression(expr: &mut Expr, owners: &Owners, loans: &Loans) -> R<()> {
    match expr {
        Expr::Int(_) | Expr::Bool(_) => Ok(()),
        Expr::Name(name, _) => {
            if loans.contains_key(name) {
                return Err(
                    "Genesis local loan cannot be used as an escaping reference value".into(),
                );
            }
            if !owners.contains_key(name) {
                return Err("Genesis local loan scalar value must be an initialized root".into());
            }
            Ok(())
        }
        Expr::Deref(name, range) => {
            let loan = loans
                .get(name)
                .ok_or("Genesis local loan dereference requires admitted local loan")?;
            *expr = Expr::Name(loan.owner.clone(), *range);
            Ok(())
        }
        Expr::Unary(_, value) => expression(value, owners, loans),
        Expr::Binary(_, a, b) => {
            expression(a, owners, loans)?;
            expression(b, owners, loans)
        }
        Expr::Call(_, args, _) => {
            for arg in args {
                expression(arg, owners, loans)?;
            }
            Ok(())
        }
        _ => Err(
            "Genesis local loan only supports scalar value expressions and direct dereference"
                .into(),
        ),
    }
}
fn terminal(stmt: &mut Stmt, owners: &Owners, loans: &Loans) -> R<()> {
    match stmt {
        Stmt::Return(value, _) => expression(value, owners, loans),
        Stmt::If { cond, yes, no, .. } => {
            expression(cond, owners, loans)?;
            let ([a], [b]) = (yes.as_mut_slice(), no.as_mut_slice()) else {
                return Err("Genesis local loan terminal branches must be single terminals".into());
            };
            terminal(a, owners, loans)?;
            terminal(b, owners, loans)
        }
        _ => Err("Genesis local loan requires terminal return or condition".into()),
    }
}
fn fresh(name: &str, owners: &Owners, loans: &Loans) -> R<()> {
    if owners.contains_key(name) || loans.contains_key(name) {
        return Err("Genesis local loan duplicate or shadowed root binding".into());
    }
    Ok(())
}
// Preserve lexical binding identities before erasing aliases. Rename only
// declarations shadowing an active outer binding, so previously admitted
// source keeps its exact lowering and wire. Original ownership validation
// has already checked each declaration, initializer and access.
fn rename_shadow_expression(expr: &mut Expr, bindings: &BTreeMap<String, String>) {
    match expr {
        Expr::Name(name, _) | Expr::Borrow(name, _) | Expr::BorrowMut(name, _)
        | Expr::Deref(name, _) => {
            if let Some(mapped) = bindings.get(name) {
                *name = mapped.clone();
            }
        }
        Expr::Unary(_, value) => rename_shadow_expression(value, bindings),
        Expr::Binary(_, a, b) => {
            rename_shadow_expression(a, bindings);
            rename_shadow_expression(b, bindings);
        }
        Expr::Call(_, args, _) => {
            for arg in args {
                rename_shadow_expression(arg, bindings);
            }
        }
        // Unsupported expressions are refused by loan lowering; never
        // interpret an unrecognized reference or aggregate as scalar.
        _ => {}
    }
}

fn rename_shadow_bindings(
    body: &mut [Stmt],
    bindings: &mut BTreeMap<String, String>,
    reserved: &mut BTreeSet<String>,
    serial: &mut usize,
    depth: usize,
) -> R<()> {
    for stmt in body {
        match stmt {
            Stmt::Let { name, value, .. } => {
                // Initializer resolves in the preceding lexical scope.
                rename_shadow_expression(value, bindings);
                let original = name.clone();
                if depth > 0 && bindings.contains_key(&original) {
                    loop {
                        let candidate = format!("genesis_loan_shadow_{}", *serial);
                        *serial += 1;
                        if reserved.contains(&candidate) {
                            continue;
                        }
                        *name = reserve_generated(reserved, candidate)?;
                        break;
                    }
                }
                bindings.insert(original, name.clone());
            }
            Stmt::Assign { name, value, .. } | Stmt::AssignDeref { name, value, .. } => {
                if let Some(mapped) = bindings.get(name) {
                    *name = mapped.clone();
                }
                rename_shadow_expression(value, bindings);
            }
            Stmt::Return(value, _) => rename_shadow_expression(value, bindings),
            Stmt::Block(nested) => {
                rename_shadow_bindings(nested, &mut bindings.clone(), reserved, serial, depth + 1)?;
            }
            Stmt::If { cond, yes, no, .. } => {
                rename_shadow_expression(cond, bindings);
                rename_shadow_bindings(yes, &mut bindings.clone(), reserved, serial, depth + 1)?;
                rename_shadow_bindings(no, &mut bindings.clone(), reserved, serial, depth + 1)?;
            }
            // Loops, matches, and other statements stay outside this profile.
            _ => {}
        }
    }
    Ok(())
}

/// Admit one nonterminal root if whose branches contain local loans.
/// The common scalar tail is cloned into the two selected helpers, but the
/// original arm remains a lexical block so its local names/loans end before
/// the continuation. The original source ownership check must precede this.
fn promote_branch_continuation(body: &mut Vec<Stmt>) -> R<()> {
    let sites: Vec<_> = body.iter().enumerate().take(body.len().saturating_sub(1))
        .filter_map(|(i, stmt)| match stmt {
            Stmt::If { yes, no, .. } if loan_count(yes)+loan_count(no)>0 => Some(i),
            _=>None,
        }).collect();
    if sites.is_empty() { return Ok(()); }
    if sites.len()!=1 {
        return Err("Genesis branch loan permits one nonterminal root loan branch".into());
    }
    let at=sites[0];
    let (prefix, rest)=body.split_at(at);
    let Some((branch, tail))=rest.split_first() else { return Err("Genesis missing branch continuation".into()); };
    let Stmt::If{yes,no,..}=branch else { return Err("Genesis missing loan branch".into()); };
    if prefix.len()>32 || tail.is_empty() || tail.len()>16 || yes.len()>16 || no.len()>16 || loan_count(tail)!=0 {
        return Err("Genesis branch loan continuation limits: branch arms <=16 statements, scalar loan-free tail <=16".into());
    }
    // A branch-created binding must not be visible in the shared tail.
    // The branch scope is explicit even when the arm was empty. Existing
    // scalar scope lowering will rename its local values after loan erasure.
    let mut branch=branch.clone();
    let Stmt::If {yes,no,..}=&mut branch else { unreachable!() };
    for arm in [yes,no] {
        let local=std::mem::take(arm);
        if !local.is_empty() { arm.push(Stmt::Block(local)); }
        arm.extend_from_slice(tail);
    }
    let mut promoted=prefix.to_vec();
    promoted.push(branch);
    *body=promoted;
    Ok(())
}

pub(super) fn flatten(p: &mut Program) -> R<()> {
    if !p.functions.iter().any(|f| loan_count(&f.body) > 0) {
        return Ok(());
    }
    // The existing ordinary checker performs original lexical/type checking
    // and CFG loan conflict/lifetime analysis (DUR-O diagnostics). Do not
    // erase aliases, loan creation, or original reads/writes before this.
    let mut original = p.clone();
    // Plain typed source has no linked filename. The checker already owns
    // byte ranges; keep them in the human diagnostic under a truthful source
    // placeholder rather than dropping the paired loan/access locations.
    for f in &mut original.functions {
        if f.source_file.is_none() {
            f.source_file = Some("<source>".into());
        }
    }
    super::check_program(&mut original).map_err(|why| why.human())?;
    let mut total = 0;
    let mut helpers = Vec::new();
    let mut reserved: BTreeSet<_> = p.functions.iter().map(|f| f.name.clone()).collect();
    for f in &p.functions {
        reserved.extend(f.params.iter().map(|(_, n)| n.clone()));
        reserve_bindings(&f.body, &mut reserved);
    }
    let original_count = p.functions.len();
    for (index, f) in p.functions.iter_mut().enumerate() {
        if loan_count(&f.body) == 0 {
            continue;
        }
        if !f.type_params.is_empty()
            || f.return_borrow.is_some()
            || !scalar(&f.ret)
            || f.params.iter().any(|(t, _)| !scalar(t))
        {
            return Err("Genesis local loan requires ordinary scalar function signatures without reference ABI".into());
        }
        let count = loan_count(&f.body);
        total += count;
        if count > MAX_FN_LOANS || total > MAX_MODULE_LOANS {
            return Err("Genesis local loan limit exceeds 16 per function or 32 per module".into());
        }
        let mut owners = Owners::new();
        let mut loans = Loans::new();
        for (ty, name) in &f.params {
            owners.insert(
                name.clone(),
                Owner {
                    kind: ScalarPlace::from_type(ty).ok_or("invalid scalar parameter")?,
                    mutable: false,
                },
            );
        }
        let mut bindings = f.params.iter().map(|(_, n)| (n.clone(), n.clone())).collect();
        rename_shadow_bindings(&mut f.body, &mut bindings, &mut reserved, &mut 0, 0)?;
        promote_branch_continuation(&mut f.body)?;
        // A final root if with an arm-local loan admits helper lowering.
        // Previously admitted scalar/loan terminal trees retain exact wire.
        if matches!(f.body.last(),Some(Stmt::If{yes,no,..}) if loan_count(yes)+loan_count(no)>0) {
            if helpers.len() >= 8 || original_count + helpers.len() + 2 > 128 {
                return Err("Genesis branch loan helper limit".into());
            }
            let mut last = f.body.pop().expect("checked terminal");
            let mut body = sequence(&mut f.body, &mut owners, &mut loans, 0, false)?;
            let Stmt::If {
                cond,
                cond_range,
                yes,
                no,
            } = &mut last
            else {
                unreachable!()
            };
            expression(cond, &owners, &loans)?;
            if owners.len() > 16 {
                return Err("Genesis branch loan capture limit exceeds 16".into());
            }
            let template = f.clone();
            for (arm_no, arm) in [yes, no].into_iter().enumerate() {
                if arm.is_empty() || arm.len() > 32 {
                    return Err("Genesis branch loan arm limit 1..32".into());
                }
                let name =
                    reserve_generated(&mut reserved, format!("genesis_loan_arm_{index}_{arm_no}"))?;
                let mut helper = template.clone();
                helper.name = name.clone();
                helper.params.clear();
                helper.body.clear();
                let mut args = Vec::new();
                for (i, (owner, o)) in owners.iter().enumerate() {
                    let ty = match o.kind {
                        ScalarPlace::Int => Type::Int,
                        ScalarPlace::Bool => Type::Bool,
                        _ => return Err("invalid branch loan scalar capture".into()),
                    };
                    let param = if o.mutable {
                        reserve_generated(
                            &mut reserved,
                            format!("genesis_loan_arg_{index}_{arm_no}_{i}"),
                        )?
                    } else {
                        owner.clone()
                    };
                    helper.params.push((ty.clone(), param.clone()));
                    args.push(Expr::Name(owner.clone(), *cond_range));
                    if o.mutable {
                        helper.body.push(Stmt::Let {
                            mutable: true,
                            ty,
                            name: owner.clone(),
                            value: Expr::Name(param, *cond_range),
                            binding_range: *cond_range,
                            initializer_range: *cond_range,
                        });
                    }
                }
                let mut arm_owners = owners.clone();
                let mut arm_loans = loans.clone();
                helper
                    .body
                    .extend(sequence(arm, &mut arm_owners, &mut arm_loans, 0, true)?);
                helpers.push(helper);
                *arm = vec![Stmt::Return(
                    Expr::Call(name, args, *cond_range),
                    *cond_range,
                )];
            }
            body.push(last);
            f.body = body;
        } else {
            f.body = sequence(&mut f.body, &mut owners, &mut loans, 0, true)?;
        }
    }
    p.functions.extend(helpers);
    Ok(())
}
fn reserve_bindings(body: &[Stmt], reserved: &mut BTreeSet<String>) {
    for s in body {
        match s {
            Stmt::Let { name, .. } => {
                reserved.insert(name.clone());
            }
            Stmt::Block(nested) | Stmt::While { body: nested, .. } | Stmt::Loop(nested) => {
                reserve_bindings(nested, reserved)
            }
            Stmt::If { yes, no, .. } => {
                reserve_bindings(yes, reserved);
                reserve_bindings(no, reserved);
            }
            Stmt::Match { arms, .. } => {
                for arm in arms {
                    reserved.extend(arm.bindings.iter().cloned());
                    reserve_bindings(&arm.body, reserved);
                }
            }
            _ => {}
        }
    }
}
fn reserve_generated(reserved: &mut BTreeSet<String>, name: String) -> R<String> {
    if !reserved.insert(name.clone())
        || super::check::name_ok(&name, false).is_err()
        || super::builtins::resolve(&name).is_some()
    {
        return Err("Genesis branch loan generated name collision".into());
    }
    Ok(name)
}
fn sequence(
    input: &mut [Stmt],
    owners: &mut Owners,
    loans: &mut Loans,
    depth: usize,
    needs_terminal: bool,
) -> R<Vec<Stmt>> {
    if depth > 4 {
        return Err("Genesis local loan lexical scope depth exceeds 4".into());
    }
    if needs_terminal && input.is_empty() {
        return Err("Genesis local loan requires terminal continuation".into());
    }
    let mut body = Vec::new();
    let len = input.len();
    for (i, stmt) in input.iter_mut().enumerate() {
        let last = needs_terminal && i + 1 == len;
        if plain_block(stmt) {
            let Stmt::Block(nested) = stmt else {
                unreachable!()
            };
            let mut nested_owners = owners.clone();
            let mut nested_loans = loans.clone();
            let nested_body = sequence(
                nested,
                &mut nested_owners,
                &mut nested_loans,
                depth + 1,
                last,
            )?;
            body.push(Stmt::Block(nested_body));
            continue;
        }
        if last {
            terminal(stmt, owners, loans)?;
            body.push(stmt.clone());
            continue;
        }
        match stmt {
                Stmt::Let{mutable,ty:Type::ScalarRef(kind,exclusive),name,value,..}=>{
                    fresh(name,owners,loans)?;
                    if *mutable||!matches!(kind,ScalarPlace::Int|ScalarPlace::Bool){return Err("Genesis local loan requires unrebindable explicit Bool/i64 reference".into());}
                    let owner_name=match value {
                        Expr::Borrow(owner,_) if !*exclusive=>owner,
                        Expr::BorrowMut(owner,_) if *exclusive=>owner,
                        _=>return Err("Genesis local loan requires explicit matching ref or mut ref initializer".into()),
                    };
                    // Shared reborrows preserve the parent's exact owner.
                    // The original CFG verifier has already checked ancestor
                    // exclusivity and live-child conflicts before this erasure.
                    // Never treat a reference-producing call, implicit alias
                    // copy, or an exclusive reborrow as a supported source.
                    let (root,depth)=if let Some(parent)=loans.get(owner_name) {
                        if *exclusive {return Err("Genesis local loan does not support exclusive reborrow".into());}
                        let depth=parent.depth+1;
                        if depth>MAX_SHARED_REBORROW_DEPTH {return Err("Genesis shared reborrow depth exceeds 4".into());}
                        (parent.owner.clone(),depth)
                    } else {(owner_name.clone(),0)};
                    let owner=owners.get(&root).ok_or("Genesis local loan requires initialized direct scalar owner")?;
                    if owner.kind!=*kind||(*exclusive&&!owner.mutable){return Err("Genesis local loan owner type or mutability mismatch".into());}
                    loans.insert(name.clone(),Loan{owner:root,exclusive:*exclusive,depth});
                }
                Stmt::Let{mutable,ty,name,value,..}=>{
                    fresh(name,owners,loans)?;
                    if !scalar(ty){return Err("Genesis local loan requires explicit Bool/i64 root values".into());}
                    expression(value,owners,loans)?;
                    owners.insert(name.clone(),Owner{kind:ScalarPlace::from_type(ty).ok_or("invalid scalar root")?,mutable:*mutable});
                    body.push(stmt.clone());
                }
                Stmt::Assign{name,value,..}=>{
                    if !owners.get(name).is_some_and(|o|o.mutable){return Err("Genesis local loan assignment requires mutable scalar root, not reference rebinding".into());}
                    expression(value,owners,loans)?;body.push(stmt.clone());
                }
                Stmt::AssignDeref{name,range,value}=>{
                    let loan=loans.get(name).ok_or("Genesis local loan write requires admitted direct exclusive loan")?;
                    if !loan.exclusive||!owners.get(&loan.owner).is_some_and(|o|o.mutable){return Err("Genesis local loan write requires exclusive mutable owner".into());}
                    // Rewrite RHS first, preserving original eager ordering;
                    // existing scalar mutation pass versions the exact owner.
                    expression(value,owners,loans)?;
                    body.push(Stmt::Assign{name:loan.owner.clone(),range:*range,op:AssignOp::Set,value:value.clone()});
                }
                _=>return Err("Genesis local loan supports only scoped linear scalar declarations and assignments".into()),
            }
    }
    Ok(body)
}
