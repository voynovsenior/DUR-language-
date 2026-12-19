use crate::{ast::{Expr, Program}, diagnostic::Error};
use std::collections::BTreeSet;
pub(crate) const RESERVED: &str = "main import module pub private const mut auto static struct enum trait impl if else match for while loop break continue return true false void never own ref move async await spawn extern unsafe pure deterministic contract state type as in where self super int uint bool char string byte int8 int16 int32 int64 int128 uint8 uint16 uint32 uint64 uint128 uint256 float32 float64";
pub fn check(p: &Program) -> Result<(), Error> {
    let mut names = BTreeSet::new();
    let mut cursor = 0;
    for (root, local) in p.locals.iter().map(|l| (l.value, Some(l))).chain(std::iter::once((p.result, None))) {
        if root < cursor || root >= p.nodes.len() { return Err(Error::new(0, "invalid expression root")); }
        for (i, n) in p.nodes.iter().enumerate().take(root+1).skip(cursor) {
            match &n.expr {
                Expr::Call(..) => return Err(Error::new(n.offset, "helper calls require transaction source")),
                Expr::Name(s) if !names.contains(s.as_str()) => return Err(Error::new(n.offset, "unknown variable")),
                Expr::Neg(x) if *x < cursor || *x >= i => return Err(Error::new(n.offset, "invalid operand")),
                Expr::Binary(op, a, b) if !b"+-*/%".contains(op) || *a < cursor || *b < cursor || *a >= i || *b >= i => return Err(Error::new(n.offset, "invalid operands")),
                _ => {}
            }
        }
        cursor = root+1;
        if let Some(l) = local {
            if RESERVED.split_whitespace().any(|w| w == l.name) || !names.insert(l.name.as_str()) {
                return Err(Error::new(l.offset, "reserved or duplicate name"));
            }
        }
    }
    if cursor != p.nodes.len() { return Err(Error::new(0, "unused expression nodes")); }
    Ok(())
}
