//! Ownership-only CFG over resolved and typed named places (ADRs 0011, 0018, 0025, 0027, 0039, 0043).
use super::ast::{
    break_targets_current_loop, AssignOp, Binary, Expr, Function, Program, ScalarPlace, Stmt,
    TextRange, Type,
};
use super::diagnostics::{PairedLocations, RelatedCause};
use std::collections::{BTreeMap, BTreeSet, VecDeque};

type Id = usize;
const MAX_NODES: usize = 32768;
const MAX_WORK: usize = 1_000_000;
const LIMIT: &str = "DUR-O004: byte ownership analysis budget exceeded";
#[derive(Clone, Copy)]
enum Binding {
    Other,
    Owner(Id),
    Place(Id),
    Ref(Id),
}
#[derive(Clone, Copy)]
struct Loan {
    owner: Id,
    // Preserve the aggregate input footprint separately from exact
    // returned field provenance; the native signature shares that input.
    footprint: Id,
    exclusive: bool,
    range: TextRange,
    parent: Option<Id>,
    // Last exclusive ancestor, or this loan when it is itself exclusive.
    // Shared descendants do not let an independent access bypass that loan.
    guard: Option<Id>,
}
#[derive(Clone, Copy)]
struct CallOrigin<'a> {
    parameter: usize,
    exclusive: bool,
    projection: Option<&'a str>,
}
struct ReturnOrigin<'a> {
    owner: Id,
    name: &'a str,
    exclusive: bool,
}
type CallOrigins<'a> = BTreeMap<&'a str, CallOrigin<'a>>;

enum Event {
    Nop,
    Init(Id),
    Uninit(Id),
    Move(Id),
    Read(Id),
    Issue(Id),
    Use(Vec<Id>),
}
#[derive(Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
enum Absent {
    Deferred,
    Moved,
}

struct Node {
    ev: Event,
    range: TextRange,
    prev: Vec<Id>,
    next: Vec<Id>,
}
struct Place<'a> {
    root: Id,
    name: &'a str,
    path: Vec<&'a str>,
}
impl std::fmt::Display for Place<'_> {
    fn fmt(&self, out: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        out.write_str(self.name)?;
        for field in &self.path {
            write!(out, ".{field}")?;
        }
        Ok(())
    }
}
impl Place<'_> {
    fn overlaps(&self, other: &Self) -> bool {
        self.root == other.root
            && (self.path.starts_with(&other.path) || other.path.starts_with(&self.path))
    }
}
struct Graph<'a> {
    nodes: Vec<Node>,
    at: Vec<Id>,
    loans: Vec<Loan>,
    owners: Vec<Place<'a>>,
    fields: BTreeMap<Id, BTreeMap<Vec<&'a str>, Id>>,
    scopes: Vec<BTreeMap<&'a str, Binding>>,
    loops: Vec<(Id, Id)>,
    returned_from: Option<ReturnOrigin<'a>>,
    call_origins: &'a CallOrigins<'a>,
    never_callees: &'a BTreeSet<&'a str>,
}

