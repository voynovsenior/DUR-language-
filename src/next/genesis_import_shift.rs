//! Shared admission proof for the deliberately narrow Rust/Python literal
//! shift fragment. No host expression is evaluated. The importer already
//! parsed each operand using its integer-literal and grouping grammar.

fn literal(mut rendered: &str) -> Option<i64> {
    // Rust preserves grouping parentheses in the renderer; Python may
    // erase them. A nonliteral expression still fails the decimal parse.
    while let Some(inner) = rendered.strip_prefix('(').and_then(|v| v.strip_suffix(')')) {
        rendered = inner;
    }
    rendered.parse().ok()
}

pub(super) fn safe_literal_shift(lhs: &str, rhs: &str, op: &str) -> bool {
    let (Some(a), Some(b)) = (literal(lhs), literal(rhs)) else {
        return false;
    };
    if !(0..=63).contains(&b) {
        return false;
    }
    match op {
        // Both i64 Rust right shift and exact Python-int right shift
        // extend the sign. For an admitted count this is exactly DUR.
        ">>" => true,
        // A shifted i64 fits in i128 for every count <=63. Reject rather
        // than translate wrap/truncation (Rust) or wide result (Python).
        "<<" => i64::try_from(i128::from(a) << (b as u32)).is_ok(),
        _ => false,
    }
}
