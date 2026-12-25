//! Plain source lexical scopes lowered to private scalar binding names.
//! No references/ownership/RAII model; all eager evaluations remain ordered.
use super::ast::{Expr, Program, Stmt, Type};
use std::collections::{BTreeMap, BTreeSet};
type R<T> = Result<T, String>;
const MAX_DEPTH: usize = 4;
const MAX_BLOCKS: usize = 8;
const MAX_LOCALS: usize = 64;
const MAX_STATEMENTS: usize = 128;
fn scalar(ty: &Type) -> bool {
    matches!(ty, Type::Int | Type::Bool)
}
fn plain_block(stmt: &Stmt) -> bool {
    matches!(stmt,Stmt::Block(items) if !matches!(items.first(),Some(Stmt::Let{name,..}) if name.starts_with("@range:")||name.starts_with("@match:")))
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
struct Rewrite {
    scopes: Vec<BTreeMap<String, String>>,
    reserved: BTreeSet<String>,
    serial: usize,
    blocks: usize,
    locals: usize,
    statements: usize,
}
impl Rewrite {
    fn name(&self, n: &str) -> R<String> {
        self.scopes
            .iter()
            .rev()
            .find_map(|s| s.get(n))
            .cloned()
            .ok_or_else(|| format!("Genesis lexical block unknown or out-of-scope value '{n}'"))
    }
    fn fresh(&mut self) -> String {
        loop {
            let n = format!("dur_genesis_scope_{}", self.serial);
            self.serial += 1;
            if self.reserved.insert(n.clone()) {
                return n;
            }
        }
    }
    fn expr(&self, e: &mut Expr) -> R<()> {
        match e {
            Expr::Int(_) | Expr::Bool(_) => Ok(()),
            Expr::Name(n, _) => {
                *n = self.name(n)?;
                Ok(())
            }
            Expr::Unary(_, value) => self.expr(value),
            Expr::Binary(_, a, b) => {
                self.expr(a)?;
                self.expr(b)
            }
            Expr::Call(_, args, _) => {
                for arg in args {
                    self.expr(arg)?;
                }
                Ok(())
            }
            _ => Err("Genesis lexical block permits only Bool/i64 scalar expressions".into()),
        }
    }
    fn count_statement(&mut self) -> R<()> {
        self.statements += 1;
        if self.statements > MAX_STATEMENTS {
            return Err("Genesis lexical block statement limit exceeds 128".into());
        }
        Ok(())
    }
    fn terminal(&mut self, stmt: &mut Stmt, depth: usize) -> R<()> {
        if depth > 16 {
            return Err("Genesis lexical block terminal branch depth limit".into());
        }
        match stmt {
            Stmt::Return(e, _) => self.expr(e),
            Stmt::If { cond, yes, no, .. } => {
                self.expr(cond)?;
                let ([a], [b]) = (yes.as_mut_slice(), no.as_mut_slice()) else {
                    return Err(
                        "Genesis lexical block terminal branches must be single terminals".into(),
                    );
                };
                self.count_statement()?;
                self.terminal(a, depth + 1)?;
                self.count_statement()?;
                self.terminal(b, depth + 1)
            }
            _ => Err(
                "Genesis lexical block expects final return/terminal if; no branch-local blocks"
                    .into(),
            ),
        }
    }
    fn sequence(
        &mut self,
        body: Vec<Stmt>,
        out: &mut Vec<Stmt>,
        depth: usize,
        terminal: bool,
    ) -> R<()> {
        if depth > MAX_DEPTH {
            return Err("Genesis lexical block nesting exceeds 4".into());
        }
        if terminal && body.is_empty() {
            return Err("Genesis lexical block missing terminal".into());
        }
        let len = body.len();
        for (i, mut stmt) in body.into_iter().enumerate() {
            self.count_statement()?;
            let last = terminal && i + 1 == len;
            let is_plain = plain_block(&stmt);
            match &mut stmt {
                Stmt::Block(_) if is_plain=>{
                    self.blocks+=1;if self.blocks>MAX_BLOCKS{return Err("Genesis lexical block count exceeds 8".into());}
                    let Stmt::Block(nested)=stmt else {unreachable!()};
                    self.scopes.push(BTreeMap::new());
                    let result=self.sequence(nested,out,depth+1,last);
                    self.scopes.pop();result?;
                }
                Stmt::Let{ty,name,value,..} if !last=>{
                    if !scalar(ty){return Err("Genesis lexical block requires explicit int/bool local".into());}
                    self.locals+=1;if self.locals>MAX_LOCALS{return Err("Genesis lexical block local limit exceeds 64".into());}
                    // The initializer reads the previous scope, not the new
                    // declaration, even when it shadows an outer binding.
                    self.expr(value)?;
                    let original=name.clone();
                    if self.scopes.last().is_some_and(|s|s.contains_key(&original)) {return Err("Genesis lexical block duplicate local".into());}
                    if depth>0 {*name=self.fresh();}
                    self.scopes.last_mut().expect("scope exists").insert(original,name.clone());
                    out.push(stmt);
                }
                Stmt::Assign{name,value,..} if !last=>{
                    *name=self.name(name)?;self.expr(value)?;out.push(stmt);
                }
                _ if last=>{self.terminal(&mut stmt,0)?;out.push(stmt);}
                _=>return Err("Genesis lexical block supports only linear scalar declarations/assignments before final terminal".into()),
            }
        }
        Ok(())
    }
}
pub(super) fn flatten(p: &mut Program) -> R<()> {
    if !p.functions.iter().any(|f| f.body.iter().any(plain_block)) {
        return Ok(());
    }
    // Check original lexical binding identities, mutability, types, lifetime/
    // ownership restrictions and all arms before erasing source block scopes.
    super::check_program(&mut p.clone()).map_err(|why| why.message)?;
    let functions = p
        .functions
        .iter()
        .map(|f| f.name.clone())
        .collect::<BTreeSet<_>>();
    for f in &mut p.functions {
        if !f.body.iter().any(plain_block) {
            continue;
        }
        if !f.type_params.is_empty() || !scalar(&f.ret) || f.params.iter().any(|(t, _)| !scalar(t))
        {
            return Err(
                "Genesis lexical block requires non-generic scalar function signature".into(),
            );
        }
        let mut reserved = functions.clone();
        reserved.extend(f.params.iter().map(|(_, n)| n.clone()));
        reserve(&f.body, &mut reserved);
        let initial = f
            .params
            .iter()
            .map(|(_, n)| (n.clone(), n.clone()))
            .collect();
        let mut r = Rewrite {
            scopes: vec![initial],
            reserved,
            serial: 0,
            blocks: 0,
            locals: 0,
            statements: 0,
        };
        let mut out = Vec::new();
        r.sequence(std::mem::take(&mut f.body), &mut out, 0, true)?;
        f.body = out;
    }
    Ok(())
}