impl<'a> Graph<'a> {
    fn new(call_origins: &'a CallOrigins<'a>, never_callees: &'a BTreeSet<&'a str>) -> Self {
        Self {
            nodes: vec![Node {
                ev: Event::Nop,
                range: TextRange::default(),
                prev: vec![],
                next: vec![],
            }],
            at: vec![0],
            loans: vec![],
            owners: vec![],
            fields: BTreeMap::new(),
            scopes: vec![BTreeMap::new()],
            loops: vec![],
            returned_from: None,
            call_origins,
            never_callees,
        }
    }
    fn node(&mut self, ev: Event) -> Result<Id, String> {
        let id = self.nodes.len();
        if id >= MAX_NODES {
            return Err(LIMIT.into());
        }
        self.nodes.push(Node {
            ev,
            range: TextRange::default(),
            prev: vec![],
            next: vec![],
        });
        Ok(id)
    }
    fn edge(&mut self, a: Id, b: Id) {
        self.nodes[a].next.push(b);
        self.nodes[b].prev.push(a);
    }
    fn join(&mut self, to: Id) {
        for pred in std::mem::take(&mut self.at) {
            self.edge(pred, to)
        }
    }
    fn step(&mut self, ev: Event) -> Result<Id, String> {
        self.step_at(ev, TextRange::default())
    }
    fn step_at(&mut self, ev: Event, range: TextRange) -> Result<Id, String> {
        let n = self.node(ev)?;
        self.nodes[n].range = range;
        self.join(n);
        self.at.push(n);
        Ok(n)
    }
    fn bind(&mut self, n: &'a str, b: Binding) {
        self.scopes.last_mut().unwrap().insert(n, b);
    }
    fn lookup(&self, n: &str) -> Result<Binding, String> {
        self.scopes
            .iter()
            .rev()
            .find_map(|s| s.get(n).copied())
            .ok_or_else(|| format!("DUR-O004: unresolved byte-analysis binding {n}"))
    }
    fn owner(&mut self, n: &'a str) -> Id {
        let id = self.owners.len();
        self.owners.push(Place {
            root: id,
            name: n,
            path: Vec::new(),
        });
        id
    }
    fn projected(&mut self, root: Id, path: Vec<&'a str>) -> Id {
        let members = self.fields.entry(root).or_default();
        if let Some(&id) = members.get(path.as_slice()) {
            return id;
        }
        let id = self.owners.len();
        self.owners.push(Place {
            root,
            name: self.owners[root].name,
            path: path.clone(),
        });
        members.insert(path, id);
        id
    }
    fn beneath(&mut self, place: Id, suffix: impl Iterator<Item = &'a str>) -> Id {
        let parent = &self.owners[place];
        let root = parent.root;
        let mut path = parent.path.clone();
        path.extend(suffix);
        self.projected(root, path)
    }

