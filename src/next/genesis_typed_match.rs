//! Genesis terminal scalar match: eagerly evaluate scrutinee once, then lazy
//! selected branches using existing IR8 operations. No wire extension.
use super::ast::{Binary, Expr, Program, Stmt};

fn hidden(stmt: &Stmt) -> bool {
    matches!(stmt,Stmt::Block(body) if matches!(body.first(),Some(Stmt::Let{name,..}) if name.starts_with("@match:")))
}
fn contains(stmt: &Stmt) -> bool {
    if hidden(stmt) {
        return true;
    }
    match stmt {
        Stmt::If { yes, no, .. } => yes.iter().chain(no).any(contains),
        Stmt::Block(body) | Stmt::While { body, .. } | Stmt::Loop(body) => {
            body.iter().any(contains)
        }
        Stmt::Match { arms, .. } => arms.iter().any(|arm| arm.body.iter().any(contains)),
        _ => false,
    }
}
fn replace_branch(stmt: &mut Stmt, hidden: &str, public: &str) -> Result<(), String> {
    let Stmt::If { cond, yes, no, .. } = stmt else {
        return Err("Genesis integer match malformed generated branch".into());
    };
    let Expr::Binary(Binary::Eq, left, _) = cond else {
        return Err("Genesis integer match malformed generated pattern".into());
    };
    let Expr::Name(name, _) = left.as_mut() else {
        return Err("Genesis integer match malformed generated scrutinee".into());
    };
    if name != hidden {
        return Err("Genesis integer match malformed generated name".into());
    }
    *name = public.into();
    if !matches!(yes.as_slice(), [Stmt::Return(..)]) {
        return Err("Genesis integer match literal arm must be one terminal return".into());
    }
    match no.as_mut_slice() {
        [Stmt::Return(..)] => Ok(()),
        [next @ Stmt::If { .. }] => replace_branch(next, hidden, public),
        _ => Err("Genesis integer match default must be one terminal return".into()),
    }
}
pub(super) fn flatten(program: &mut Program) -> Result<(), String> {
    for f in &mut program.functions {
        if !f.body.iter().any(contains) {
            continue;
        }
        let Some((last, prefix)) = f.body.split_last() else {
            unreachable!()
        };
        if !hidden(last) || prefix.iter().any(contains) || !f.type_params.is_empty() {
            return Err(
                "Genesis integer match supports one root terminal match per non-generic function"
                    .into(),
            );
        }
        let Some(Stmt::Block(mut block)) = f.body.pop() else {
            unreachable!()
        };
        if block.len() != 2 {
            return Err("Genesis integer match malformed generated block".into());
        }
        let mut branch = block.pop().expect("two statements");
        let mut binding = block.pop().expect("two statements");
        let Stmt::Let { name, .. } = &mut binding else {
            return Err("Genesis integer match malformed binding".into());
        };
        let public = name
            .strip_prefix("@match:")
            .ok_or("Genesis integer match invalid generated name")?
            .to_owned();
        replace_branch(&mut branch, name, &public)?;
        *name = public;
        f.body.push(binding);
        f.body.push(branch);
    }
    Ok(())
}
