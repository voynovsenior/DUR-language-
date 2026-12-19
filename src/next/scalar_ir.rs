//! Type projection of the native deterministic scalar profile. All reachable
//! source operations are lowered to basic blocks before native admission. This
//! checks control flow and stack types, not concrete values, fuel or codegen.
//! The Rust emitter still consumes the checked AST, not this projection.
use super::ast::{AssignOp, Binary, Expr, Function, Program, ScalarPlace as Ty, Stmt, Type, Unary};
use std::collections::BTreeMap;

type R<T> = Result<T, String>;
type Id = usize;
type Loops = Option<(Id, Id)>; // (break, continue)

#[derive(Clone, Debug)]
enum Op {
    Constant(Ty),
    Read(Id),
    Write(Id),
    Unary(Unary),
    Binary(Binary),
    Call(Id),
}
#[derive(Clone, Copy, Debug)]
enum Exit {
    End,
    Jump(Id),
    If(Id, Id),
    Return,
}
#[derive(Debug)]
struct Block {
    ops: Vec<Op>,
    exit: Exit,
}
struct Graph {
    blocks: Vec<Block>,
    locals: Vec<Ty>,
}
struct Signature {
    params: Vec<Ty>,
    ret: Ty,
}

fn scalar(t: &Type) -> R<Ty> {
    Ty::from_type(t).ok_or_else(|| format!("non-scalar type: {t:?}"))
}

pub(super) fn check(p: &Program) -> R<()> {
    let ids = p
        .functions
        .iter()
        .enumerate()
        .map(|(i, f)| (f.name.as_str(), i))
        .collect();
    let sigs = p
        .functions
        .iter()
        .map(|f| {
            Ok(Signature {
                params: f.params.iter().map(|(t, _)| scalar(t)).collect::<R<_>>()?,
                ret: scalar(&f.ret)?,
            })
        })
        .collect::<R<Vec<_>>>()?;
    for (f, sig) in p.functions.iter().zip(&sigs) {
        lower(f, &ids)
            .and_then(|g| verify(&g, sig, &sigs))
            .map_err(|e| format!("{}: {e}", f.name))?;
    }
    Ok(())
}

