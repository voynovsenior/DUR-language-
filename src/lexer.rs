use crate::diagnostic::Error;
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Relation { Eq, Ne, Lt, Le, Gt, Ge }

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Logic { And, Or, Not }

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Kind { Int(i64), IntMinMagnitude, Name(String), Symbol(u8), Rel(Relation), Logic(Logic), Eof }
#[derive(Debug, Clone)]
pub struct Token { pub kind: Kind, pub offset: usize }
pub fn lex(source: &str) -> Result<Vec<Token>, Error> {
    lex_profile(source, false)
}

// Commas, relations, and logical operators belong to the transaction frontend. Do not change the token stream or diagnostics of DUR0/1/2.
pub(crate) fn lex_transaction(source: &str) -> Result<Vec<Token>, Error> {
    lex_profile(source, true)
}

fn lex_profile(source: &str, transaction: bool) -> Result<Vec<Token>, Error> {
    if source.len() > 65536 { return Err(Error::new(0, "source limit")); }
    let b = source.as_bytes();
    let mut i = 0;
    let mut out = Vec::new();
    while i < b.len() {
        let start = i;
        let c = b[i];
        if c.is_ascii_whitespace() { i += 1; continue; }
        if b.get(i..i+2) == Some(b"//") {
            i += 2;
            while i < b.len() && b[i] != b'\n' { i += 1; }
            continue;
        }
        if b.get(i..i+2) == Some(b"/*") {
            i += 2;
            while i < b.len() && b.get(i..i+2) != Some(b"*/") { i += 1; }
            if i == b.len() { return Err(Error::new(start, "unterminated comment")); }
            i += 2;
            continue;
        }
        let kind = if c.is_ascii_digit() {
            i += 1;
            while i < b.len() && b[i].is_ascii_digit() { i += 1; }
            match source[start..i].parse::<u64>() {
                Ok(n) if n == i64::MIN.unsigned_abs() => Kind::IntMinMagnitude,
                Ok(n) if n <= i64::MAX as u64 => Kind::Int(n as i64),
                _ => return Err(Error::new(start, "integer range")),
            }
        } else if c.is_ascii_alphabetic() || c == b'_' {
            i += 1;
            while i < b.len() && (b[i].is_ascii_alphanumeric() || b[i] == b'_') { i += 1; }
            Kind::Name(source[start..i].to_owned())
        } else if transaction && (matches!(c, b'<' | b'>')
            || matches!(c, b'=' | b'!') && b.get(i + 1) == Some(&b'=')) {
            let extended = b.get(i + 1) == Some(&b'=');
            i += if extended { 2 } else { 1 };
            Kind::Rel(match (c, extended) {
                (b'=', true) => Relation::Eq,
                (b'!', true) => Relation::Ne,
                (b'<', false) => Relation::Lt,
                (b'<', true) => Relation::Le,
                (b'>', false) => Relation::Gt,
                (b'>', true) => Relation::Ge,
                _ => return Err(Error::new(start, "unsupported relation")),
            })
        } else if transaction && (c == b'!' || matches!(c, b'&' | b'|') && b.get(i + 1) == Some(&c)) {
            i += if c == b'!' { 1 } else { 2 };
            Kind::Logic(match c {
                b'&' => Logic::And,
                b'|' => Logic::Or,
                _ => Logic::Not,
            })
        } else if b"{}();=+-*/%".contains(&c) || (transaction && c == b',') {
            i += 1; Kind::Symbol(c)
        } else { return Err(Error::new(start, "unsupported character")); };
        if out.len() >= 10000 { return Err(Error::new(start, "token limit")); }
        out.push(Token { kind, offset: start });
    }
    out.push(Token { kind: Kind::Eof, offset: source.len() });
    Ok(out)
}