    fn projected_read(&mut self, mut value: &'a Expr, range: TextRange) -> Result<(), String> {
        let mut path = Vec::new();
        while let Expr::Field(parent, field, _) = value {
            path.push(field.as_str());
            value = parent;
        }
        if let Expr::Name(name, _) = value {
            // Reading through a borrowed record uses its loan, while a
            // direct value projection touches only the final named field.
            path.reverse();
            match self.lookup(name)? {
                Binding::Place(base) => {
                    let place = self.beneath(base, path.into_iter());
                    self.step_at(Event::Read(place), range)?;
                }
                Binding::Ref(parent) => {
                    let place = self.beneath(self.loans[parent].owner, path.into_iter());
                    let read = self.issue(place, false, Some(parent), range)?;
                    self.step(Event::Use(vec![read]))?;
                }
                _ => return Err("DUR-O004: field read lacks its typed record binding".into()),
            }
        } else {
            // Accessing a computed record evaluates its expression once.
            // A whole-record return can itself lend the base of this read.
            if let Some(loan) = self.expr(value)? {
                self.step(Event::Use(vec![loan]))?;
            }
        }
        Ok(())
    }
    fn issue(
        &mut self,
        owner: Id,
        exclusive: bool,
        parent: Option<Id>,
        range: TextRange,
    ) -> Result<Id, String> {
        let loan = self.loans.len();
        let guard = if exclusive {
            Some(loan)
        } else {
            parent.and_then(|id| self.loans[id].guard)
        };
        let footprint = parent.map_or(owner, |id| self.loans[id].footprint);
        self.loans.push(Loan {
            owner,
            footprint,
            exclusive,
            range,
            parent,
            guard,
        });
        self.step_at(Event::Issue(loan), range)?;
        Ok(loan)
    }
    fn args(&mut self, vals: impl IntoIterator<Item = &'a Expr>) -> Result<(), String> {
        let mut loans = Vec::new();
        for v in vals {
            if let Some(id) = self.expr(v)? {
                loans.push(id);
            }
        }
        if !loans.is_empty() {
            self.step(Event::Use(loans))?;
        }
        Ok(())
    }
    fn call(&mut self, callee: &str, args: &'a [Expr]) -> Result<Option<Id>, String> {
        let callee =
            super::associated::explicit_call_parts(callee).map_or(callee, |(name, _)| name);
        let contract = self.call_origins.get(callee).copied();
        let mut origin = None;
        let mut inputs = Vec::new();
        for (index, arg) in args.iter().enumerate() {
            if let Some(loan) = self.expr(arg)? {
                inputs.push(loan);
                if contract.is_some_and(|x| x.parameter == index) {
                    origin = Some(loan);
                }
            }
        }
        // Every borrowed input is live through the call, including arguments
        // evaluated before a later (possibly nested) call expression.
        if !inputs.is_empty() {
            self.step(Event::Use(inputs))?;
        }
        // A never-returning call has no successor, but its argument evaluations
        // and their overlapping loans are still reachable and must be checked.
        if self.never_callees.contains(callee) {
            self.at.clear();
            return Ok(None);
        }
        if let Some(contract) = contract {
            let parent = origin.ok_or("DUR-O004: borrowed call result has no typed origin")?;
            if contract.exclusive && !self.loans[parent].exclusive {
                return Err("DUR-O004: exclusive call result has no exclusive origin".into());
            }
            // Preserve exclusivity even though the call did not write the
            // wrapper. Shared results still inherit an exclusive guard if
            // their parent carried one through a prior call or reborrow.
            let mut owner = self.loans[parent].owner;
            if let Some(projection) = contract.projection {
                owner = self.beneath(owner, projection.split('.'));
            }
            return self
                .issue(
                    owner,
                    contract.exclusive,
                    Some(parent),
                    self.loans[parent].range,
                )
                .map(Some);
        }
        Ok(None)
    }
    fn expr(&mut self, e: &'a Expr) -> Result<Option<Id>, String> {
        match e {
            Expr::Name(n, range) => match self.lookup(n)? {
                Binding::Ref(id) => {
                    let b = self.loans[id];
                    return self.issue(b.owner, b.exclusive, Some(id), *range).map(Some);
                }
                Binding::Place(place) => {
                    self.step_at(Event::Read(place), *range)?;
                }
                _ => {}
            },
            Expr::Move(n, range) => {
                let (Binding::Owner(root) | Binding::Place(root)) = self.lookup(n)? else {
                    return Err("DUR-O004: expected owner".into());
                };
                self.step_at(Event::Move(root), *range)?;
            }
            Expr::MoveField { root, path, range } => {
                let Binding::Place(base) = self.lookup(root)? else {
                    return Err("DUR-O004: projected move lacks its typed record binding".into());
                };
                let place = self.projected(base, path.iter().map(String::as_str).collect());
                self.step_at(Event::Move(place), *range)?;
            }
            Expr::Borrow(n, range) | Expr::BorrowMut(n, range) => {
                let exclusive = matches!(e, Expr::BorrowMut(..));
                let (owner, parent) = match self.lookup(n)? {
                    Binding::Owner(root) | Binding::Place(root) => (root, None),
                    Binding::Ref(id) if !exclusive || self.loans[id].exclusive => {
                        (self.loans[id].owner, Some(id))
                    }
                    _ => return Err("DUR-O004: invalid byte reborrow source".into()),
                };
                return self.issue(owner, exclusive, parent, *range).map(Some);
            }
            Expr::BorrowField {
                root,
                path,
                exclusive,
                range,
            } => {
                let (base, parent) = match self.lookup(root)? {
                    Binding::Place(base) => (base, None),
                    Binding::Ref(id) if !exclusive || self.loans[id].exclusive => {
                        (self.loans[id].owner, Some(id))
                    }
                    _ => {
                        return Err("DUR-O004: projected loan lacks its typed record binding".into())
                    }
                };
                let place = self.beneath(base, path.iter().map(String::as_str));
                return self.issue(place, *exclusive, parent, *range).map(Some);
            }
            Expr::Deref(name, range) => {
                self.pointee_access(name, false, *range)?;
            }
            Expr::Call(callee, args, _) => return self.call(callee, args),
            Expr::Array(args) | Expr::Tuple(args) | Expr::VectorOp(_, args) | Expr::Variant(_, _, args) => self.args(args)?,
            Expr::StdVariant(_, _, args) => self.args(args)?,
            Expr::Record(_, fields) => self.args(fields.iter().map(|(_, e)| e))?,
            Expr::Field(_, _, range) => self.projected_read(e, *range)?,
            Expr::Unary(_, a) | Expr::CodePoint(a) | Expr::ArrayLen(a) | Expr::Cast(_, a) | Expr::TupleIndex(a, _) => {
                self.expr(a)?;
            }
            Expr::Try(operand) => {
                if self.expr(operand)?.is_some() {
                    return Err("DUR-O004: propagation operand cannot carry a borrow".into());
                }
                let branch = self.step(Event::Nop)?;
                // Failure returns immediately: earlier effects are preserved,
                // but no later loan/use or branch join is reachable from here.
                let returns = self.node(Event::Nop)?;
                self.edge(branch, returns);
                // Only the success edge stays on the continuing frontier.
            }
            Expr::Index(a, b) | Expr::ArrayGet(a, b) => {
                self.expr(a)?;
                self.expr(b)?;
            }
            Expr::Binary(op, a, b) => {
                self.expr(a)?;
                if matches!(op, Binary::And | Binary::Or) {
                    let skip = self.at.clone();
                    self.expr(b)?;
                    self.at.extend(skip);
                    self.step(Event::Nop)?;
                } else {
                    self.expr(b)?;
                }
            }
            Expr::Unit
            | Expr::Int(_)
            | Expr::Bool(_)
            | Expr::Char(_)
            | Expr::Float32(_)
            | Expr::VectorNew(_)
            | Expr::UInt(_)
            | Expr::Narrow(..)
            | Expr::Wide(..)
            | Expr::Uint256(..)
            | Expr::CastError
            | Expr::Text(_)
            | Expr::Float(_) => {}
        };
        Ok(None)
    }
    fn pointee_access(
        &mut self,
        name: &str,
        exclusive: bool,
        range: TextRange,
    ) -> Result<(), String> {
        let Binding::Ref(parent) = self.lookup(name)? else {
            return Err("DUR-O004: dereference requires a loan".into());
        };
        let loan = self.loans[parent];
        if exclusive && !loan.exclusive {
            return Err("DUR-O004: write requires an exclusive loan".into());
        }
        let access = self.issue(loan.owner, exclusive, Some(parent), range)?;
        self.step(Event::Use(vec![access]))?;
        Ok(())
    }