struct Builder<'a> {
    ids: &'a BTreeMap<&'a str, Id>,
    g: Graph,
    scopes: Vec<BTreeMap<String, Id>>,
}
fn lower(f: &Function, ids: &BTreeMap<&str, Id>) -> R<Graph> {
    let mut b = Builder {
        ids,
        g: Graph {
            blocks: Vec::new(),
            locals: Vec::new(),
        },
        scopes: vec![BTreeMap::new()],
    };
    let entry = b.block();
    for (t, n) in &f.params {
        b.define(n, scalar(t)?)?;
    }
    b.body(&f.body, Some(entry), None)?;
    Ok(b.g)
}
impl Builder<'_> {
    fn block(&mut self) -> Id {
        let id = self.g.blocks.len();
        self.g.blocks.push(Block {
            ops: Vec::new(),
            exit: Exit::End,
        });
        id
    }
    fn lookup(&self, n: &str) -> R<Id> {
        self.scopes
            .iter()
            .rev()
            .find_map(|s| s.get(n).copied())
            .ok_or_else(|| format!("unknown local {n}"))
    }
    fn define(&mut self, n: &str, t: Ty) -> R<Id> {
        let id = self.g.locals.len();
        self.g.locals.push(t);
        if self
            .scopes
            .last_mut()
            .expect("active scope")
            .insert(n.to_owned(), id)
            .is_some()
        {
            return Err(format!("duplicate local {n}"));
        }
        Ok(id)
    }
    fn body(&mut self, stmts: &[Stmt], mut at: Option<Id>, loops: Loops) -> R<Option<Id>> {
        self.scopes.push(BTreeMap::new());
        for s in stmts {
            let Some(mut i) = at else { break }; // front end and effect scan still visit dead source.
            match s {
                Stmt::Let {
                    ty, name, value, ..
                } => {
                    i = self.expr(i, value)?;
                    let slot = self.define(name, scalar(ty)?)?;
                    self.g.blocks[i].ops.push(Op::Write(slot));
                }
                Stmt::Assign { name, op, value } => {
                    let slot = self.lookup(name)?;
                    let bin = match op {
                        AssignOp::Set => None,
                        AssignOp::Add => Some(Binary::Add),
                        AssignOp::Sub => Some(Binary::Sub),
                        AssignOp::Mul => Some(Binary::Mul),
                        AssignOp::Div => Some(Binary::Div),
                        AssignOp::Rem => Some(Binary::Rem),
                    };
                    if bin.is_some() {
                        self.g.blocks[i].ops.push(Op::Read(slot))
                    }
                    i = self.expr(i, value)?;
                    if let Some(bin) = bin {
                        self.g.blocks[i].ops.push(Op::Binary(bin))
                    }
                    self.g.blocks[i].ops.push(Op::Write(slot));
                }
                Stmt::Return(e) => {
                    i = self.expr(i, e)?;
                    self.g.blocks[i].exit = Exit::Return;
                    at = None;
                    continue;
                }
                Stmt::Block(ss) => {
                    at = self.body(ss, Some(i), loops)?;
                    continue;
                }
                Stmt::If { cond, yes, no } => {
                    i = self.expr(i, cond)?;
                    let y = self.block();
                    let n = self.block();
                    self.g.blocks[i].exit = Exit::If(y, n);
                    let a = self.body(yes, Some(y), loops)?;
                    let b = self.body(no, Some(n), loops)?;
                    at = match (a, b) {
                        (Some(a), Some(b)) => {
                            let join = self.block();
                            self.g.blocks[a].exit = Exit::Jump(join);
                            self.g.blocks[b].exit = Exit::Jump(join);
                            Some(join)
                        }
                        (a, b) => a.or(b),
                    };
                    continue;
                }
                Stmt::While { cond, body } => {
                    let head = self.block();
                    self.g.blocks[i].exit = Exit::Jump(head);
                    let pred = self.expr(head, cond)?;
                    let run = self.block();
                    let out = self.block();
                    self.g.blocks[pred].exit = Exit::If(run, out);
                    if let Some(tail) = self.body(body, Some(run), Some((out, head)))? {
                        self.g.blocks[tail].exit = Exit::Jump(head)
                    }
                    i = out;
                }
                Stmt::Break | Stmt::Continue => {
                    let (out, head) = loops.ok_or("loop exit outside loop")?;
                    self.g.blocks[i].exit =
                        Exit::Jump(if matches!(s, Stmt::Break) { out } else { head });
                    at = None;
                    continue;
                }
                _ => return Err("non-scalar statement".into()),
            }
            at = Some(i);
        }
        self.scopes.pop();
        Ok(at)
    }
    fn expr(&mut self, mut i: Id, e: &Expr) -> R<Id> {
        let op = match e {
            Expr::Int(_) => Op::Constant(Ty::Int),
            Expr::Bool(_) => Op::Constant(Ty::Bool),
            Expr::Name(n) => Op::Read(self.lookup(n)?),
            Expr::Unary(op, x) => {
                i = self.expr(i, x)?;
                Op::Unary(*op)
            }
            Expr::Binary(op @ (Binary::And | Binary::Or), l, r) => {
                i = self.expr(i, l)?;
                let rhs = self.block();
                let skipped = self.block();
                let join = self.block();
                self.g.blocks[i].exit = if *op == Binary::And {
                    Exit::If(rhs, skipped)
                } else {
                    Exit::If(skipped, rhs)
                };
                self.g.blocks[skipped].ops.push(Op::Constant(Ty::Bool));
                self.g.blocks[skipped].exit = Exit::Jump(join);
                let end = self.expr(rhs, r)?;
                self.g.blocks[end].exit = Exit::Jump(join);
                return Ok(join);
            }
            Expr::Binary(op, l, r) => {
                i = self.expr(i, l)?;
                i = self.expr(i, r)?;
                Op::Binary(*op)
            }
            Expr::Call(n, args) => {
                for a in args {
                    i = self.expr(i, a)?
                }
                Op::Call(
                    *self
                        .ids
                        .get(n.as_str())
                        .ok_or_else(|| format!("unknown function {n}"))?,
                )
            }
            _ => return Err("non-scalar expression".into()),
        };
        self.g.blocks[i].ops.push(op);
        Ok(i)
    }
}

