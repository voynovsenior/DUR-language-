//! Bounded unrolling of the parser's canonical signed literal range-for.
//! No runtime loop or dynamic bound is represented in IR8. Induction values
//! are proven constants; each selected body assignment executes once per
//! iteration in written order, then ordinary scalar versioning applies.
use super::ast::{AssignOp, Binary, Expr, Program, Stmt, TextRange, Type, Unary};
use std::collections::BTreeSet;
type R<T> = Result<T, String>;
const MAX_ITERATIONS: i128 = 32;
const MAX_LOOPS: usize = 8;
const MAX_BODY: usize = 16;
fn scalar(ty: &Type) -> bool {
    matches!(ty, Type::Int | Type::Bool)
}
fn is_range(stmt: &Stmt) -> bool {
    matches!(stmt,Stmt::Block(items) if matches!(items.first(),Some(Stmt::Let{name,..}) if name.starts_with("@range:")))
}
pub(super) fn has_root(program: &Program) -> bool {
    program
        .functions
        .iter()
        .any(|f| f.body.iter().any(is_range))
}
fn literal(expr: &Expr) -> R<i64> {
    match expr {
        Expr::Int(n) => Ok(*n),
        Expr::Unary(Unary::Neg, v) => match v.as_ref() {
            Expr::Int(n) => n
                .checked_neg()
                .ok_or_else(|| "IR8 range signed literal overflow".into()),
            _ => Err("IR8 range requires literal signed i64 bounds".into()),
        },
        _ => Err("IR8 range requires literal signed i64 bounds".into()),
    }
}
struct Range<'a> {
    start: i64,
    count: usize,
    index: &'a str,
    range: TextRange,
    body: &'a [Stmt],
}
fn named(expr: &Expr, want: &str) -> bool {
    matches!(expr,Expr::Name(n,_) if n==want)
}
fn decode(stmt: &Stmt) -> R<Range<'_>> {
    let Stmt::Block(parts) = stmt else {
        return Err("IR8 invalid range block".into());
    };
    let [Stmt::Let {
        mutable: true,
        ty: Type::Int,
        name: start_name,
        value: start,
        ..
    }, Stmt::Let {
        mutable: false,
        ty: Type::Int,
        name: end_name,
        value: end,
        ..
    }, Stmt::While { cond, body, .. }] = parts.as_slice()
    else {
        return Err("IR8 requires parser canonical int range block".into());
    };
    let offset = start_name
        .strip_prefix("@range:")
        .and_then(|s| s.strip_suffix(":start"))
        .filter(|s| !s.is_empty() && s.bytes().all(|b| b.is_ascii_digit()))
        .ok_or("IR8 invalid hidden range cursor")?;
    if end_name != &format!("@range:{offset}:end")
        || !matches!(cond,Expr::Binary(Binary::Lt,l,r) if named(l,start_name)&&named(r,end_name))
    {
        return Err("IR8 invalid canonical range condition".into());
    }
    let [Stmt::Let {
        mutable: false,
        ty: Type::Int,
        name: index,
        value: iteration,
        binding_range,
        ..
    }, Stmt::Assign {
        name: cursor,
        op: AssignOp::Add,
        value: Expr::Int(1),
        ..
    }, source @ ..] = body.as_slice()
    else {
        return Err("IR8 invalid canonical range induction".into());
    };
    if cursor != start_name || !named(iteration, start_name) || source.len() > MAX_BODY {
        return Err("IR8 invalid range cursor or body bound".into());
    }
    let start = literal(start)?;
    let end = literal(end)?;
    let count = (i128::from(end) - i128::from(start)).max(0);
    if count > MAX_ITERATIONS {
        return Err("IR8 range iteration count exceeds 32".into());
    }
    // Every actual cursor increment starts below end<=i64::MAX. Therefore
    // it succeeds even at the signed upper boundary. No guard is duplicated.
    Ok(Range {
        start,
        count: count as usize,
        index,
        range: *binding_range,
        body: source,
    })
}
fn expression(
    expr: &mut Expr,
    index: &str,
    replacement: &str,
    functions: &BTreeSet<String>,
    visible: &BTreeSet<String>,
) -> R<()> {
    match expr {
        Expr::Int(_) | Expr::Bool(_) => Ok(()),
        Expr::Name(name, _) => {
            if name == index {
                *name = replacement.to_owned();
                return Ok(());
            }
            if !visible.contains(name) {
                return Err("IR8 range body requires an initialized visible scalar".into());
            }
            Ok(())
        }
        Expr::Unary(_, value) => expression(value, index, replacement, functions, visible),
        Expr::Binary(bin, a, b) => {
            if matches!(bin, Binary::And | Binary::Or) {
                return Err("IR8 lazy range assignment expression unsupported".into());
            }
            expression(a, index, replacement, functions, visible)?;
            expression(b, index, replacement, functions, visible)
        }
        Expr::Call(name, args, _) => {
            if name == "main" || !functions.contains(name) {
                return Err("IR8 range body can call only ordinary scalar functions".into());
            }
            for arg in args {
                expression(arg, index, replacement, functions, visible)?;
            }
            Ok(())
        }
        _ => Err("IR8 range body requires scalar expressions".into()),
    }
}
fn body_copy(
    range: &Range<'_>,
    replacement: &str,
    functions: &BTreeSet<String>,
    visible: &BTreeSet<String>,
    mutable: &BTreeSet<String>,
) -> R<Vec<Stmt>> {
    let mut body = range.body.to_vec();
    for stmt in &mut body {
        let Stmt::Assign { name, value, .. } = stmt else {
            return Err(
                "IR8 range permits only assignments to initialized pre-range mutable scalars"
                    .into(),
            );
        };
        if name == range.index || !mutable.contains(name) {
            return Err(
                "IR8 range assignment target must be an initialized mutable root, not induction"
                    .into(),
            );
        }
        expression(value, range.index, replacement, functions, visible)?;
    }
    Ok(body)
}
pub(super) fn flatten(program: &mut Program) -> R<()> {
    if program.functions.iter().any(|f| {
        !f.type_params.is_empty()
            || f.body
                .iter()
                .any(|s| matches!(s,Stmt::Let{mutable:true,ty,..} if !scalar(ty)))
    }) {
        return Err("IR8 range requires explicit mutable scalar roots without generics".into());
    }
    super::check_program(program).map_err(|why| why.message)?;
    if program
        .functions
        .iter()
        .any(|f| !scalar(&f.ret) || f.params.iter().any(|(t, _)| !scalar(t)))
    {
        return Err("IR8 range requires ordinary scalar function signatures".into());
    }
    let functions: BTreeSet<_> = program.functions.iter().map(|f| f.name.clone()).collect();
    let mut count = 0;
    for (f_index, f) in program.functions.iter_mut().enumerate() {
        let sites = f
            .body
            .iter()
            .enumerate()
            .filter_map(|(i, s)| is_range(s).then_some(i))
            .collect::<Vec<_>>();
        if sites.is_empty() {
            continue;
        }
        count += sites.len();
        if count > MAX_LOOPS {
            return Err("IR8 range module loop count exceeds 8".into());
        }
        let Some((last, roots)) = f.body.split_last() else {
            return Err("IR8 range requires a terminal continuation".into());
        };
        if !matches!(last, Stmt::Return(..) | Stmt::If { .. })
            || roots.iter().any(|s| {
                !is_range(s)
                    && !matches!(s, Stmt::Let{ty,..} if scalar(ty))
                    && !matches!(s, Stmt::Assign { .. } | Stmt::If { .. })
            })
        {
            return Err("IR8 range requires scalar root statements, nonterminal scalar joins and terminal continuation".into());
        }
        let mut visible: BTreeSet<_> = f.params.iter().map(|(_, n)| n.clone()).collect();
        let mut mutable = BTreeSet::new();
        let mut reserved = functions.clone();
        reserved.extend(f.params.iter().map(|(_, n)| n.clone()));
        reserved.extend(f.body.iter().filter_map(|s| match s {
            Stmt::Let { name, .. } => Some(name.clone()),
            _ => None,
        }));
        let mut body = Vec::new();
        for (at, stmt) in roots.iter().enumerate() {
            if !is_range(stmt) {
                if let Stmt::Let {
                    mutable: is_mut,
                    name,
                    ..
                } = stmt
                {
                    visible.insert(name.clone());
                    if *is_mut {
                        mutable.insert(name.clone());
                    }
                }
                body.push(stmt.clone());
                continue;
            }
            let range = decode(stmt)?;
            reserved.insert(range.index.to_owned());
            // Validate even an empty/decreasing range. Original type/ownership
            // checking alone would permit effects or unsupported constructs in
            // a dead body; never erase them silently. Refuse calls in erased
            // bodies so a recursive edge cannot disappear from the IR graph.
            if range.count == 0 {
                body_copy(&range, range.index, &BTreeSet::new(), &visible, &mutable)?;
            } else {
                body_copy(&range, range.index, &functions, &visible, &mutable)?;
            }
            for i in 0..range.count {
                let generated = format!("genesis_loop_{f_index}_{at}_{i}");
                if !reserved.insert(generated.clone())
                    || super::check::name_ok(&generated, false).is_err()
                    || super::builtins::resolve(&generated).is_some()
                {
                    return Err("IR8 range generated induction local name collision".into());
                }
                let value = range
                    .start
                    .checked_add(i as i64)
                    .ok_or("IR8 range induction overflow")?;
                body.push(Stmt::Let {
                    mutable: false,
                    ty: Type::Int,
                    name: generated.clone(),
                    // Match ordinary source lowering: -n is Const(n),Neg,
                    // except the parser-special exact i64::MIN literal. This
                    // keeps canonical recovered source structurally reproducible.
                    value: if value < 0 && value != i64::MIN {
                        Expr::Unary(Unary::Neg, Box::new(Expr::Int(-value)))
                    } else {
                        Expr::Int(value)
                    },
                    initializer_range: range.range,
                    binding_range: range.range,
                });
                body.extend(body_copy(
                    &range, &generated, &functions, &visible, &mutable,
                )?);
            }
            // The IR validator still enforces its instruction and logical
            // slot bounds, in addition to the explicit expansion ceiling.
            if body.len() > (MAX_ITERATIONS as usize * (MAX_BODY + 1)) * MAX_LOOPS {
                return Err("IR8 range expansion statement limit".into());
            }
        }
        body.push(last.clone());
        f.body = body;
    }
    Ok(())
}