    fn block(&mut self, ss: &'a [Stmt]) -> Result<(), String> {
        self.scopes.push(BTreeMap::new());
        for s in ss {
            self.stmt(s)?;
        }
        self.scopes.pop();
        Ok(())
    }
    fn stmt(&mut self, s: &'a Stmt) -> Result<(), String> {
        match s {
            Stmt::Let {
                ty, name, value, ..
            } => {
                let rhs = self.expr(value)?;
                let b = match ty {
                    Type::OwnBytes => {
                        let id = self.owner(name);
                        self.step(Event::Init(id))?;
                        Binding::Owner(id)
                    }
                    Type::RefBytes
                    | Type::MutRefBytes
                    | Type::ScalarRef(..)
                    | Type::RecordRef(..) => {
                        Binding::Ref(rhs.ok_or("DUR-O004: missing loan initializer")?)
                    }
                    Type::Named(_) | Type::Option(_) | Type::Result(..) => {
                        let place = self.owner(name);
                        // This executes after the RHS, including a call
                        // returning an affine record. A loop creates a fresh
                        // lexical instance regardless of initializer syntax.
                        self.step(Event::Init(place))?;
                        Binding::Place(place)
                    }
                    _ if ScalarPlace::from_type(ty).is_some() => Binding::Place(self.owner(name)),
                    _ => Binding::Other,
                };
                self.bind(name, b)
            }
            Stmt::UninitOwner { name, binding_range } => {
                let owner = self.owner(name);
                self.step_at(Event::Uninit(owner), *binding_range)?;
                self.bind(name, Binding::Owner(owner));
            }
            Stmt::Assign {
                name,
                value,
                op,
                range,
            } => {
                let binding = self.lookup(name)?;
                if let (Binding::Place(place), false) = (binding, *op == AssignOp::Set) {
                    self.step_at(Event::Read(place), *range)?;
                }
                self.expr(value)?;
                match binding {
                    Binding::Owner(id) | Binding::Place(id) => {
                        self.step_at(Event::Init(id), *range)?;
                    }
                    Binding::Ref(_) => {
                        return Err(
                            "DUR-O003: reassignment of a reference binding is unsupported".into(),
                        );
                    }
                    Binding::Other => {}
                }
            }
            Stmt::AssignField {
                root,
                path,
                range,
                op,
                value,
            } => {
                let Binding::Place(base) = self.lookup(root)? else {
                    return Err("DUR-O004: projected write lacks its typed record binding".into());
                };
                let place = self.projected(base, path.iter().map(String::as_str).collect());
                if *op != AssignOp::Set {
                    self.step_at(Event::Read(place), *range)?;
                }
                // Simple assignment can reinitialize an absent owner; it
                // does not read the previous value.
                self.expr(value)?;
                self.step_at(Event::Init(place), *range)?;
            }
            Stmt::AssignDeref { name, value, range } => {
                // The place is used after the RHS (which can itself reborrow it).
                self.expr(value)?;
                self.pointee_access(name, true, *range)?;
            }
            Stmt::AssignIndex {
                name,
                path,
                range,
                index,
                op,
                value,
            } => {
                self.expr(index)?;
                if path.is_empty() {
                    self.expr(value)?;
                } else {
                    let Binding::Place(base) = self.lookup(name)? else {
                        return Err(
                            "DUR-O004: projected indexed write lacks its typed record binding"
                                .into(),
                        );
                    };
                    let array = self.projected(base, path.iter().map(String::as_str).collect());
                    if *op != AssignOp::Set {
                        self.step_at(Event::Read(array), *range)?;
                    }
                    self.expr(value)?;
                    self.step_at(Event::Init(array), *range)?;
                }
            }
            Stmt::Drop(value) => {
                if self.expr(value)?.is_some() {
                    return Err("DUR-O004: drop cannot consume a borrowed reference".into());
                }
            }
            Stmt::CallStatement(call) => {
                self.expr(call)?;
            }
            Stmt::Return(e, _) => {
                let value = self.expr(e)?;
                if let Some(origin) = &self.returned_from {
                    let loan = value.ok_or("DUR-O004: missing loan for typed borrowed return")?;
                    if self.loans[loan].owner != origin.owner
                        || self.loans[loan].exclusive != origin.exclusive
                    {
                        return Err(format!(
                            "DUR-O005: returned reference does not originate from borrowed parameter '{}' with the declared loan kind",
                            origin.name
                        ));
                    }
                    self.step(Event::Use(vec![loan]))?;
                }
                self.at.clear();
            }
            Stmt::Block(ss) => self.block(ss)?,
            Stmt::If { cond, yes, no, .. } => {
                self.expr(cond)?;
                let start = self.at.clone();
                self.block(yes)?;
                let yes = std::mem::replace(&mut self.at, start);
                self.block(no)?;
                self.at.extend(yes);
                self.step(Event::Nop)?;
            }
            Stmt::Match { value, arms } => {
                self.expr(value)?;
                let start = std::mem::take(&mut self.at);
                let mut ends = Vec::new();
                for arm in arms {
                    self.at = start.clone();
                    self.scopes.push(BTreeMap::new());
                    for binding in arm.named_bindings() {
                        // Every payload starts as a fresh initialized place,
                        // including on loop re-entry. Type checking decides
                        // whether it can be borrowed or moved.
                        let place = self.owner(binding);
                        self.step(Event::Init(place))?;
                        self.bind(binding, Binding::Place(place));
                    }
                    for statement in &arm.body {
                        self.stmt(statement)?;
                    }
                    self.scopes.pop();
                    ends.append(&mut self.at);
                }
                self.at = ends;
                self.step(Event::Nop)?;
            }
            Stmt::While { cond, body, .. } => {
                let head = self.step(Event::Nop)?;
                self.expr(cond)?;
                let end = self.node(Event::Nop)?;
                for p in self.at.clone() {
                    self.edge(p, end)
                }
                self.loops.push((head, end));
                self.block(body)?;
                self.loops.pop();
                self.join(head);
                self.at.push(end);
            }
            Stmt::Loop(body) => {
                let head = self.step(Event::Nop)?;
                let end = self.node(Event::Nop)?;
                self.loops.push((head, end));
                self.block(body)?;
                self.loops.pop();
                self.join(head);
                if break_targets_current_loop(body) {
                    self.at.push(end);
                }
            }
            Stmt::Break | Stmt::Continue => {
                let (head, end) = *self.loops.last().ok_or("DUR-O004: missing loop target")?;
                self.join(if matches!(s, Stmt::Break) { end } else { head });
            }
        };
        Ok(())
    }
    fn lower(
        f: &'a Function,
        call_origins: &'a CallOrigins<'a>,
        never_callees: &'a BTreeSet<&'a str>,
    ) -> Result<Self, String> {
        let mut g = Self::new(call_origins, never_callees);
        let origin_index = f.return_borrow_parameter();
        for (index, (t, n)) in f.params.iter().enumerate() {
            let b = match t {
                Type::OwnBytes => {
                    let owner = g.owner(n);
                    Binding::Owner(owner)
                }
                _ if t.reference().is_some() || matches!(t, Type::RecordRef(..)) => {
                    let exclusive = t.exclusive_loan();
                    let owner = g.owner(n);
                    if origin_index == Some(index) {
                        let projected = if let Some(projection) = f.return_borrow_projection() {
                            g.beneath(owner, projection.split('.'))
                        } else {
                            owner
                        };
                        g.returned_from = Some(ReturnOrigin {
                            owner: projected,
                            name: f.return_borrow.as_deref().unwrap_or(n),
                            exclusive: f.ret.exclusive_loan(),
                        });
                    }
                    Binding::Ref(g.issue(owner, exclusive, None, TextRange::default())?)
                }
                _ if ScalarPlace::from_type(t).is_some()
                    || matches!(t, Type::Named(_) | Type::Option(_) | Type::Result(..)) =>
                {
                    Binding::Place(g.owner(n))
                }
                _ => Binding::Other,
            };
            g.bind(n, b)
        }
        g.block(&f.body)?;
        Ok(g)
    }
    // Number the loan forest in preorder. A reborrow may use ancestors
    // of its own loan, but never a live sibling or descendant. Intervals
    // test that relation in constant time regardless of reborrow depth.
    fn relation_intervals(&self) -> Vec<(usize, usize)> {
        let root = self.loans.len();
        let mut children = vec![Vec::new(); root + 1];
        for (i, loan) in self.loans.iter().enumerate() {
            children[loan.parent.unwrap_or(root)].push(i);
        }
        let mut intervals = vec![(0, 0); root + 1];
        let mut actions = vec![(root, false)];
        let mut clock = 0;
        while let Some((id, exit)) = actions.pop() {
            if exit {
                intervals[id].1 = clock;
            } else {
                intervals[id].0 = clock;
                clock += 1;
                actions.push((id, true));
                actions.extend(children[id].iter().map(|&child| (child, false)));
            }
        }
        intervals.pop();
        intervals
    }

