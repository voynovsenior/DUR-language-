//! Materialize the exact annotated binding type proved for each auto local.
//! Cross-module positions are keyed by resolved function and file byte.
use super::ast::{Program, Stmt, Type};
use std::collections::BTreeMap;

pub(super) type Types = BTreeMap<String, BTreeMap<usize, Type>>;

fn block(body: &mut [Stmt], types: &mut BTreeMap<usize, Type>) -> Result<(), String> {
    for statement in body {
        match statement {
            Stmt::Let { ty, .. } => {
                if let Type::Auto(at) = ty {
                    *ty = types.remove(at).ok_or("missing checked auto local type")?;
                }
            }
            Stmt::If { yes, no, .. } => {
                block(yes, types)?;
                block(no, types)?;
            }
            Stmt::Match { arms, .. } => {
                for arm in arms {
                    block(&mut arm.body, types)?;
                }
            }
            Stmt::While { body, .. } | Stmt::Loop(body) | Stmt::Block(body) => {
                block(body, types)?;
            }
            _ => {}
        }
    }
    Ok(())
}

pub(super) fn apply(program: &mut Program, mut all: Types) -> Result<(), String> {
    if all.is_empty() {
        return Ok(());
    }
    for function in &mut program.functions {
        if let Some(mut types) = all.remove(&function.name) {
            block(&mut function.body, &mut types)?;
            if !types.is_empty() {
                return Err("checked auto local did not appear in the function body".into());
            }
        }
    }
    if !all.is_empty() {
        return Err("checked auto local did not appear in the program".into());
    }
    Ok(())
}