fn pop(stack: &mut Vec<Ty>, ty: Ty) -> R<()> {
    match stack.pop() {
        Some(t) if t == ty => Ok(()),
        other => Err(format!("expected {ty:?} on stack, found {other:?}")),
    }
}

fn verify(g: &Graph, sig: &Signature, sigs: &[Signature]) -> R<()> {
    if !g.locals.starts_with(&sig.params) {
        return Err("parameter slot type mismatch".into());
    }
    // Incoming stacks must agree exactly; a local is initialized at a join
    // only if every incoming path initialized it. The bit set can only
    // shrink on revisits, so back-edges reach a finite fixed point.
    let mut entry_init = vec![false; g.locals.len()];
    entry_init[..sig.params.len()].fill(true);
    let mut incoming = vec![None; g.blocks.len()];
    *incoming.first_mut().ok_or("missing entry")? = Some((Vec::new(), entry_init));
    let mut work = vec![0];
    while let Some(i) = work.pop() {
        let (mut stack, mut init) = incoming[i].clone().expect("queued block");
        let block = &g.blocks[i];
        for op in &block.ops {
            match *op {
                Op::Constant(t) => stack.push(t),
                Op::Read(id) => {
                    let ty = *g.locals.get(id).ok_or("unknown local slot")?;
                    if !init[id] {
                        return Err(format!("read of uninitialized slot {id}"));
                    }
                    stack.push(ty);
                }
                Op::Write(id) => {
                    pop(&mut stack, *g.locals.get(id).ok_or("unknown local slot")?)?;
                    init[id] = true;
                }
                Op::Unary(u) => {
                    let ty = if u == Unary::Neg { Ty::Int } else { Ty::Bool };
                    pop(&mut stack, ty)?;
                    stack.push(ty)
                }
                Op::Binary(b) => {
                    use Binary::*;
                    let (input, output) = match b {
                        Add | Sub | Mul | Div | Rem => (Ty::Int, Ty::Int),
                        Lt | Le | Gt | Ge => (Ty::Int, Ty::Bool),
                        Eq | Ne => (*stack.last().ok_or("missing equality operands")?, Ty::Bool),
                        And | Or => return Err("logical short circuit must use branches".into()),
                    };
                    pop(&mut stack, input)?;
                    pop(&mut stack, input)?;
                    stack.push(output);
                }
                Op::Call(id) => {
                    let f = sigs.get(id).ok_or("unknown callee")?;
                    for t in f.params.iter().rev() {
                        pop(&mut stack, *t)?
                    }
                    stack.push(f.ret);
                }
            }
        }
        let targets = match block.exit {
            Exit::End => return Err("control reaches function end without a value".into()),
            Exit::Return => {
                pop(&mut stack, sig.ret)?;
                if !stack.is_empty() {
                    return Err("extra values at return".into());
                }
                continue;
            }
            Exit::Jump(j) => [Some(j), None],
            Exit::If(t, f) => {
                pop(&mut stack, Ty::Bool)?;
                [Some(t), Some(f)]
            }
        };
        for j in targets.into_iter().flatten() {
            let slot = incoming
                .get_mut(j)
                .ok_or("branch target outside function")?;
            match slot {
                Some((prev, _)) if prev != &stack => {
                    return Err("unequal stack at control-flow join".into())
                }
                Some((_, prev_init)) => {
                    let mut changed = false;
                    for (prev, new) in prev_init.iter_mut().zip(&init) {
                        if *prev && !*new {
                            *prev = false;
                            changed = true;
                        }
                    }
                    if changed {
                        work.push(j);
                    }
                }
                None => {
                    *slot = Some((stack.clone(), init.clone()));
                    work.push(j)
                }
            }
        }
    }
    if incoming.iter().any(Option::is_none) {
        return Err("unreachable block in projected graph".into());
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use Ty::{Bool, Int};
    fn block(ops: Vec<Op>, exit: Exit) -> Block {
        Block { ops, exit }
    }
    fn test_graph(blocks: Vec<Block>) -> R<()> {
        let sig = Signature {
            params: vec![],
            ret: Int,
        };
        verify(
            &Graph {
                blocks,
                locals: vec![Int],
            },
            &sig,
            &[Signature {
                params: vec![Bool, Int],
                ret: Int,
            }],
        )
    }

    #[test]
    fn rejects_corrupted_graphs_before_emission() {
        use Exit::*;
        use Op::*;
        for (blocks, reason) in [
            (vec![], "missing entry"),
            (vec![block(vec![], End)], "without a value"),
            (vec![block(vec![], Jump(99))], "branch target"),
            (vec![block(vec![Constant(Int)], If(0, 0))], "expected Bool"),
            (vec![block(vec![Constant(Bool)], Return)], "expected Int"),
            (
                vec![block(vec![Constant(Int), Constant(Int)], Return)],
                "extra values",
            ),
            (vec![block(vec![Read(37)], Return)], "unknown local"),
            (
                vec![block(vec![Constant(Bool), Write(0)], Return)],
                "expected Int",
            ),
            (vec![block(vec![Call(1)], Return)], "unknown callee"),
            (
                vec![block(vec![Constant(Int), Constant(Bool), Call(0)], Return)],
                "expected Int",
            ),
            (
                vec![block(vec![Binary(super::Binary::Add)], Return)],
                "expected Int",
            ),
            (
                vec![block(vec![Constant(Int)], Return), block(vec![], End)],
                "unreachable",
            ),
        ] {
            let error = test_graph(blocks).unwrap_err();
            assert!(error.contains(reason), "{reason}: {error}")
        }
        assert!(test_graph(vec![block(
            vec![Constant(Bool), Constant(Int), Call(0)],
            Return
        )])
        .is_ok());
    }
    #[test]
    fn rejects_mismatched_join_and_loop_stack_shape() {
        use Exit::*;
        use Op::*;
        let err = test_graph(vec![
            block(vec![Constant(Bool)], If(1, 2)),
            block(vec![Constant(Bool)], Jump(3)),
            block(vec![Constant(Int)], Jump(3)),
            block(vec![], Jump(3)),
        ])
        .unwrap_err();
        assert!(err.contains("unequal stack"));
        let err = test_graph(vec![
            block(vec![], Jump(1)),
            block(vec![Constant(Int)], Jump(1)),
        ])
        .unwrap_err();
        assert!(err.contains("unequal stack"));
    }
    #[test]
    fn checks_definite_initialization_even_when_later_path_weakens_a_join() {
        use Exit::*;
        use Op::*;
        // LIFO explores block 2 first; revisiting 3 must invalidate its read.
        let make = |left| {
            vec![
                block(vec![Constant(Bool)], If(1, 2)),
                block(left, Jump(3)),
                block(vec![Constant(Int), Write(0)], Jump(3)),
                block(vec![Read(0)], Return),
            ]
        };
        assert!(test_graph(make(vec![]))
            .unwrap_err()
            .contains("uninitialized slot"));
        test_graph(make(vec![Constant(Int), Write(0)])).unwrap();
    }
    #[test]
    fn short_circuit_has_a_real_diamond_with_rhs_call_on_one_side_only() {
        let p = super::super::parse::parse(
            "bool yes() {return true;} int main(){ if(false && yes()){return 1;} return 0;}",
        )
        .unwrap();
        let ids = p
            .functions
            .iter()
            .enumerate()
            .map(|(i, f)| (f.name.as_str(), i))
            .collect();
        let f = p.functions.iter().find(|f| f.name == "main").unwrap();
        let g = lower(f, &ids).unwrap();
        let Exit::If(rhs, skip) = g.blocks[0].exit else {
            panic!("missing short-circuit edges")
        };
        assert!(matches!(g.blocks[rhs].ops.as_slice(), [Op::Call(_)]));
        assert!(matches!(
            g.blocks[skip].ops.as_slice(),
            [Op::Constant(Bool)]
        ));
        assert!(
            matches!((g.blocks[rhs].exit,g.blocks[skip].exit),(Exit::Jump(a),Exit::Jump(b)) if a==b)
        );
        check(&p).unwrap();
    }
}