    fn verify(&self) -> Result<(), VerifyError> {
        let count = self.nodes.len();
        let mut reached = vec![false; count];
        let mut stack = vec![0];
        while let Some(i) = stack.pop() {
            if !reached[i] {
                reached[i] = true;
                stack.extend(&self.nodes[i].next);
            }
        }
        let mut budget = MAX_WORK;
        let mut charge = || {
            if budget == 0 {
                Err(LIMIT.to_owned())
            } else {
                budget -= 1;
                Ok(())
            }
        };
        // A loan is live immediately before a use. Carry that fact backwards
        // through predecessors, stopping at its definition (including loop re-entry).
        let mut live = vec![BTreeSet::<Id>::new(); count];
        let mut queue = VecDeque::new();
        for (i, n) in self.nodes.iter().enumerate() {
            if !reached[i] {
                continue;
            }
            match &n.ev {
                Event::Use(ids) => queue.extend(ids.iter().map(|&id| (i, id))),
                Event::Issue(loan) => {
                    if let Some(parent) = self.loans[*loan].parent {
                        queue.push_back((i, parent));
                    }
                }
                _ => {}
            }
        }
        while let Some((i, id)) = queue.pop_front() {
            charge()?;
            if !reached[i]
                || matches!(self.nodes[i].ev, Event::Issue(loan) if loan == id)
                || !live[i].insert(id)
            {
                continue;
            }
            queue.extend(self.nodes[i].prev.iter().map(|&p| (p, id)));
        }
        let intervals = self.relation_intervals();
        for (i, n) in self.nodes.iter().enumerate() {
            if !reached[i] {
                continue;
            }
            let (owner, exclusive, issued) = match n.ev {
                Event::Issue(loan) => (
                    self.loans[loan].owner,
                    self.loans[loan].exclusive,
                    Some(loan),
                ),
                Event::Init(id) | Event::Move(id) => (id, true, None),
                Event::Read(id) => (id, false, None),
                _ => continue,
            };
            for id in &live[i] {
                charge()?;
                let loan = self.loans[*id];
                let through = |id| {
                    issued.is_some_and(|new| {
                        let (lo, hi) = intervals[id];
                        let new_start = intervals[new].0;
                        lo < new_start && new_start < hi
                    })
                };
                let bypasses_exclusive = loan.guard.is_some_and(|guard| !through(guard));
                let footprint = issued.map_or(owner, |id| self.loans[id].footprint);
                if self.owners[loan.footprint].overlaps(&self.owners[footprint])
                    && (exclusive || bypasses_exclusive)
                    && !through(*id)
                {
                    return Err(VerifyError {
                        message: format!(
                            "DUR-O002: conflicting mutable borrow, move, or write for '{}'",
                            self.owners[owner]
                        ),
                        ranges: (n.range.is_known() && loan.range.is_known())
                            .then_some((n.range, loan.range, RelatedCause::LiveLoan)),
                    });
                }
            }
        }
        // A declaration of an empty slot or a move makes the owner
        // unavailable on that edge. Keep both causal states at joins.
        // Revisiting a declaration starts a fresh lexical instance.
        let mut absence_queue = VecDeque::new();
        for (i, n) in self.nodes.iter().enumerate() {
            if !reached[i] {
                continue;
            }
            let (owner, why) = match n.ev {
                Event::Uninit(owner) => (owner, Absent::Deferred),
                Event::Move(owner) => (owner, Absent::Moved),
                _ => continue,
            };
            absence_queue.extend(n.next.iter().map(|&p| (p, owner, why, i)));
        }
        let mut absent = vec![BTreeSet::<(Id, Absent)>::new(); count];
        while let Some((i, id, why, origin)) = absence_queue.pop_front() {
            charge()?;
            let n = &self.nodes[i];
            if matches!(n.ev, Event::Init(v) if self.owners[id].root == self.owners[v].root
                && self.owners[id].path.starts_with(&self.owners[v].path))
                || matches!(n.ev, Event::Uninit(v) if v == id)
                || !absent[i].insert((id, why))
            {
                continue;
            }
            let accessed = match n.ev {
                Event::Move(v) | Event::Read(v) | Event::Init(v) => Some(v),
                Event::Issue(loan) => Some(self.loans[loan].owner),
                _ => None,
            };
            // Init of the missing place (or of an ancestor) killed this
            // fact above. A write to a descendant of a wholly moved local
            // cannot initialize an individual field of that consumed record.
            if accessed.is_some_and(|v| self.owners[id].overlaps(&self.owners[v])) {
                let reason = match why {
                    Absent::Deferred => "DUR-O006: use before definite initialization",
                    Absent::Moved => "DUR-O001: use after move",
                };
                let related = self.nodes[origin].range;
                let cause = match why {
                    Absent::Deferred => RelatedCause::Declaration,
                    Absent::Moved => RelatedCause::Move,
                };
                return Err(VerifyError {
                    message: format!("{reason} of '{}'", self.owners[id]),
                    ranges: (n.range.is_known() && related.is_known())
                        .then_some((n.range, related, cause)),
                });
            }
            absence_queue.extend(n.next.iter().map(|&p| (p, id, why, origin)));
        }
        Ok(())
    }
}
fn ownership_type(t: &Type) -> bool {
    *t == Type::OwnBytes
        || t.reference().is_some()
        || t.is_affine_byte_wrapper()
        || matches!(t, Type::RecordRef(..))
}

fn ownership_expr(expr: &Expr) -> bool {
    match expr {
        Expr::Borrow(..)
        | Expr::BorrowMut(..)
        | Expr::BorrowField { .. }
        | Expr::Move(..)
        | Expr::MoveField { .. }
        | Expr::Deref(..) => true,
        Expr::Unary(_, value)
        | Expr::CodePoint(value)
        | Expr::ArrayLen(value)
        | Expr::Cast(_, value)
        | Expr::TupleIndex(value, _)
        | Expr::Field(value, _, _)
        | Expr::Try(value) => ownership_expr(value),
        Expr::Binary(_, first, second)
        | Expr::Index(first, second)
        | Expr::ArrayGet(first, second) => ownership_expr(first) || ownership_expr(second),
        Expr::Call(_, args, _) | Expr::Array(args) | Expr::Tuple(args) | Expr::VectorOp(_, args) | Expr::Variant(_, _, args) => {
            args.iter().any(ownership_expr)
        }
        Expr::StdVariant(ty, _, args) => ownership_type(ty) || args.iter().any(ownership_expr),
        Expr::Record(_, fields) => fields.iter().any(|(_, value)| ownership_expr(value)),
        _ => false,
    }
}

fn needed(ss: &[Stmt]) -> bool {
    ss.iter().any(|s| match s {
        Stmt::Let { ty, value, .. } => ownership_type(ty) || ownership_expr(value),
        Stmt::UninitOwner { .. } | Stmt::AssignDeref { .. } | Stmt::AssignField { .. } => true,
        Stmt::Drop(_) => true,
        Stmt::Assign { value, .. } | Stmt::Return(value, _) | Stmt::CallStatement(value) => {
            ownership_expr(value)
        }
        Stmt::AssignIndex {
            path, index, value, ..
        } => !path.is_empty() || ownership_expr(index) || ownership_expr(value),
        Stmt::If { cond, yes, no, .. } => ownership_expr(cond) || needed(yes) || needed(no),
        Stmt::Match { value, arms } => {
            ownership_expr(value) || arms.iter().any(|arm| needed(&arm.body))
        }
        Stmt::While { cond, body, .. } => ownership_expr(cond) || needed(body),
        Stmt::Loop(body) => needed(body),
        Stmt::Block(body) => needed(body),
        Stmt::Break | Stmt::Continue => false,
    })
}
struct VerifyError {
    message: String,
    ranges: Option<(TextRange, TextRange, RelatedCause)>,
}

impl From<String> for VerifyError {
    fn from(message: String) -> Self {
        Self {
            message,
            ranges: None,
        }
    }
}

pub(super) struct OwnershipFailure {
    pub message: String,
    pub locations: Option<PairedLocations>,
}

pub(super) fn check(p: &Program) -> Result<(), OwnershipFailure> {
    let mut errors = Vec::new();
    let mut locations = None;
    let never_callees = p
        .functions
        .iter()
        .filter(|f| f.ret == Type::Never)
        .map(|f| f.name.as_str())
        .collect();
    let call_origins = p
        .functions
        .iter()
        .filter_map(|f| {
            f.return_borrow_parameter().map(|parameter| {
                (
                    f.name.as_str(),
                    CallOrigin {
                        parameter,
                        exclusive: f.ret.exclusive_loan(),
                        projection: f.return_borrow_projection(),
                    },
                )
            })
        })
        .collect();
    for f in &p.functions {
        if !ownership_type(&f.ret)
            && !f.params.iter().any(|(t, _)| ownership_type(t))
            && !needed(&f.body)
        {
            continue;
        }
        if let Err(error) = Graph::lower(f, &call_origins, &never_callees)
            .map_err(VerifyError::from)
            .and_then(|g| g.verify())
        {
            if errors.is_empty() {
                if let (Some((primary, related, cause)), Some(file)) = (error.ranges, &f.source_file) {
                    locations = Some(PairedLocations {
                        file: file.clone(),
                        primary,
                        related,
                        cause,
                    });
                }
            }
            errors.push(format!("{}: {}", f.name, error.message));
            if errors.len() >= 16 {
                break;
            }
        }
    }
    if errors.is_empty() {
        Ok(())
    } else {
        Err(OwnershipFailure {
            message: errors.join("\n"),
            locations,
        })
    }
}
