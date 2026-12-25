use super::{ast::*, constant, generic_records};
use std::collections::{BTreeMap, BTreeSet};

const MAX_SOURCE: usize = 65_536;
const MAX_TOKENS: usize = 10_000;
const MAX_DEPTH: usize = 64;
const MAX_TYPE_PARAMS: usize = 8;
type ParsedMethod = (StaticType, String, Vec<(StaticType, String)>);

#[derive(Clone, Copy, PartialEq, Debug)]
enum Token<'a> {
    Name(&'a str),
    Int(i64),
    IntMinMagnitude,
    UIntMagnitude(u64),
    WideMagnitude(u128),
    Uint256Magnitude(ethnum::U256),
    IntegerTooLarge,
    Float(f64, &'a str),
    Char(char),
    Text(&'a str),
    Sym(&'a str),
    Eof,
}

#[derive(Clone, Copy, Debug)]
struct Spanned<'a> {
    token: Token<'a>,
    byte: usize,
    end: usize,
}

#[derive(Debug)]
pub(super) struct SyntaxError {
    pub byte: usize,
    context: String,
}

impl std::fmt::Display for SyntaxError {
    fn fmt(&self, out: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(out, "byte {}: {}", self.byte, self.context)
    }
}

pub(super) fn error(byte: usize, context: impl std::fmt::Display) -> SyntaxError {
    SyntaxError {
        byte,
        context: context.to_string(),
    }
}

// These are manufactured only while lowering a parsed range loop; '@'
// cannot appear in a source identifier. The role keeps diagnostics
// user-facing rather than exposing the temporary's spelling.
pub(super) fn range_slot_role(name: &str) -> Option<&'static str> {
    let (offset, role) = name.strip_prefix("@range:")?.split_once(':')?;
    if offset.is_empty() || !offset.bytes().all(|b| b.is_ascii_digit()) {
        return None;
    }
    match role {
        "start" => Some("for range start"),
        "end" => Some("for range end"),
        _ => None,
    }
}

pub(super) fn start_name(byte: u8) -> bool {
    byte.is_ascii_alphabetic() || byte == b'_'
}

pub(super) fn continue_name(byte: u8) -> bool {
    start_name(byte) || byte.is_ascii_digit()
}

macro_rules! reserved_spellings {
    ($($name:literal),+ $(,)?) => {
        pub(super) fn reserved(name: &str) -> bool {
            matches!(name, $($name)|+)
        }

        #[cfg(test)]
        const RESERVED_SPELLINGS: &[&str] = &[$($name),+];
    };
}

reserved_spellings! {
    "int", "array_get", "array_len", "Vec", "Tuple", "vector_new", "vector_len",
    "vector_get", "vector_push", "vector_set", "vector_truncate", "char_code_point", "cast",
    "CastError", "StorageReadCap", "LoopbackTcpCap", "int64", "bool", "Bytes",
    "IntVec", "IntMap", "IntResult", "BytesResult", "Json", "true",
    "false", "mut", "struct", "return", "if", "else",
    "while", "break", "continue", "drop", "import", "module",
    "pub", "private", "const", "auto", "static", "enum",
    "trait", "impl", "match", "for", "loop", "void",
    "never", "own", "ref", "move", "async", "await",
    "spawn", "extern", "unsafe", "pure", "deterministic", "contract",
    "state", "type", "as", "in", "where", "self",
    "super", "uint", "char", "string", "byte", "int8",
    "int16", "int32", "int128", "uint8", "uint16", "uint32",
    "uint64", "uint128", "uint256", "float32", "float64",
}

// 'at' points to the byte after the backslash. 'base' is zero when
// validating the source and the opening quote + 1 when decoding its slice.
fn quoted_escape(
    bytes: &[u8],
    at: usize,
    base: usize,
    delimiter: u8,
) -> Result<(char, usize), SyntaxError> {
    let escaped = match bytes.get(at) {
        Some(b'n') => '\n',
        Some(b'r') => '\r',
        Some(b't') => '\t',
        Some(b'0') => '\0',
        Some(b'"') => '"',
        Some(b'\'') if delimiter == b'\'' => '\'',
        Some(b'\\') => '\\',
        Some(b'u') => {
            if bytes.get(at + 1) != Some(&b'{') {
                return Err(error(
                    base + at + 1,
                    "expected '{' after Unicode escape marker",
                ));
            }
            let start = at + 2;
            let mut end = start;
            let mut value = 0u32;
            while let Some(digit) = bytes.get(end).and_then(|&b| integer_digit(b, 16)) {
                if end - start == 6 {
                    return Err(error(
                        base + end,
                        "Unicode escape has more than six hex digits",
                    ));
                }
                value = value * 16 + digit as u32;
                end += 1;
            }
            if end == start {
                return Err(error(base + end, "expected hex digit in Unicode escape"));
            }
            if bytes.get(end) != Some(&b'}') {
                return Err(error(
                    base + end,
                    "expected '}' after Unicode escape digits",
                ));
            }
            let scalar = char::from_u32(value)
                .ok_or_else(|| error(base + start, "Unicode escape is not a scalar value"))?;
            return Ok((scalar, end + 1));
        }
        _ => {
            return Err(error(
                base + at,
                if delimiter == b'"' {
                    "unsupported string escape"
                } else {
                    "unsupported character escape"
                },
            ))
        }
    };
    Ok((escaped, at + 1))
}

fn text_literal(raw: &str, base: usize) -> Result<String, SyntaxError> {
    let mut out = String::with_capacity(raw.len());
    let bytes = raw.as_bytes();
    let mut copied = 0;
    while let Some(relative) = bytes[copied..].iter().position(|&b| b == b'\\') {
        let slash = copied + relative;
        out.push_str(&raw[copied..slash]);
        let (scalar, next) = quoted_escape(bytes, slash + 1, base, b'"')?;
        out.push(scalar);
        copied = next;
    }
    out.push_str(&raw[copied..]);
    Ok(out)
}

fn character(source: &str, start: usize) -> Result<(char, usize), SyntaxError> {
    let payload = start + 1;
    let bytes = source.as_bytes();
    let (scalar, end) = match bytes.get(payload) {
        Some(b'\\') => quoted_escape(bytes, payload + 1, 0, b'\'')?,
        Some(b'\'') | None => return Err(error(payload, "character literal needs one scalar")),
        Some(0..=31 | 127) => return Err(error(payload, "unescaped control in character")),
        Some(_) => {
            let scalar = source[payload..]
                .chars()
                .next()
                .ok_or_else(|| error(payload, "character literal needs one scalar"))?;
            (scalar, payload + scalar.len_utf8())
        }
    };
    if bytes.get(end) != Some(&b'\'') {
        return Err(error(
            end,
            "expected closing quote after one Unicode scalar",
        ));
    }
    Ok((scalar, end + 1))
}

fn integer_digit(byte: u8, radix: u64) -> Option<u64> {
    let value = match byte {
        b'0'..=b'9' => byte - b'0',
        b'a'..=b'f' => byte - b'a' + 10,
        b'A'..=b'F' => byte - b'A' + 10,
        _ => return None,
    };
    (u64::from(value) < radix).then_some(u64::from(value))
}

// Scan the whole digit sequence before evaluating its value. This keeps
// the separator position independent of overflow and doesn't allocate.
fn integer_digits(
    bytes: &[u8],
    start: usize,
    radix: u64,
) -> Result<(usize, Option<usize>), SyntaxError> {
    let mut end = start;
    let mut first_separator = None;
    while let Some(&byte) = bytes.get(end) {
        if integer_digit(byte, radix).is_some() {
            end += 1;
        } else if byte == b'_' {
            if end == start
                || bytes
                    .get(end + 1)
                    .and_then(|&next| integer_digit(next, radix))
                    .is_none()
            {
                return Err(error(end, "integer separator must be between digits"));
            }
            first_separator.get_or_insert(end);
            end += 1;
        } else {
            break;
        }
    }
    Ok((end, first_separator))
}

fn integer_token(raw: &[u8], start: usize, radix: u64) -> Result<Token<'static>, SyntaxError> {
    use ethnum::U256;
    let limit = u128::from(i64::MIN.unsigned_abs());
    let mut value = 0u128;
    let mut big = None::<U256>;
    for &byte in raw {
        if byte == b'_' { continue; }
        let digit = integer_digit(byte, radix).ok_or_else(|| error(start, "invalid integer literal"))?;
        if big.is_none() {
            if let Some(next) = value.checked_mul(u128::from(radix))
                .and_then(|v| v.checked_add(u128::from(digit)))
            {
                value = next;
                continue;
            }
        }
        let wide = big.unwrap_or_else(|| U256::new(value));
        let Some(next) = wide.checked_mul(U256::from(radix)).and_then(|v| v.checked_add(U256::from(digit))) else {
            return Ok(Token::IntegerTooLarge);
        };
        big = Some(next);
    }
    if let Some(big) = big {
        return Ok(Token::Uint256Magnitude(big));
    }
    Ok(match value.cmp(&limit) {
        std::cmp::Ordering::Less => Token::Int(value as i64),
        std::cmp::Ordering::Equal => Token::IntMinMagnitude,
        std::cmp::Ordering::Greater if value <= u128::from(u64::MAX) => Token::UIntMagnitude(value as u64),
        std::cmp::Ordering::Greater => Token::WideMagnitude(value),
    })
}

// A numeric token starts with an ASCII digit. Only the exponent may
// contain a sign: unary minus remains an expression operator.
fn number(source: &str, start: usize) -> Result<(Token<'_>, usize), SyntaxError> {
    let bytes = source.as_bytes();
    let radix = match bytes.get(start..start + 2) {
        Some(b"0b") => 2,
        Some(b"0o") => 8,
        Some(b"0x") => 16,
        _ => 10,
    };
    let digits = if radix == 10 { start } else { start + 2 };
    let (mut end, first_separator) = integer_digits(bytes, digits, radix)?;
    if radix != 10 {
        if bytes.get(end).is_some_and(|b| b.is_ascii_alphanumeric()) {
            return Err(error(
                end,
                format!("invalid digit in base-{radix} integer literal"),
            ));
        }
        if end == digits {
            return Err(error(
                end,
                format!("expected digit in base-{radix} integer literal"),
            ));
        }
        if bytes.get(end) == Some(&b'.') && bytes.get(end + 1) != Some(&b'.') {
            return Err(error(end, "prefixed float literals are not supported"));
        }
        return Ok((integer_token(&bytes[digits..end], start, radix)?, end));
    }
    let fraction = bytes.get(end) == Some(&b'.') && bytes.get(end + 1) != Some(&b'.');
    let exponent_starts_here = matches!(bytes.get(end), Some(b'e' | b'E'));
    if let Some(at) = first_separator.filter(|_| fraction || exponent_starts_here) {
        return Err(error(
            at,
            "separators are not supported in floating-point literals",
        ));
    }
    if fraction {
        end += 1;
        if !bytes.get(end).is_some_and(u8::is_ascii_digit) {
            return Err(error(end, "expected decimal digit after '.'"));
        }
        while bytes.get(end).is_some_and(u8::is_ascii_digit) {
            end += 1;
        }
    }
    let exponent = matches!(bytes.get(end), Some(b'e' | b'E'));
    if exponent {
        end += 1;
        if matches!(bytes.get(end), Some(b'+' | b'-')) {
            end += 1;
        }
        if !bytes.get(end).is_some_and(u8::is_ascii_digit) {
            return Err(error(end, "expected decimal digit in exponent"));
        }
        while bytes.get(end).is_some_and(u8::is_ascii_digit) {
            end += 1;
        }
    }
    if bytes.get(end) == Some(&b'_') {
        return Err(error(
            end,
            "separators are not supported in floating-point literals",
        ));
    }
    if bytes.get(end).is_some_and(|b| start_name(*b)) {
        return Err(error(end, "numeric suffixes are not supported"));
    }
    let token = if fraction || exponent {
        let value: f64 = source[start..end]
            .parse()
            .map_err(|_| error(start, "invalid float64 literal"))?;
        if !value.is_finite() {
            return Err(error(start, "float64 literal is out of finite range"));
        }
        Token::Float(value, &source[start..end])
    } else {
        integer_token(&bytes[digits..end], start, radix)?
    };
    Ok((token, end))
}

#[derive(Clone, Copy)]
pub(super) struct FormatToken {
    pub start: usize,
    pub end: usize,
    pub brace: i8,
}

#[derive(Clone, Copy)]
pub(super) struct CommentRange {
    pub start: usize,
    pub end: usize,
    pub block: bool,
}

/// Recognize trivia at a token boundary; quoted tokens are handled by the lexer.
pub(super) fn comment_at(bytes: &[u8], start: usize) -> Result<Option<CommentRange>, SyntaxError> {
    let Some(rest) = bytes.get(start..) else {
        return Ok(None);
    };
    let (length, block) = if let Some(after) = rest.strip_prefix(b"//") {
        (
            2 + after.iter().position(|&b| b == b'\n').unwrap_or(after.len()),
            false,
        )
    } else if let Some(after) = rest.strip_prefix(b"/*") {
        let closes = after
            .windows(2)
            .position(|pair| pair == b"*/")
            .ok_or_else(|| error(start, "unterminated block comment"))?;
        (4 + closes, true)
    } else {
        return Ok(None);
    };
    Ok(Some(CommentRange {
        start,
        end: start + length,
        block,
    }))
}

pub(super) fn format_tokens(source: &str) -> Result<(Vec<FormatToken>, Vec<CommentRange>), String> {
    let mut comments = Vec::new();
    let tokens = lex_observed(source, |range| comments.push(range))
        .map_err(|why| why.to_string())?
        .into_iter()
        .filter_map(|item| {
            if item.token == Token::Eof {
                return None;
            }
            let brace = match item.token {
                Token::Sym("{") => 1,
                Token::Sym("}") => -1,
                _ => 0,
            };
            Some(FormatToken {
                start: item.byte,
                end: item.end,
                brace,
            })
        })
        .collect();
    Ok((tokens, comments))
}

fn lex(source: &str) -> Result<Vec<Spanned<'_>>, SyntaxError> {
    lex_observed(source, |_| {})
}

fn lex_observed(
    source: &str,
    mut record_comment: impl FnMut(CommentRange),
) -> Result<Vec<Spanned<'_>>, SyntaxError> {
    if source.len() > MAX_SOURCE {
        return Err(error(0, "source limit (65536 bytes)"));
    }

    let bytes = source.as_bytes();
    let mut tokens = Vec::new();
    let mut pos = 0;
    while let Some(&head) = bytes.get(pos) {
        let start = pos;
        if head.is_ascii_whitespace() {
            pos += 1;
            continue;
        }
        let pair = bytes.get(pos..pos + 2);
        if matches!(pair, Some(b"//" | b"/*")) {
            if let Some(range) = comment_at(bytes, pos)? {
                pos = range.end;
                record_comment(range);
                continue;
            }
        }
        if tokens.len() == MAX_TOKENS {
            return Err(error(start, "token limit (10000)"));
        }

        let token = if head.is_ascii_digit()
            && tokens.last().is_some_and(|spanned: &Spanned<'_>| spanned.token == Token::Sym("."))
        {
            while bytes.get(pos).is_some_and(u8::is_ascii_digit) { pos += 1; }
            integer_token(&bytes[start..pos], start, 10)?
        } else if start_name(head) {
            pos += 1;
            while bytes.get(pos).is_some_and(|b| continue_name(*b)) {
                pos += 1;
            }
            Token::Name(&source[start..pos])
        } else if head.is_ascii_digit() {
            let (token, end) = number(source, start)?;
            pos = end;
            token
        } else if head == b'\'' {
            let (scalar, end) = character(source, start)?;
            pos = end;
            Token::Char(scalar)
        } else if head == b'"' {
            pos += 1;
            let payload = pos;
            loop {
                match bytes.get(pos).copied() {
                    Some(b'"') => break,
                    Some(b'\\') => {
                        let (_, next) = quoted_escape(bytes, pos + 1, 0, b'"')?;
                        pos = next;
                    }
                    Some(0..=31 | 127) => return Err(error(pos, "unescaped control in string")),
                    Some(_) => pos += 1,
                    None => return Err(error(start, "unterminated string")),
                }
            }
            let raw = &source[payload..pos];
            pos += 1;
            Token::Text(raw)
        } else {
            if matches!(pair, Some(b"++" | b"--")) {
                return Err(error(start, "increment and decrement are not supported"));
            }
            if matches!(bytes.get(pos..pos + 3), Some(b"<<=" | b">>=")) {
                pos += 3;
            } else if matches!(
                pair,
                Some(
                    b".."
                        | b"=="
                        | b"!="
                        | b"<="
                        | b">="
                        | b"&&"
                        | b"||"
                        | b"=>"
                        | b"+="
                        | b"-="
                        | b"*="
                        | b"/="
                        | b"%="
                        | b"&="
                        | b"^="
                        | b"|="
                )
            ) {
                pos += 2;
            } else if b"{}[](),.;:=+-*/%!<>?~&^|".contains(&head) {
                pos += 1;
            } else {
                return Err(error(start, "unsupported character"));
            }
            Token::Sym(&source[start..pos])
        };
        tokens.push(Spanned {
            token,
            byte: start,
            end: pos,
        });
    }
    tokens.push(Spanned {
        token: Token::Eof,
        byte: source.len(),
        end: source.len(),
    });
    Ok(tokens)
}

#[derive(Clone, Copy, Default)]
struct ParsedBinding {
    constant: Option<constant::Value>,
    numeric: Option<(ContextNumeric, bool)>,
    referent: Option<(ContextNumeric, bool)>,
}

impl ParsedBinding {
    fn annotated(ty: &Type) -> Self {
        Self {
            numeric: numeric_context(ty),
            referent: match ty {
                Type::ScalarRef(place, true) => numeric_context(&place.value_type()),
                _ => None,
            },
            ..Self::default()
        }
    }
}

struct Parser<'a> {
    tokens: Vec<Spanned<'a>>,
    pos: usize,
    in_default: bool,
    genesis_integer_match: bool,
    genesis_match_count: usize,
    scoped_exports: Option<BTreeSet<String>>,
    binding_scopes: Vec<BTreeMap<String, ParsedBinding>>,
    track_bindings: bool,
    numeric_return: Option<(ContextNumeric, bool)>,
    // The result type precedes bounds in the surface grammar. A preliminary
    // syntax scan is discarded before creating any ordinary Function AST.
    scan_result_type: bool,
    saw_result_projection: bool,
    projection_equalities: Vec<BoundEquality>,
    allows_concrete_projection: bool,
    saw_concrete_projection: bool,
}

#[derive(Default)]
struct TypeParameters {
    names: Vec<String>,
    bounds: Vec<(String, String)>,
    equalities: Vec<BoundEquality>,
}

struct Measured {
    expr: Expr,
    depth: usize,
}

impl Measured {
    fn new(expr: Expr, depth: usize, byte: usize) -> Result<Self, SyntaxError> {
        if depth > MAX_DEPTH {
            return Err(error(byte, "expression tree depth limit (64)"));
        }
        Ok(Self { expr, depth })
    }

    fn leaf(expr: Expr) -> Self {
        Self { expr, depth: 1 }
    }
}

#[derive(Clone, Copy)]
enum ContextNumeric {
    UInt,
    Narrow(NarrowInt),
    Wide(WideInt),
    Uint256,
    Float32,
}

fn numeric_context(kind: &Type) -> Option<(ContextNumeric, bool)> {
    let (kind, array) = match kind {
        Type::Array(item, _) => (item.as_ref(), true),
        kind => (kind, false),
    };
    Some((match kind {
        Type::UInt => ContextNumeric::UInt,
        Type::Narrow(kind) => ContextNumeric::Narrow(*kind),
        Type::Wide(kind) => ContextNumeric::Wide(*kind),
        Type::Uint256 => ContextNumeric::Uint256,
        Type::Float32 => ContextNumeric::Float32,
        _ => return None,
    }, array))
}

impl<'a> Parser<'a> {
    fn token_at(&self, at: usize) -> Token<'a> {
        self.tokens.get(at).map_or(Token::Eof, |token| token.token)
    }

    fn contextual_numeric_literal(
        &mut self,
        kind: ContextNumeric,
        recursion: usize,
    ) -> Result<Option<Measured>, SyntaxError> {
        let start = self.pos;
        let mut literal = start;
        while self.token_at(literal) == Token::Sym("(") {
            self.guard_depth(recursion + literal - start + 1, "expression")?;
            literal += 1;
        }
        let negative = matches!(kind, ContextNumeric::UInt | ContextNumeric::Narrow(_) | ContextNumeric::Wide(_) | ContextNumeric::Uint256 | ContextNumeric::Float32) && self.token_at(literal) == Token::Sym("-");
        let digits = literal + usize::from(negative);
        let mut end = digits + 1;
        for _ in start..literal {
            if self.token_at(end) != Token::Sym(")") {
                return Ok(None);
            }
            end += 1;
        }
        let next = self.token_at(end);
        let terminator = matches!(next, Token::Sym(";" | ")" | "," | ".." | "]"));
        if !terminator && binary(next).is_none() {
            return Ok(None);
        }
        if matches!(kind, ContextNumeric::Float32) {
            let Token::Float(_, raw) = self.token_at(digits) else {
                return Ok(None);
            };
            // Parse the source decimal directly to f32; casting an already
            // rounded f64 would double-round some halfway literals.
            let value = raw.parse::<f32>().ok().filter(|v| v.is_finite())
                .ok_or_else(|| error(self.tokens[digits].byte, "float32 literal must be finite"))?;
            self.pos = end;
            return Ok(Some(Measured::leaf(Expr::Float32(if negative { -value } else { value }))));
        }
        let magnitude = match self.token_at(digits) {
            Token::Int(value) => Some(ethnum::U256::new(value as u128)),
            Token::IntMinMagnitude => Some(ethnum::U256::from(i64::MIN.unsigned_abs())),
            Token::UIntMagnitude(value) => Some(ethnum::U256::from(value)),
            Token::WideMagnitude(value) => Some(ethnum::U256::new(value)),
            Token::Uint256Magnitude(value) => Some(value),
            Token::IntegerTooLarge => None,
            _ => return Ok(None),
        };
        let fail = |name| error(self.tokens[digits].byte, format!("integer literal out of {name} range"));
        let expr = match kind {
            ContextNumeric::UInt if negative => return Err(fail("uint64")),
            ContextNumeric::UInt => Expr::UInt(magnitude.and_then(|m|u64::try_from(m).ok()).ok_or_else(||fail("uint64"))?),
            ContextNumeric::Uint256 => {
                if negative {
                    return Err(fail("uint256"));
                }
                let (hi, lo) = magnitude.ok_or_else(|| fail("uint256"))?.into_words();
                Expr::Uint256(hi, lo)
            }
            ContextNumeric::Wide(tag) => {
                let max = match (tag, negative) {
                    (WideInt::I128, false) => i128::MAX as u128,
                    (WideInt::I128, true) => 1u128 << 127,
                    (WideInt::U128, false) => u128::MAX,
                    (WideInt::U128, true) => return Err(fail(tag.source_type())),
                };
                let magnitude=magnitude.and_then(|m|u128::try_from(m).ok()).filter(|&value|value<=max).ok_or_else(||fail(tag.source_type()))?;
                Expr::Wide(tag, if negative {0u128.wrapping_sub(magnitude)} else {magnitude})
            }

            ContextNumeric::Float32 => unreachable!("float32 handled before integer literals"),
            ContextNumeric::Narrow(tag) => {
                let value = magnitude
                    .and_then(|amount| i64::try_from(amount).ok())
                    .map(|amount| if negative { -amount } else { amount })
                    .filter(|&value| tag.admits(value) && !(negative && tag.unsigned()))
                    .ok_or_else(|| fail(tag.source_type()))?;
                Expr::Narrow(tag, value)
            }
        };
        self.pos = end;
        Ok(Some(Measured::leaf(expr)))
    }

    fn array_literal_parentheses(&self) -> Option<usize> {
        let start = self.pos;
        let mut literal = start;
        while self.token_at(literal) == Token::Sym("(") {
            literal += 1;
        }
        if self.token_at(literal) != Token::Sym("[") {
            return None;
        }
        let wrappers = literal - start;
        let mut depth = 1usize;
        for (i, spanned) in self.tokens.iter().enumerate().skip(literal + 1) {
            match spanned.token {
                Token::Sym("[") => depth += 1,
                Token::Sym("]") => {
                    depth -= 1;
                    if depth == 0 {
                        let after = i + 1;
                        return ((after..after + wrappers)
                            .all(|at| self.token_at(at) == Token::Sym(")"))
                            && self.token_at(after + wrappers) == Token::Sym(";"))
                            .then_some(wrappers);
                    }
                }
                _ => {}
            }
        }
        None
    }

    fn contextual_value(
        &mut self,
        integer: Option<(ContextNumeric, bool)>,
    ) -> Result<Expr, SyntaxError> {
        if let Some((kind, false)) = integer {
            return Ok(self.expr_with_numeric_context(1, 0, Some(kind))?.expr);
        }
        if let Some((kind, true)) = integer {
            if let Some(wrappers) = self.array_literal_parentheses() {
                self.guard_depth(wrappers, "expression")?;
                self.pos += wrappers;
                let byte = self.take().byte;
                let value = self.array_literal(byte, wrappers, Some(kind))?.expr;
                for _ in 0..wrappers {
                    self.sym(")")?;
                }
                return Ok(value);
            }
        }
        Ok(self.expr(1, 0)?.expr)
    }

    fn cursor(&self) -> Spanned<'a> {
        // The end token is never consumed, so repeated failed lookahead is safe.
        self.tokens[self.pos]
    }

    fn peek(&self) -> Token<'a> {
        self.cursor().token
    }

    fn next_token(&self) -> Token<'a> {
        self.tokens
            .get(self.pos + 1)
            .map_or(Token::Eof, |spanned| spanned.token)
    }

    fn range_since(&self, start: usize) -> TextRange {
        TextRange::from_offsets(start, self.tokens[self.pos - 1].end)
    }

    fn take(&mut self) -> Spanned<'a> {
        let spanned = self.cursor();
        if spanned.token != Token::Eof {
            self.pos += 1;
        }
        spanned
    }

    fn fail(&self, message: impl std::fmt::Display) -> SyntaxError {
        error(self.cursor().byte, message)
    }

    fn accept(&mut self, token: Token<'_>) -> bool {
        if self.peek() == token {
            self.take();
            true
        } else {
            false
        }
    }

    fn expect(&mut self, token: Token<'_>, what: &str) -> Result<(), SyntaxError> {
        if self.accept(token) {
            Ok(())
        } else {
            Err(self.fail(format!("expected {what}")))
        }
    }

    fn sym(&mut self, sym: &str) -> Result<(), SyntaxError> {
        self.expect(Token::Sym(sym), &format!("'{sym}'"))
    }

    fn finish_qualification(&mut self) -> Result<(), SyntaxError> {
        // Keep the existing two lexer entries and their budget, but a
        // qualification delimiter cannot be assembled across source trivia.
        let first = self.tokens[self.pos - 1];
        debug_assert_eq!(first.token, Token::Sym(":"));
        let second = self.cursor();
        if second.token == Token::Sym(":") && first.end != second.byte {
            return Err(error(second.byte, "qualification '::' must use adjacent colons"));
        }
        self.sym(":")
    }

    fn qualification(&mut self) -> Result<(), SyntaxError> {
        self.sym(":")?;
        self.finish_qualification()
    }

    fn name(&mut self) -> Result<String, SyntaxError> {
        let spanned = self.take();
        match spanned.token {
            Token::Name(name) if !reserved(name) => Ok(name.into()),
            Token::Name(name) => Err(error(
                spanned.byte,
                format!("reserved word '{name}' is not an identifier"),
            )),
            _ => Err(error(spanned.byte, "expected identifier")),
        }
    }

    /// A named type or match head. Dotted names are opt-in and may
    /// contain up to MAX_PATH_PARTS module components plus a member.
    fn scoped_name(&mut self) -> Result<String, SyntaxError> {
        let first = self.name()?;
        if self.scoped_exports.is_none() || self.peek() != Token::Sym(".") {
            return Ok(first);
        }
        let mut parts = vec![first];
        while self.accept(Token::Sym(".")) {
            if parts.len() > super::module_scope::MAX_PATH_PARTS {
                return Err(self.fail("scoped path exceeds module depth limit"));
            }
            parts.push(self.name()?);
        }
        if parts.iter().any(|name| !scoped_identifier(name)) {
            return Err(self.fail("invalid scoped name path"));
        }
        Ok(parts.join("."))
    }

    fn ty(&mut self) -> Result<Type, SyntaxError> {
        self.ty_at(0)
    }

    fn standard_type(&mut self, name: &str, depth: usize) -> Result<Type, SyntaxError> {
        if depth >= MAX_STANDARD_TYPE_DEPTH {
            return Err(self.fail(format!(
                "standard type nesting limit ({MAX_STANDARD_TYPE_DEPTH})"
            )));
        }
        self.sym("<")?;
        let first = Box::new(self.ty_at(depth + 1)?);
        let ty = if name == "Option" {
            Type::Option(first)
        } else {
            self.sym(",")?;
            Type::Result(first, Box::new(self.ty_at(depth + 1)?))
        };
        self.sym(">")?;
        Ok(ty)
    }

    fn nominal_type_name(&mut self) -> Result<String, SyntaxError> {
        let name = self.scoped_name()?;
        if self.peek() == Token::Sym("<") {
            self.nominal_application(&name)
        } else {
            Ok(name)
        }
    }

    fn reference_type(&mut self, exclusive: bool) -> Result<Type, SyntaxError> {
        let target = match self.peek() {
            Token::Name("Bytes") => Referent::Bytes,
            Token::Name(name) => {
                if let Some(place) = ScalarPlace::from_source(name) {
                    Referent::Scalar(place)
                } else {
                    return Ok(Type::RecordRef(self.nominal_type_name()?, exclusive));
                }
            }
            _ => return Ok(Type::RecordRef(self.nominal_type_name()?, exclusive)),
        };
        self.take();
        Ok(Type::reference_to(target, exclusive))
    }

    fn projected_type(&mut self) -> Result<Type, SyntaxError> {
        let at = self.take().byte; // '<'
        let concrete = match self.peek() {
            Token::Name(name) => ScalarPlace::from_source(name).map(ScalarPlace::source_type),
            _ => None,
        };
        let parameter = if concrete.is_some() {
            self.take();
            None
        } else {
            Some(self.name()?)
        };
        self.expect(Token::Name("as"), "'as' in associated type projection")?;
        let owner = self.scoped_name()?;
        self.sym(">")?;
        self.qualification()?;
        let member = self.name()?;
        if let Some(tag) = concrete {
            if !self.allows_concrete_projection {
                return Err(error(
                    at,
                    "concrete associated projections require an ordinary function or data declaration",
                ));
            }
            self.saw_concrete_projection = true;
            return Ok(Type::Named(super::associated::projection_name(
                tag, &owner, &member,
            )));
        }
        let parameter = parameter.expect("non-concrete projection has a parameter name");
        if self.scan_result_type {
            // Syntax only: the placeholder and its enclosing type will be
            // replaced by a reparse with the real bounds before returning.
            self.saw_result_projection = true;
            return Ok(Type::Int);
        }
        let mut proofs = self.projection_equalities.iter().filter(|eq| {
            eq.parameter == parameter && eq.trait_name == owner && eq.member == member
        });
        let Some(proof) = proofs.next() else {
            return Err(error(at, format!(
                "associated projection <{parameter} as {owner}>::{member} requires an explicit equality bound"
            )));
        };
        if proofs.next().is_some() {
            return Err(error(
                at,
                format!(
                "duplicate associated equality for projection <{parameter} as {owner}>::{member}"
            ),
            ));
        }
        Ok(proof.ty.clone())
    }

    fn vector_element(&mut self) -> Result<VectorElement, SyntaxError> {
        self.sym("<")?;
        let item = self.take();
        let kind = match item.token {
            Token::Name("int" | "int64") => VectorElement::Int,
            Token::Name("uint" | "uint64") => VectorElement::UInt,
            Token::Name("float64") => VectorElement::Float,
            Token::Name("float32") => VectorElement::Float32,
            Token::Name("bool") => VectorElement::Bool,
            Token::Name("char") => VectorElement::Char,
            Token::Name(name) => NarrowInt::from_source(name).map(VectorElement::Narrow)
                .ok_or_else(|| error(item.byte, "Vec element must be a supported scalar fitting one 64-bit storage word"))?,
            _ => return Err(error(item.byte, "Vec element must be a supported scalar fitting one 64-bit storage word")),
        };
        self.sym(">")?;
        Ok(kind)
    }

    fn ty_at(&mut self, depth: usize) -> Result<Type, SyntaxError> {
        let wide = match self.peek() {
            Token::Name(word) => WideInt::from_source(word),
            _ => None,
        };
        let narrow = match self.peek() {
            Token::Name(word) => NarrowInt::from_source(word),
            _ => None,
        };
        let element = if self.peek() == Token::Sym("<") {
            self.projected_type()?
        } else if let Token::Name(name @ ("Option" | "Result")) = self.peek() {
            self.take();
            self.standard_type(name, depth)?
        } else if self.accept(Token::Name("own")) {
            self.expect(Token::Name("Bytes"), "'Bytes' after 'own'")?;
            Type::OwnBytes
        } else if self.accept(Token::Name("ref")) {
            self.reference_type(false)?
        } else if self.accept(Token::Name("mut")) {
            self.expect(Token::Name("ref"), "'ref' after 'mut' in type annotation")?;
            self.reference_type(true)?
        } else if self.accept(Token::Name("int")) || self.accept(Token::Name("int64")) {
            Type::Int
        } else if self.accept(Token::Name("uint")) || self.accept(Token::Name("uint64")) {
            Type::UInt
        } else if self.accept(Token::Name("uint256")) {
            Type::Uint256
        } else if let Some(kind) = wide {
            self.take();
            Type::Wide(kind)
        } else if let Some(kind) = narrow {
            self.take();
            Type::Narrow(kind)
        } else if self.accept(Token::Name("float32")) {
            Type::Float32
        } else if self.accept(Token::Name("float64")) {
            Type::Float
        } else if self.accept(Token::Name("bool")) {
            Type::Bool
        } else if self.accept(Token::Name("LoopbackTcpCap")) {
            Type::LoopbackTcpCap
        } else if self.accept(Token::Name("StorageReadCap")) {
            Type::StorageReadCap
        } else if self.accept(Token::Name("CastError")) {
            Type::CastError
        } else if self.accept(Token::Name("void")) {
            Type::Void
        } else if self.accept(Token::Name("never")) {
            Type::Never
        } else if self.accept(Token::Name("char")) {
            Type::Char
        } else if self.accept(Token::Name("Tuple")) {
            if depth >= MAX_STANDARD_TYPE_DEPTH {
                return Err(self.fail("tuple type nesting limit (16)"));
            }
            self.sym("<")?;
            Type::Tuple(self.separated(MAX_TUPLE_ITEMS, ">", "tuple type items", false,
                                     |parser| parser.ty_at(depth + 1))?)
        } else if self.accept(Token::Name("Vec")) {
            Type::Vector(self.vector_element()?)
        } else if self.accept(Token::Name("IntVec")) {
            Type::IntVec
        } else if self.accept(Token::Name("IntMap")) {
            Type::IntMap
        } else if self.accept(Token::Name("Bytes")) {
            Type::Bytes
        } else if self.accept(Token::Name("string")) {
            Type::Text
        } else if self.accept(Token::Name("Json")) {
            Type::Json
        } else if self.accept(Token::Name("IntResult")) {
            Type::IntResult
        } else if self.accept(Token::Name("BytesResult")) {
            Type::BytesResult
        } else {
            Type::Named(self.nominal_type_name()?)
        };
        if !self.accept(Token::Sym("[")) {
            return Ok(element);
        }
        let length = self.take();
        match length.token {
            Token::Int(n) if (1..=64).contains(&n) => {
                self.sym("]")?;
                Ok(Type::Array(Box::new(element), n as usize))
            }
            _ => Err(error(
                length.byte,
                "array length must be a decimal integer in 1..=64",
            )),
        }
    }

    fn nominal_application(&mut self, name: &str) -> Result<String, SyntaxError> {
        let (signature, pending) = self.scalar_type_arguments(
            generic_records::MAX_PARAMS,
            "maximum two generic type arguments",
        )?;
        Ok(if pending {
            super::associated::pending_nominal(name, &signature)
        } else {
            generic_records::application(name, &signature)
        })
    }

    fn scalar_type_arguments(
        &mut self,
        maximum: usize,
        limit: &str,
    ) -> Result<(String, bool), SyntaxError> {
        self.sym("<")?;
        use std::borrow::Cow;
        let mut args = Vec::new();
        let mut pending = false;
        loop {
            let byte = self.cursor().byte;
            let scalar = || error(byte, "generic type arguments must be ordinary scalars");
            let arg = if self.peek() == Token::Sym("<") {
                let ty = self.projected_type()?;
                if let Type::Named(encoded) = ty {
                    pending = true;
                    Cow::Owned(encoded)
                } else {
                    Cow::Borrowed(scalar_tag(&ty).ok_or_else(scalar)?)
                }
            } else {
                let Token::Name(name) = self.take().token else {
                    return Err(scalar());
                };
                Cow::Borrowed(
                    ScalarPlace::from_source(name).map(ScalarPlace::source_type).ok_or_else(scalar)?
                )
            };
            args.push(arg);
            if self.accept(Token::Sym(">")) {
                return Ok((args.join(","), pending));
            }
            if args.len() == maximum {
                return Err(self.fail(limit));
            }
            self.sym(",")?;
        }
    }

    fn named_place_end(&self) -> Option<usize> {
        if !matches!(self.peek(), Token::Name(name) if !reserved(name)) {
            return None;
        }
        // Stop at the end of the contiguous path before deciding. A scoped
        // type in a declaration can have more components than a place.
        let mut next = self.pos + 1;
        while matches!(
            (self.tokens.get(next), self.tokens.get(next + 1)),
            (Some(dot), Some(member)) if dot.token == Token::Sym(".")
                && matches!(member.token, Token::Name(_))
        ) {
            next += 2;
        }
        Some(next)
    }

    fn looks_like_index_assignment(&self) -> bool {
        let Some(open) = self.named_place_end() else {
            return false;
        };
        if !self
            .tokens
            .get(open)
            .is_some_and(|t| t.token == Token::Sym("["))
        {
            return false;
        }
        let mut depth = 1_usize;
        for (i, item) in self.tokens.iter().enumerate().skip(open + 1) {
            match item.token {
                Token::Sym("[") => depth += 1,
                Token::Sym("]") => {
                    depth -= 1;
                    if depth == 0 {
                        return self
                            .tokens
                            .get(i + 1)
                            .and_then(|next| assignment(next.token))
                            .is_some();
                    }
                }
                Token::Sym(";") | Token::Eof => return false,
                _ => {}
            }
        }
        false
    }

    fn type_params(&mut self) -> Result<TypeParameters, SyntaxError> {
        let mut params = TypeParameters::default();
        if !self.accept(Token::Sym("<")) {
            return Ok(params);
        }
        loop {
            let at = self.cursor().byte;
            if params.names.len() == MAX_TYPE_PARAMS {
                return Err(error(
                    at,
                    format!("at most {MAX_TYPE_PARAMS} type parameters are supported"),
                ));
            }
            let name = self.name()?;
            if params.names.contains(&name) {
                return Err(error(at, format!("duplicate type parameter '{name}'")));
            }
            if self.accept(Token::Sym(":")) {
                for count in 0..=MAX_DIRECT_TRAIT_OBLIGATIONS {
                    if count == MAX_DIRECT_TRAIT_OBLIGATIONS {
                        return Err(self.fail(format!(
                            "maximum {MAX_DIRECT_TRAIT_OBLIGATIONS} bounds per type parameter"
                        )));
                    }
                    let bound = self.scoped_name()?;
                    if self.accept(Token::Sym("<")) {
                        for i in 0..=MAX_ASSOC_EQUALITIES {
                            if i == MAX_ASSOC_EQUALITIES {
                                return Err(self.fail(format!("maximum {MAX_ASSOC_EQUALITIES} associated equalities per bound")));
                            }
                            let member = self.name()?;
                            self.sym("=")?;
                            let ty = self.ty()?;
                            if scalar_tag(&ty).is_none() {
                                return Err(
                                    self.fail("associated equality requires an ordinary scalar")
                                );
                            }
                            params.equalities.push(BoundEquality {
                                parameter: name.clone(),
                                trait_name: bound.clone(),
                                member,
                                ty,
                            });
                            if self.accept(Token::Sym(">")) {
                                break;
                            }
                            self.expect(Token::Sym(","), "',' or '>' after associated equality")?;
                        }
                    }
                    params.bounds.push((name.clone(), bound));
                    if !self.accept(Token::Sym("+")) {
                        break;
                    }
                }
            }
            params.names.push(name);
            if self.accept(Token::Sym(">")) {
                return Ok(params);
            }
            self.expect(Token::Sym(","), "',' or '>' after type parameter")?;
        }
    }

    fn trait_list(&mut self, label: &str) -> Result<Vec<String>, SyntaxError> {
        let mut traits = Vec::new();
        loop {
            if traits.len() == MAX_DIRECT_TRAIT_OBLIGATIONS {
                return Err(self.fail(format!("maximum {MAX_DIRECT_TRAIT_OBLIGATIONS} {label}")));
            }
            traits.push(self.scoped_name()?);
            if !self.accept(Token::Sym("+")) {
                return Ok(traits);
            }
        }
    }

    fn program(&mut self) -> Result<Program, SyntaxError> {
        let mut structs = Vec::new();
        let mut enums = Vec::new();
        let mut functions = Vec::new();
        let mut traits = Vec::new();
        let mut trait_parents = Vec::new();
        let mut impls = Vec::new();
        let mut static_methods = Vec::new();
        let mut associated_types = Vec::new();
        while self.peek() != Token::Eof {
            // A scoped function may carry one visibility modifier and one
            // purity modifier, in either order. Never reinterpret visibility
            // in a legacy flat module, where exports are not enforced.
            let mut visibility = None;
            let mut pure = false;
            loop {
                match self.peek() {
                    Token::Name(word @ ("pub" | "private")) if self.scoped_exports.is_some() => {
                        if visibility.is_some() {
                            return Err(self.fail("duplicate or conflicting visibility modifier"));
                        }
                        visibility = Some(word);
                        self.take();
                    }
                    Token::Name("pure") => {
                        if pure {
                            return Err(self.fail("duplicate pure modifier"));
                        }
                        pure = true;
                        self.take();
                    }
                    _ => break,
                }
            }
            if pure
                && matches!(
                    self.peek(),
                    Token::Name("impl" | "trait" | "struct" | "enum")
                )
            {
                return Err(self.fail("pure modifier requires a function"));
            }
            let public = visibility == Some("pub");
            if let Some(word) = visibility {
                if self.peek() == Token::Name("impl") {
                    return Err(
                        self.fail(format!("trait implementations cannot be declared {word}"))
                    );
                }
            }
            if self.accept(Token::Name("trait")) {
                let name = self.name()?;
                if let Some(exports) = self.scoped_exports.as_mut().filter(|_| public) {
                    exports.insert(name.clone());
                }
                if self.accept(Token::Sym(":")) {
                    for parent in self.trait_list("direct supertraits")? {
                        trait_parents.push((name.clone(), parent));
                    }
                }
                self.sym("{")?;
                let mut count = 0;
                let mut type_count = 0;
                while !self.accept(Token::Sym("}")) {
                    if self.accept(Token::Name("type")) {
                        if type_count >= 16 {
                            return Err(self.fail("maximum 16 associated types per trait"));
                        }
                        type_count += 1;
                        let item = self.name()?;
                        self.sym(";")?;
                        associated_types.push(AssociatedType {
                            trait_name: name.clone(),
                            name: item,
                        });
                        continue;
                    }
                    let pure = self.accept(Token::Name("pure"));
                    self.expect(Token::Name("static"), "'static', 'type' or '}' in trait")?;
                    let (ret, method, params) = self.static_signature(true)?;
                    if count >= 16 {
                        return Err(self.fail("maximum 16 trait methods"));
                    }
                    count += 1;
                    let default_body = if self.accept(Token::Sym(";")) {
                        None
                    } else {
                        self.in_default = true;
                        self.numeric_return = match &ret {
                            StaticType::Concrete(ty) => numeric_context(ty),
                            _ => None,
                        };
                        let body = self.static_method_body(&params)?;
                        self.numeric_return = None;
                        self.in_default = false;
                        Some(body)
                    };
                    static_methods.push(StaticSignature {
                        pure,
                        trait_name: name.clone(),
                        method,
                        ret,
                        params,
                        default_body,
                        source_file: None,
                    });
                }
                traits.push(name);
            } else if self.accept(Token::Name("impl")) {
                let trait_name = self.scoped_name()?;
                self.expect(Token::Name("for"), "'for'")?;
                let ty = self.ty()?;
                self.sym("{")?;
                let mut methods = Vec::new();
                let mut bindings = Vec::new();
                while !self.accept(Token::Sym("}")) {
                    if self.accept(Token::Name("type")) {
                        if bindings.len() >= 16 {
                            return Err(self.fail("maximum 16 associated type bindings per impl"));
                        }
                        let item = self.name()?;
                        self.sym("=")?;
                        let binding = self.ty()?;
                        if scalar_tag(&binding).is_none() {
                            return Err(
                                self.fail("associated type binding requires an ordinary scalar")
                            );
                        }
                        self.sym(";")?;
                        bindings.push((item, binding));
                        continue;
                    }
                    self.expect(Token::Name("static"), "'static', 'type' or '}' in impl")?;
                    let (ret, method, params) = self.static_signature(false)?;
                    if methods.len() >= 16 {
                        return Err(self.fail("maximum 16 trait methods"));
                    }
                    let name = method_symbol(&trait_name, &ty, &method)
                        .ok_or_else(|| self.fail("static impl requires scalar target"))?;
                    let concrete = |kind: StaticType| match kind {
                        StaticType::Concrete(t) => t,
                        _ => unreachable!("impl signature parser accepts only concrete types"),
                    };
                    let ret = concrete(ret);
                    self.numeric_return = numeric_context(&ret);
                    let body = self.static_method_body(&params)?;
                    self.numeric_return = None;
                    functions.push(Function {
                        pure: false,
                        name,
                        type_params: Vec::new(),
                        type_bounds: Vec::new(),
                        bound_equalities: Vec::new(),
                        has_concrete_projections: false,
                        params: params
                            .into_iter()
                            .map(|(ty, name)| (concrete(ty), name))
                            .collect(),
                        ret,
                        return_borrow: None,
                        source_file: None,
                        body,
                    });
                    methods.push(method);
                }
                impls.push(TraitImpl {
                    trait_name,
                    ty,
                    methods,
                    associated_types: bindings,
                });
            } else if self.accept(Token::Name("enum")) {
                let declaration = self.enumeration()?;
                if let Some(exports) = self.scoped_exports.as_mut().filter(|_| public) {
                    exports.insert(declaration.name.clone());
                }
                enums.push(declaration);
            } else if self.accept(Token::Name("struct")) {
                let name = self.name()?;
                let TypeParameters {
                    names: type_params,
                    bounds,
                    ..
                } = self.type_params()?;
                if type_params.len() > generic_records::MAX_PARAMS || !bounds.is_empty() {
                    return Err(
                        self.fail("generic records accept one or two unbounded type parameters")
                    );
                }
                if let Some(exports) = self.scoped_exports.as_mut().filter(|_| public) {
                    exports.insert(name.clone());
                }
                self.sym("{")?;
                let mut fields = Vec::new();
                self.allows_concrete_projection = true;
                self.saw_concrete_projection = false;
                while !self.accept(Token::Sym("}")) {
                    let ty = self.ty()?;
                    let field = self.name()?;
                    self.sym(";")?;
                    fields.push((ty, field));
                }
                self.allows_concrete_projection = false;
                structs.push(StructDef {
                    name,
                    type_params,
                    has_concrete_projections: self.saw_concrete_projection,
                    fields,
                });
            } else {
                let result_start = self.pos;
                self.allows_concrete_projection = true;
                self.saw_concrete_projection = false;
                self.scan_result_type = true;
                self.saw_result_projection = false;
                let ret = self.ty()?;
                self.scan_result_type = false;
                let name = self.name()?;
                if let Some(exports) = self.scoped_exports.as_mut().filter(|_| public) {
                    exports.insert(name.clone());
                }
                let TypeParameters {
                    names: type_params,
                    bounds: type_bounds,
                    equalities: bound_equalities,
                } = self.type_params()?;
                self.projection_equalities = bound_equalities;
                let ret = if self.saw_result_projection {
                    let after_bounds = self.pos;
                    self.pos = result_start;
                    let normalized = self.ty()?;
                    self.pos = after_bounds;
                    normalized
                } else {
                    ret
                };
                self.sym("(")?;
                let mut params = Vec::new();
                if self.peek() != Token::Sym(")") {
                    loop {
                        params.push((self.ty()?, self.name()?));
                        if !self.accept(Token::Sym(",")) {
                            break;
                        }
                    }
                }
                self.sym(")")?;
                let return_borrow = if self.accept(Token::Name("from")) {
                    let mut origin = self.name()?;
                    for part in
                        self.ownership_path("return origin path exceeds the 8-field limit")?
                    {
                        origin.push('.');
                        origin.push_str(&part);
                    }
                    Some(origin)
                } else {
                    None
                };
                self.numeric_return = numeric_context(&ret);
                let body = self.block_with_bindings(0, params.iter().map(|(ty, name)| (name.as_str(), Some(ty))))?;
                self.numeric_return = None;
                let bound_equalities = std::mem::take(&mut self.projection_equalities);
                self.allows_concrete_projection = false;
                functions.push(Function {
                    pure,
                    name,
                    type_params,
                    type_bounds,
                    bound_equalities,
                    has_concrete_projections: self.saw_concrete_projection,
                    params,
                    ret,
                    return_borrow,
                    source_file: None,
                    body,
                });
            }
        }
        Ok(Program {
            record_templates: Vec::new(),
            enum_templates: Vec::new(),
            structs,
            enums,
            static_methods,
            associated_types,
            functions,
            traits,
            trait_parents,
            impls,
        })
    }

    fn separated<T>(
        &mut self,
        limit: usize,
        stop: &str,
        label: &str,
        trailing: bool,
        mut parse: impl FnMut(&mut Self) -> Result<T, SyntaxError>,
    ) -> Result<Vec<T>, SyntaxError> {
        let mut result = Vec::new();
        loop {
            if result.len() >= limit {
                return Err(self.fail(format!("too many {label} (max {limit})")));
            }
            result.push(parse(self)?);
            if self.accept(Token::Sym(stop)) {
                break;
            }
            self.sym(",")?;
            if trailing && self.accept(Token::Sym(stop)) {
                break;
            }
        }
        Ok(result)
    }

    fn enumeration(&mut self) -> Result<EnumDef, SyntaxError> {
        let name = self.name()?;
        let TypeParameters {
            names: type_params,
            bounds,
            ..
        } = self.type_params()?;
        if type_params.len() > generic_records::MAX_PARAMS || !bounds.is_empty() {
            return Err(self.fail("generic enums accept one or two unbounded type parameters"));
        }
        self.sym("{")?;
        self.allows_concrete_projection = true;
        self.saw_concrete_projection = false;
        let variants = self.separated(MAX_VARIANTS, "}", "enum variants", true, |p| {
            let name = p.name()?;
            let payloads = if p.accept(Token::Sym("(")) {
                p.separated(MAX_PAYLOADS, ")", "enum payload types", false, Self::ty)?
            } else {
                Vec::new()
            };
            Ok((name, payloads))
        })?;
        self.allows_concrete_projection = false;
        Ok(EnumDef {
            name,
            type_params,
            has_concrete_projections: self.saw_concrete_projection,
            variants,
        })
    }

    fn bool_match_statement(&mut self, value: Expr, cond_range: TextRange, depth: usize) -> Result<Stmt, SyntaxError> {
        let mut yes = None;
        let mut no = None;
        let at = self.cursor().byte;
        let arms = self.separated(2, "}", "Boolean match arms", true, |p| {
            let label = p.take();
            p.sym("=>")?;
            Ok((label, p.block(depth + 1)?))
        })?;
        for (i, (label, body)) in arms.into_iter().enumerate() {
            let target = match label.token {
                Token::Name("true") => &mut yes,
                Token::Name("false") => &mut no,
                Token::Name("_") if i == 1 => {
                    if yes.is_some() {
                        &mut no
                    } else {
                        &mut yes
                    }
                }
                _ => {
                    return Err(error(
                        label.byte,
                        "expected true, false, or a final '_' in Boolean match",
                    ))
                }
            };
            if target.is_some() {
                return Err(error(label.byte, "duplicate Boolean match label"));
            }
            *target = Some(body);
        }
        let (Some(yes), Some(no)) = (yes, no) else {
            return Err(error(at, "Boolean match must cover true and false"));
        };
        Ok(Stmt::If { cond: value, cond_range, yes, no })
    }

    fn genesis_int_match_statement(&mut self, value: Expr, range: TextRange, depth: usize) -> Result<Stmt, SyntaxError> {
        let at = self.cursor().byte;
        self.genesis_match_count += 1;
        if self.genesis_match_count > 8 {
            return Err(error(at, "Genesis integer match count exceeds 8"));
        }
        // Generated names are inaccessible in source and deterministically
        // collision-checked before revealing them to the ordinary checker.
        let public_name = format!("dur_genesis_match_{at}");
        if self.tokens.iter().any(|t| matches!(t.token, Token::Name(n) if n==public_name)) {
            return Err(error(at,"Genesis integer match temporary name collision"));
        }
        let hidden = format!("@match:{public_name}");
        let arms = self.separated(9, "}", "Genesis integer match arms", true, |p| {
            let label = p.take();
            let value = match label.token {
                Token::Name("_") => None,
                Token::Int(n) => Some(n),
                Token::Sym("-") => match p.take().token {
                    Token::Int(n) => Some(-n),
                    Token::IntMinMagnitude => Some(i64::MIN),
                    _ => return Err(error(label.byte,"Genesis integer match requires signed i64 literal")),
                },
                _ => return Err(error(label.byte,"Genesis integer match requires signed i64 literal or final '_'")),
            };
            p.sym("=>")?;
            let body = p.block(depth+1)?;
            Ok((label.byte,value,body))
        })?;
        let mut seen = BTreeSet::new();
        let mut literals = Vec::new();
        let mut fallback = None;
        for (byte,label,body) in arms {
            if fallback.is_some() {return Err(error(byte,"Genesis integer match default must be last"));}
            if let Some(n)=label {
                if !seen.insert(n) {return Err(error(byte,"duplicate Genesis integer match literal"));}
                literals.push((n,body));
            } else { fallback=Some(body); }
        }
        let mut tail=fallback.ok_or_else(||error(at,"Genesis integer match requires final '_'"))?;
        if literals.is_empty() || literals.len()>8 {
            return Err(error(at,"Genesis integer match requires 1..8 literal arms"));
        }
        for (n,body) in literals.into_iter().rev() {
            // Negative literal syntax matches ordinary parsing/recovery.
            let literal=if n<0 && n!=i64::MIN {Expr::Unary(Unary::Neg,Box::new(Expr::Int(-n)))} else {Expr::Int(n)};
            tail=vec![Stmt::If{cond:Expr::Binary(Binary::Eq,Box::new(Expr::Name(hidden.clone(),range)),Box::new(literal)),cond_range:range,yes:body,no:tail}];
        }
        Ok(Stmt::Block(vec![Stmt::Let{mutable:false,ty:Type::Int,name:hidden,value,initializer_range:range,binding_range:range},tail.pop().expect("at least one literal")]))
    }

    fn match_statement(&mut self, depth: usize) -> Result<Stmt, SyntaxError> {
        let (value, range) = self.condition()?;
        self.sym("{")?;
        if matches!(self.peek(), Token::Name("true" | "false")) {
            return self.bool_match_statement(value, range, depth);
        }
        if self.genesis_integer_match && matches!(self.peek(),Token::Int(_) | Token::Sym("-")) {
            return self.genesis_int_match_statement(value,range,depth);
        }
        let arms = self.separated(MAX_VARIANTS, "}", "match arms", true, |p| {
            if p.peek() == Token::Name("_") && p.next_token() == Token::Sym("=>") {
                p.take();
                p.take();
                return Ok(MatchArm {
                    enum_name: String::new(),
                    variant: String::new(),
                    bindings: Vec::new(),
                    body: p.block(depth + 1)?,
                });
            }
            let enum_name = p.scoped_name()?;
            let enum_name = if p.peek() == Token::Sym("<") {
                p.nominal_application(&enum_name)?
            } else {
                enum_name
            };
            p.qualification()?;
            let variant = p.name()?;
            let bindings = if p.accept(Token::Sym("(")) {
                p.separated(MAX_PAYLOADS, ")", "match bindings", false, Self::name)?
            } else {
                Vec::new()
            };
            p.sym("=>")?;
            let body = p.block_with_bindings(depth + 1, bindings.iter().map(String::as_str).filter(|&name| name != "_").map(|name| (name, None)))?;
            Ok(MatchArm {
                enum_name,
                variant,
                bindings,
                body,
            })
        })?;
        Ok(Stmt::Match { value, arms })
    }

    fn static_type(
        &mut self,
        allow_self: bool,
        receiver: bool,
        error: &str,
    ) -> Result<StaticType, SyntaxError> {
        if allow_self && receiver && matches!(self.peek(), Token::Name("ref" | "mut")) {
            let exclusive = self.accept(Token::Name("mut"));
            self.expect(Token::Name("ref"), "'ref' in borrowed static receiver")?;
            self.expect(Token::Name("Self"), "'Self' in borrowed static receiver")?;
            return Ok(StaticType::SelfRef(exclusive));
        }
        if allow_self && self.accept(Token::Name("Self")) {
            if self.accept(Token::Sym(":")) {
                self.finish_qualification()?;
                return Ok(StaticType::Associated(self.name()?));
            }
            return Ok(StaticType::SelfType);
        }
        let ty = self.ty()?;
        let concrete_receiver = !allow_self && receiver && matches!(ty, Type::ScalarRef(..));
        if scalar_tag(&ty).is_none() && !concrete_receiver {
            return Err(self.fail(error));
        }
        Ok(StaticType::Concrete(ty))
    }

    fn static_signature(&mut self, allow_self: bool) -> Result<ParsedMethod, SyntaxError> {
        let ret = self.static_type(allow_self, false, "unsupported static method result type")?;
        let method = self.name()?;
        self.sym("(")?;
        let mut params: Vec<(StaticType, String)> = Vec::new();
        loop {
            let receiver = params.is_empty();
            let ty = self.static_type(
                allow_self,
                receiver,
                "unsupported static method parameter type",
            )?;
            if allow_self
                && receiver
                && !matches!(ty, StaticType::SelfType | StaticType::SelfRef(_))
            {
                return Err(self
                    .fail("first static trait parameter must be Self, ref Self or mut ref Self"));
            }
            if params.len() >= 8 {
                return Err(self.fail("maximum 8 static method parameters"));
            }
            let name = self.name()?;
            if params.iter().any(|(_, n)| n == &name) {
                return Err(self.fail("duplicate static method parameter"));
            }
            params.push((ty, name));
            if !self.accept(Token::Sym(",")) {
                break;
            }
        }
        self.sym(")")?;
        Ok((ret, method, params))
    }

    fn guard_depth(&self, depth: usize, what: &str) -> Result<(), SyntaxError> {
        if depth >= MAX_DEPTH {
            return Err(self.fail(format!("{what} nesting limit (64)")));
        }
        Ok(())
    }

    fn block(&mut self, depth: usize) -> Result<Vec<Stmt>, SyntaxError> {
        self.block_with_bindings(depth, std::iter::empty())
    }

    fn block_with_bindings<'b>(
        &mut self,
        depth: usize,
        bindings: impl IntoIterator<Item = (&'b str, Option<&'b Type>)>,
    ) -> Result<Vec<Stmt>, SyntaxError> {
        self.guard_depth(depth, "block")?;
        self.sym("{")?;
        if self.track_bindings {
            self.binding_scopes.push(
                bindings
                    .into_iter()
                    .map(|(name, ty)| (name.to_owned(), ty.map_or_else(ParsedBinding::default, ParsedBinding::annotated)))
                    .collect(),
            );
        }
        let parsed = (|| {
            let mut body = Vec::new();
            while !self.accept(Token::Sym("}")) {
                if self.peek() == Token::Eof {
                    return Err(self.fail("expected '}' to close block"));
                }
                body.push(self.statement(depth)?);
            }
            Ok(body)
        })();
        if self.track_bindings {
            self.binding_scopes.pop();
        }
        parsed
    }

    fn bind(&mut self, name: &str, binding: ParsedBinding) {
        if self.track_bindings {
            self.binding_scopes
                .last_mut()
                .expect("local binding is always parsed inside a block")
                .insert(name.to_string(), binding);
        }
    }

    fn binding(&self, name: &str) -> ParsedBinding {
        self.binding_scopes.iter().rev()
            .find_map(|scope| scope.get(name).copied())
            .unwrap_or_default()
    }

    fn static_method_body(
        &mut self,
        params: &[(StaticType, String)],
    ) -> Result<Vec<Stmt>, SyntaxError> {
        self.block_with_bindings(
            0,
            params.iter().map(|(ty, name)| {
                let ty = match ty {
                    StaticType::Concrete(ty) => Some(ty),
                    _ => None,
                };
                (name.as_str(), ty)
            }),
        )
    }

    // Distinct from legacy `const`, which is eagerly evaluated by the parser
    // and does not permit calls. Genesis resolves these markers only after
    // constructing the complete checked typed module.
    fn genesis_comptime_statement(&mut self) -> Result<Stmt, SyntaxError> {
        let at=self.cursor().byte;
        let ty=match self.take().token {
            Token::Name("int" | "int64")=>Type::Int,
            Token::Name("bool")=>Type::Bool,
            _=>return Err(error(at,"Genesis comptime requires explicit scalar type")),
        };
        let start=self.cursor().byte;
        let name=self.name()?;
        let binding_range=self.range_since(start);
        self.sym("=")?;
        let start=self.cursor().byte;
        let expr=self.expr(1,0)?.expr;
        let initializer_range=self.range_since(start);
        self.sym(";")?;
        self.bind(&name, ParsedBinding::default());
        Ok(Stmt::Let{mutable:false,ty,name,value:Expr::Call("@comptime".into(),vec![expr],initializer_range),initializer_range,binding_range})
    }

    fn constant_statement(&mut self) -> Result<Stmt, SyntaxError> {
        let start = self.cursor().byte;
        let explicit_type = match self.take().token {
            Token::Name("auto") => None,
            Token::Name("int" | "int64") => Some(Type::Int),
            Token::Name("bool") => Some(Type::Bool),
            Token::Name("char") => Some(Type::Char),
            Token::Name("float32") => Some(Type::Float32),
            Token::Name("float64") => Some(Type::Float),
            Token::Name("uint" | "uint64") => Some(Type::UInt),
            Token::Name("uint256") => Some(Type::Uint256),
            Token::Name(name) if WideInt::from_source(name).is_some() => {
                Some(Type::Wide(WideInt::from_source(name).expect("wide integer spelling")))
            }
            Token::Name(name) if NarrowInt::from_source(name).is_some() => {
                Some(Type::Narrow(NarrowInt::from_source(name).expect("narrow integer spelling")))
            }
            _ => return Err(error(start, "const local type must be a supported ordinary scalar")),
        };
        let name_start = self.cursor().byte;
        let name = self.name()?;
        let binding_range = self.range_since(name_start);
        self.sym("=")?;
        let at = self.cursor().byte;
        let context = explicit_type.as_ref().and_then(numeric_context).map(|(kind, _)| kind);
        let expr = self.expr_with_numeric_context(1, 0, context)?.expr;
        let initializer_range = self.range_since(at);
        self.sym(";")?;
        let resolver = |ident: &str| {
            self.binding_scopes
                .iter()
                .rev()
                .find_map(|scope| scope.get(ident))
                .and_then(|binding| binding.constant)
        };
        // Apply constant-subset and static type rules before executing
        // arithmetic; this also checks short-circuited operands.
        let typed = constant::evaluate(&expr, &resolver, false)
            .map_err(|why| error(at, format!("const initializer: {why}")))?;
        let ty = explicit_type.unwrap_or_else(|| typed.ty());
        if typed.ty() != ty {
            return Err(error(
                at,
                format!(
                    "const initializer must have type {ty:?}, found {:?}",
                    typed.ty()
                ),
            ));
        }
        let value = constant::evaluate(&expr, &resolver, true)
            .map_err(|why| error(at, format!("const initializer: {why}")))?;
        self.bind(&name, ParsedBinding { constant: Some(value), ..ParsedBinding::default() });
        Ok(Stmt::Let {
            mutable: false,
            ty,
            name,
            value: value.expression(),
            initializer_range,
            binding_range,
        })
    }

    fn condition(&mut self) -> Result<(Expr, TextRange), SyntaxError> {
        self.sym("(")?;
        let start = self.cursor().byte;
        let cond = self.expr(1, 0)?.expr;
        let range = self.range_since(start);
        self.sym(")")?;
        Ok((cond, range))
    }

    fn if_after_keyword(&mut self, depth: usize) -> Result<Stmt, SyntaxError> {
        self.guard_depth(depth, "if")?;
        let (cond, cond_range) = self.condition()?;
        let yes = self.block(depth + 1)?;
        let no = if self.accept(Token::Name("else")) {
            if self.accept(Token::Name("if")) {
                vec![self.if_after_keyword(depth + 1)?]
            } else {
                self.block(depth + 1)?
            }
        } else {
            Vec::new()
        };
        Ok(Stmt::If { cond, cond_range, yes, no })
    }

    fn looks_like_field_assignment(&self) -> bool {
        self.named_place_end()
            .filter(|&next| next != self.pos + 1)
            .and_then(|next| self.tokens.get(next))
            .and_then(|token| assignment(token.token))
            .is_some()
    }

    fn ownership_path(&mut self, error: &str) -> Result<Vec<String>, SyntaxError> {
        let mut path = Vec::new();
        while self.accept(Token::Sym(".")) {
            if path.len() == MAX_RECORD_DEPTH {
                return Err(self.fail(error));
            }
            path.push(self.name()?);
        }
        Ok(path)
    }

    fn range_for(&mut self, depth: usize, at: usize) -> Result<Stmt, SyntaxError> {
        self.sym("(")?;
        let at_ty = self.cursor();
        let kind = match self.take().token {
            Token::Name("int" | "int64") => Type::Int,
            Token::Name("uint" | "uint64") => Type::UInt,
            Token::Name("uint256") => Type::Uint256,
            Token::Name(word) if NarrowInt::from_source(word).is_some() => {
                Type::Narrow(NarrowInt::from_source(word).expect("tested narrow type"))
            }
            Token::Name(word) if WideInt::from_source(word).is_some() => {
                Type::Wide(WideInt::from_source(word).expect("tested wide type"))
            }
            _ => return Err(error(at_ty.byte, "for range binding must be an ordinary integer type")),
        };
        let context = numeric_context(&kind).map(|(width, _)| width);
        let step = match kind {
            Type::Int => Expr::Int(1),
            Type::UInt => Expr::UInt(1),
            Type::Narrow(width) => Expr::Narrow(width, 1),
            Type::Wide(width) => Expr::Wide(width, 1),
            Type::Uint256 => Expr::Uint256(0, 1),
            _ => unreachable!("checked integer range"),
        };
        let name_start = self.cursor().byte;
        let name = self.name()?;
        let binding_range = self.range_since(name_start);
        self.expect(Token::Name("in"), "'in' after for range binding")?;
        let start = self.cursor().byte;
        let initial = self.expr_with_numeric_context(1, 0, context)?.expr;
        let initial_range = self.range_since(start);
        self.sym("..")?;
        let start = self.cursor().byte;
        let bound = self.expr_with_numeric_context(1, 0, context)?.expr;
        let bound_range = self.range_since(start);
        self.sym(")")?;
        let span = self.range_since(at);
        let mut source = self.block_with_bindings(depth + 1, [(name.as_str(), Some(&kind))])?;
        let index = format!("@range:{at}:start");
        let end = format!("@range:{at}:end");

        // Bounds are evaluated before the loop binding exists. Advancing
        // the private cursor before the source body makes 'continue' use
        // the next value. The guard proves the cursor is below the maximum of its type.
        let mut body = Vec::with_capacity(source.len() + 2);
        body.push(Stmt::Let {
            mutable: false,
            ty: kind.clone(),
            name,
            value: Expr::Name(index.clone(), span),
            initializer_range: TextRange::default(),
            binding_range,
        });
        body.push(Stmt::Assign {
            name: index.clone(),
            range: span,
            op: AssignOp::Add,
            value: step,
        });
        body.append(&mut source);
        let cond = Expr::Binary(
            Binary::Lt,
            Box::new(Expr::Name(index.clone(), span)),
            Box::new(Expr::Name(end.clone(), span)),
        );
        Ok(Stmt::Block(vec![
            Stmt::Let {
                mutable: true,
                ty: kind.clone(),
                name: index,
                value: initial,
                initializer_range: initial_range,
                binding_range: TextRange::default(),
            },
            Stmt::Let {
                mutable: false,
                ty: kind.clone(),
                name: end,
                value: bound,
                initializer_range: bound_range,
                binding_range: TextRange::default(),
            },
            Stmt::While { cond, cond_range: TextRange::default(), body },
        ]))
    }

    fn statement(&mut self, depth: usize) -> Result<Stmt, SyntaxError> {
        match self.peek() {
            Token::Sym("{") => return Ok(Stmt::Block(self.block(depth + 1)?)),
            Token::Name("if") => {
                self.take();
                return self.if_after_keyword(depth);
            }
            Token::Name("match") => {
                self.take();
                return self.match_statement(depth);
            }
            Token::Sym("*") => {
                let start = self.take().byte;
                let name = self.ownership_operand()?;
                let range = self.range_since(start);
                self.sym("=")?;
                let value = self.contextual_value(self.binding(&name).referent)?;
                self.sym(";")?;
                return Ok(Stmt::AssignDeref { name, range, value });
            }
            Token::Name("comptime") if self.genesis_integer_match && matches!(self.next_token(),Token::Name("int" | "int64" | "bool")) => {
                self.take();
                return self.genesis_comptime_statement();
            }
            Token::Name("const") => {
                self.take();
                return self.constant_statement();
            }
            Token::Name("for") => {
                let at = self.take().byte;
                return self.range_for(depth, at);
            }
            Token::Name("loop") => {
                self.take();
                return Ok(Stmt::Loop(self.block(depth + 1)?));
            }
            Token::Name("while") => {
                self.take();
                let (cond, cond_range) = self.condition()?;
                let body = self.block(depth + 1)?;
                return Ok(Stmt::While { cond, cond_range, body });
            }
            Token::Name("drop") => {
                self.take();
                let (value, _) = self.condition()?;
                self.sym(";")?;
                return Ok(Stmt::Drop(value));
            }
            Token::Name("return") => {
                let keyword = self.take();
                if self.accept(Token::Sym(";")) {
                    let range = TextRange::from_offsets(keyword.byte, keyword.end);
                    return Ok(Stmt::Return(Expr::Unit, range));
                }
                let value_start = self.cursor().byte;
                let expr = self.contextual_value(self.numeric_return)?;
                let range = self.range_since(value_start);
                self.sym(";")?;
                return Ok(Stmt::Return(expr, range));
            }
            Token::Name("break" | "continue") => {
                let is_break = self.take().token == Token::Name("break");
                self.sym(";")?;
                return Ok(if is_break {
                    Stmt::Break
                } else {
                    Stmt::Continue
                });
            }
            _ => {}
        }

        if self.looks_like_field_assignment() {
            let start = self.cursor().byte;
            let root = self.name()?;
            let path = self.ownership_path("record assignment path exceeds the 8-field limit")?;
            let range = self.range_since(start);
            let operator = self.take();
            let op = assignment(operator.token)
                .ok_or_else(|| error(operator.byte, "expected assignment operator"))?;
            let value = self.expr(1, 0)?.expr;
            self.sym(";")?;
            return Ok(Stmt::AssignField {
                root,
                path,
                range,
                op,
                value,
            });
        }

        if self.looks_like_index_assignment() {
            let start = self.cursor().byte;
            let name = self.name()?;
            let path =
                self.ownership_path("record indexed assignment path exceeds the 8-field limit")?;
            self.sym("[")?;
            let index = self.expr(1, 0)?.expr;
            self.sym("]")?;
            let range = self.range_since(start);
            let operator = self.take();
            let op = assignment(operator.token)
                .ok_or_else(|| error(operator.byte, "expected assignment operator"))?;
            let item_context = if path.is_empty() {
                self.binding(&name)
                    .numeric
                    .and_then(|(kind, array)| array.then_some((kind, false)))
            } else {
                None
            };
            let value = self.contextual_value(item_context)?;
            self.sym(";")?;
            return Ok(Stmt::AssignIndex {
                name,
                path,
                range,
                index,
                op,
                value,
            });
        }

        if let Some(op) = assignment(self.next_token()) {
            let start = self.cursor().byte;
            let name = self.name()?;
            let range = self.range_since(start);
            self.take();
            let value = self.contextual_value(self.binding(&name).numeric)?;
            self.sym(";")?;
            return Ok(Stmt::Assign {
                name,
                range,
                op,
                value,
            });
        }

        // A grouped expression cannot introduce a type declaration. Grouping
        // does not change whether the final expression is a procedure call.
        // Qualified names remain ambiguous with named type declarations.
        let grouped = self.peek() == Token::Sym("(");
        if grouped
            || (matches!(self.peek(), Token::Name(name) if !reserved(name))
                && matches!(self.next_token(), Token::Sym("(" | "." | ":")))
        {
            let at = self.pos;
            let unambiguous = grouped || self.next_token() == Token::Sym("(");
            match self.expr(1, 0) {
                Ok(Measured {
                    expr: expr @ Expr::Call(..),
                    ..
                }) => {
                    self.sym(";")?;
                    return Ok(Stmt::CallStatement(expr));
                }
                Err(message) if unambiguous => return Err(message),
                Ok(_) if unambiguous => return Err(self.fail("expected standalone function call")),
                _ => self.pos = at,
            }
        }

        // A leading 'mut' is binding mutability except in the two-token
        // prefix 'mut ref', which belongs to the ownership type.
        let mutable = self.next_token() != Token::Name("ref") && self.accept(Token::Name("mut"));
        let ty = if self.peek() == Token::Name("auto") {
            Type::Auto(self.take().byte)
        } else {
            self.ty()?
        };
        let name_start = self.cursor().byte;
        let name = self.name()?;
        let binding_range = self.range_since(name_start);
        if self.peek() == Token::Sym(";") && mutable && ty == Type::OwnBytes {
            self.sym(";")?;
            self.bind(&name, ParsedBinding::annotated(&ty));
            return Ok(Stmt::UninitOwner { name, binding_range });
        }
        self.sym("=")?;
        let value_start = self.cursor().byte;
        let value = self.contextual_value(numeric_context(&ty))?;
        let initializer_range = self.range_since(value_start);
        self.sym(";")?;
        self.bind(&name, ParsedBinding::annotated(&ty));
        Ok(Stmt::Let {
            mutable,
            ty,
            name,
            value,
            initializer_range,
            binding_range,
        })
    }

    fn ownership_operand(&mut self) -> Result<String, SyntaxError> {
        let name = self.name()?;
        if matches!(self.peek(), Token::Sym("." | "[" | "(" | "{")) {
            return Err(self.fail("ownership expression requires a bare local identifier"));
        }
        Ok(name)
    }

    fn borrow_operand(&mut self, start: usize, exclusive: bool) -> Result<Expr, SyntaxError> {
        let root = self.name()?;
        let path = self.ownership_path("record borrow path exceeds the 8-field limit")?;
        if matches!(self.peek(), Token::Sym("[" | "(" | "{")) {
            return Err(self.fail("borrow requires a named binding or named record field path"));
        }
        let range = self.range_since(start);
        Ok(match path.is_empty() {
            false => Expr::BorrowField {
                root,
                path,
                exclusive,
                range,
            },
            true if exclusive => Expr::BorrowMut(root, range),
            true => Expr::Borrow(root, range),
        })
    }

    fn expr(&mut self, min: u8, recursion: usize) -> Result<Measured, SyntaxError> {
        self.expr_with_numeric_context(min, recursion, None)
    }

    fn expr_with_numeric_context(
        &mut self,
        min: u8,
        recursion: usize,
        context: Option<ContextNumeric>,
    ) -> Result<Measured, SyntaxError> {
        self.guard_depth(recursion, "expression")?;
        let start = self.cursor();
        let contextual = match context {
            Some(kind) => self.contextual_numeric_literal(kind, recursion)?,
            None => None,
        };
        let mut left = if let Some(value) = contextual {
            value
        } else {
            let start = self.take();
            self.prefix(start, recursion, context)?
        };

        // Member access, indexing and propagation bind more tightly than
        // unary and infix expressions. Chain in source order.
        loop {
            let pos = self.cursor().byte;
            if self.accept(Token::Sym(".")) {
                if let Token::Int(field) = self.peek() {
                    // A decimal literal followed immediately by a second dot
                    // is malformed, not a tuple projection on that literal.
                    if matches!(start.token, Token::Float(..))
                        && start.end == pos
                        && matches!(left.expr, Expr::Float(_))
                    {
                        return Err(error(pos, "malformed decimal literal"));
                    }
                    let token = self.take();
                    if token.end - token.byte != 1 || !(0..MAX_TUPLE_ITEMS as i64).contains(&field) {
                        return Err(error(token.byte, "tuple projection requires a decimal index from 0 to 7"));
                    }
                    left = Measured::new(Expr::TupleIndex(Box::new(left.expr), field as usize), left.depth+1,pos)?;
                } else {
                    let name = self.name()?;
                    left = Measured::new(
                        Expr::Field(Box::new(left.expr), name, self.range_since(start.byte)),
                        left.depth + 1,
                        pos,
                    )?;
                }
            } else if self.accept(Token::Sym("[")) {
                let idx = self.expr(1, recursion + 1)?;
                self.sym("]")?;
                left = Measured::new(
                    Expr::Index(Box::new(left.expr), Box::new(idx.expr)),
                    left.depth.max(idx.depth) + 1,
                    pos,
                )?;
            } else if self.accept(Token::Sym("?")) {
                left = Measured::new(Expr::Try(Box::new(left.expr)), left.depth + 1, pos)?;
            } else {
                break;
            }
        }

        while let Some((precedence, kind, token_count)) = self.infix() {
            if precedence < min {
                break;
            }
            let pos = self.take().byte;
            if token_count == 2 {
                self.take();
            }
            let right = self.expr_with_numeric_context(precedence + 1, recursion + 1, context)?;
            left = Measured::new(
                Expr::Binary(kind, Box::new(left.expr), Box::new(right.expr)),
                left.depth.max(right.depth) + 1,
                pos,
            )?;
        }
        Ok(left)
    }

    fn prefix(
        &mut self,
        start: Spanned<'a>,
        recursion: usize,
        context: Option<ContextNumeric>,
    ) -> Result<Measured, SyntaxError> {
        Ok(match start.token {
            Token::Int(value) => Measured::leaf(Expr::Int(value)),
            Token::IntMinMagnitude | Token::UIntMagnitude(_) | Token::WideMagnitude(_) | Token::Uint256Magnitude(_) | Token::IntegerTooLarge => {
                return Err(error(start.byte, "integer literal out of int64 range"));
            }
            Token::Float(value, _) => Measured::leaf(Expr::Float(value)),
            Token::Char(value) => Measured::leaf(Expr::Char(value)),
            Token::Text(raw) => Measured::leaf(Expr::Text(text_literal(raw, start.byte + 1)?)),
            Token::Name("true") => Measured::leaf(Expr::Bool(true)),
            Token::Name("false") => Measured::leaf(Expr::Bool(false)),
            Token::Name("move") => {
                let root = self.name()?;
                let path = self.ownership_path("record move path exceeds the 8-field limit")?;
                if matches!(self.peek(), Token::Sym("[" | "(" | "{")) {
                    return Err(
                        self.fail("move requires a named binding or named owned field path")
                    );
                }
                let range = self.range_since(start.byte);
                Measured::leaf(if path.is_empty() {
                    Expr::Move(root, range)
                } else {
                    Expr::MoveField { root, path, range }
                })
            }
            Token::Name("ref") => Measured::leaf(self.borrow_operand(start.byte, false)?),
            Token::Name("mut") => {
                self.expect(Token::Name("ref"), "'ref' after 'mut' in expression")?;
                Measured::leaf(self.borrow_operand(start.byte, true)?)
            }
            Token::Name("cast") => {
                self.sym("<")?;
                let kind = match self.take() {
                    Spanned {
                        token: Token::Name("int" | "int64"),
                        ..
                    } => Type::Int,
                    Spanned {
                        token: Token::Name("uint" | "uint64"),
                        ..
                    } => Type::UInt,
                    Spanned {
                        token: Token::Name("float64"),
                        ..
                    } => Type::Float,
                    Spanned { token: Token::Name("float32"), .. } => Type::Float32,
                    Spanned {
                        token: Token::Name("char"),
                        ..
                    } => Type::Char,
                    Spanned {
                        token: Token::Name("bool"),
                        ..
                    } => Type::Bool,
                    Spanned { token: Token::Name("uint256"), .. } => Type::Uint256,
                    Spanned { token: Token::Name(word), .. } if WideInt::from_source(word).is_some() =>
                        Type::Wide(WideInt::from_source(word).expect("tested wide type")),
                    Spanned { token: Token::Name(word), .. }
                        if NarrowInt::from_source(word).is_some() =>
                    {
                        Type::Narrow(NarrowInt::from_source(word).expect("tested narrow type"))
                    }
                    other => {
                        return Err(error(
                            other.byte,
                            "cast target must be int, uint64, float64, char or bool, or another supported integer or float32",
                        ))
                    }
                };
                self.sym(">")?;
                self.sym("(")?;
                let item = self.expr(1, recursion + 1)?;
                self.sym(")")?;
                Measured::new(
                    Expr::Cast(kind, Box::new(item.expr)),
                    item.depth + 1,
                    start.byte,
                )?
            }
            Token::Name("CastError") => {
                self.qualification()?;
                self.expect(Token::Name("OutOfRange"), "'OutOfRange' cast error")?;
                Measured::leaf(Expr::CastError)
            }
            Token::Name("char_code_point") => {
                self.sym("(")?;
                let item = self.expr(1, recursion + 1)?;
                self.sym(")")?;
                Measured::new(
                    Expr::CodePoint(Box::new(item.expr)),
                    item.depth + 1,
                    start.byte,
                )?
            }
            Token::Name("vector_new") => {
                let item = self.vector_element()?;
                self.sym("(")?;
                self.sym(")")?;
                Measured::leaf(Expr::VectorNew(item))
            }
            Token::Name(name @ ("vector_len" | "vector_get" | "vector_push" | "vector_set" | "vector_truncate")) => {
                let op = match name {
                    "vector_len" => VectorOp::Len,
                    "vector_get" => VectorOp::Get,
                    "vector_push" => VectorOp::Push,
                    "vector_set" => VectorOp::Set,
                    "vector_truncate" => VectorOp::Truncate,
                    _ => unreachable!(),
                };
                self.sym("(")?;
                let mut depth = 1;
                let args = self.separated(op.arity(), ")", "vector arguments", false, |parser| {
                    let item = parser.expr(1, recursion + 1)?;
                    depth = depth.max(item.depth + 1);
                    Ok(item.expr)
                })?;
                Measured::new(Expr::VectorOp(op, args), depth, start.byte)?
            }
            Token::Name("array_len") => {
                self.sym("(")?;
                let array = self.expr(1, recursion + 1)?;
                self.sym(")")?;
                Measured::new(
                    Expr::ArrayLen(Box::new(array.expr)),
                    array.depth + 1,
                    start.byte,
                )?
            }
            Token::Name("array_get") => {
                self.sym("(")?;
                let array = self.expr(1, recursion + 1)?;
                self.sym(",")?;
                let index = self.expr(1, recursion + 1)?;
                self.sym(")")?;
                Measured::new(
                    Expr::ArrayGet(Box::new(array.expr), Box::new(index.expr)),
                    array.depth.max(index.depth) + 1,
                    start.byte,
                )?
            }
            Token::Name(name) if !reserved(name) => self.named_expr(name, start.byte, recursion)?,
            Token::Sym("*") => {
                let name = self.ownership_operand()?;
                Measured::leaf(Expr::Deref(name, self.range_since(start.byte)))
            }
            Token::Sym("-") if self.accept(Token::IntMinMagnitude) => {
                self.guard_depth(recursion + 1, "expression")?;
                Measured::leaf(Expr::Int(i64::MIN))
            }
            Token::Sym(operator @ ("-" | "!" | "~")) => {
                let kind = match operator {
                    "-" => Unary::Neg,
                    "!" => Unary::Not,
                    _ => Unary::BitNot,
                };
                let child = self.expr_with_numeric_context(11, recursion + 1, context)?;
                Measured::new(
                    Expr::Unary(kind, Box::new(child.expr)),
                    child.depth + 1,
                    start.byte,
                )?
            }
            Token::Sym("[") => self.array_literal(start.byte, recursion, None)?,
            Token::Sym("(") => self.group_or_tuple(start.byte, recursion, context)?,
            _ => return Err(error(start.byte, "expected expression")),
        })
    }

    fn group_or_tuple(
        &mut self,
        byte: usize,
        recursion: usize,
        context: Option<ContextNumeric>,
    ) -> Result<Measured, SyntaxError> {
        let first = self.expr_with_numeric_context(1, recursion + 1, context)?;
        if !self.accept(Token::Sym(",")) {
            self.sym(")")?;
            return Ok(first);
        }
        let mut depth = first.depth + 1;
        let mut items = vec![first.expr];
        while !self.accept(Token::Sym(")")) {
            if items.len() >= MAX_TUPLE_ITEMS {
                return Err(self.fail("tuple literal exceeds 8 items"));
            }
            let item = self.expr(1, recursion + 1)?;
            depth = depth.max(item.depth + 1);
            items.push(item.expr);
            if !self.accept(Token::Sym(",")) {
                self.sym(")")?;
                break;
            }
        }
        Measured::new(Expr::Tuple(items), depth, byte)
    }

    fn array_literal(
        &mut self,
        byte: usize,
        recursion: usize,
        integer: Option<ContextNumeric>,
    ) -> Result<Measured, SyntaxError> {
        let mut items = Vec::new();
        let mut depth = 1;
        if self.peek() == Token::Sym("]") {
            return Err(error(byte, "array literal cannot be empty"));
        }
        loop {
            if items.len() == 64 {
                return Err(self.fail("array literal length exceeds 64"));
            }
            let item = self.expr_with_numeric_context(1, recursion + 1, integer)?;
            items.push(item.expr);
            depth = depth.max(item.depth + 1);
            if !self.accept(Token::Sym(",")) || self.peek() == Token::Sym("]") {
                break;
            }
        }
        self.sym("]")?;
        Measured::new(Expr::Array(items), depth, byte)
    }

    // Keep individual angle tokens in the lexer for nested types. An
    // adjacent pair is a shift only in infix expression position.
    fn infix(&self) -> Option<(u8, Binary, usize)> {
        let first = self.tokens.get(self.pos)?;
        if let Some(second) = self.tokens.get(self.pos + 1) {
            if first.end == second.byte {
                match (first.token, second.token) {
                    (Token::Sym("<"), Token::Sym("<")) => return Some((8, Binary::Shl, 2)),
                    (Token::Sym(">"), Token::Sym(">")) => return Some((8, Binary::Shr, 2)),
                    _ => {}
                }
            }
        }
        binary(first.token).map(|(precedence, op)| (precedence, op, 1))
    }

    // An associated projection starts with '<' plus a type name and 'as'.
    // Requiring that distinctive prefix preserves Record<<T as Trait>::Out>
    // without stealing 'a << other' from the expression grammar.
    fn starts_nominal_application_at(&self, pos: usize) -> bool {
        if !self
            .tokens
            .get(pos)
            .is_some_and(|s| s.token == Token::Sym("<"))
        {
            return false;
        }
        match self.tokens.get(pos + 1).map(|s| s.token) {
            Some(Token::Name(name)) if ScalarPlace::from_source(name).is_some() => true,
            Some(Token::Sym("<")) => {
                matches!(
                    self.tokens.get(pos + 2).map(|s| s.token),
                    Some(Token::Name(_))
                ) && self
                    .tokens
                    .get(pos + 3)
                    .is_some_and(|s| s.token == Token::Name("as"))
            }
            _ => false,
        }
    }

    // Recognize a dotted namespace path only when the following token
    // starts a function call, enum constructor, or record literal.
    // Otherwise leave member access to the ordinary postfix parser.
    fn scoped_expr_name(&mut self, first: &str) -> Result<Option<String>, SyntaxError> {
        if self.scoped_exports.is_none() || self.peek() != Token::Sym(".") {
            return Ok(None);
        }
        let mut end = self.pos;
        let mut parts = vec![first];
        while self
            .tokens
            .get(end)
            .is_some_and(|s| s.token == Token::Sym("."))
        {
            let Some(Spanned {
                token: Token::Name(name),
                ..
            }) = self.tokens.get(end + 1)
            else {
                return Ok(None);
            };
            parts.push(name);
            end += 2;
        }
        if !self
            .tokens
            .get(end)
            .is_some_and(|s| matches!(s.token, Token::Sym("(" | ":" | "{")))
            && !self.starts_nominal_application_at(end)
        {
            return Ok(None);
        }
        if parts.len() > super::module_scope::MAX_PATH_PARTS + 1
            || parts.iter().any(|name| !scoped_identifier(name))
        {
            return Err(self.fail("invalid scoped expression path"));
        }
        self.pos = end;
        Ok(Some(parts.join(".")))
    }

    fn user_variant(
        &mut self,
        owner: String,
        variant: String,
        byte: usize,
        recursion: usize,
    ) -> Result<Measured, SyntaxError> {
        let mut depth = 1;
        let args = if self.accept(Token::Sym("(")) {
            self.separated(MAX_PAYLOADS, ")", "enum payload arguments", false, |p| {
                let arg = p.expr(1, recursion + 1)?;
                depth = depth.max(arg.depth + 1);
                Ok(arg.expr)
            })?
        } else {
            Vec::new()
        };
        Measured::new(Expr::Variant(owner, variant, args), depth, byte)
    }

    fn named_expr(
        &mut self,
        name: &str,
        byte: usize,
        recursion: usize,
    ) -> Result<Measured, SyntaxError> {
        if matches!(name, "Option" | "Result") {
            let ty = self.standard_type(name, 0)?;
            self.qualification()?;
            let variant = self.name()?;
            let mut depth = 1;
            let args = if self.accept(Token::Sym("(")) {
                let arg = self.expr(1, recursion + 1)?;
                self.sym(")")?;
                depth = arg.depth + 1;
                vec![arg.expr]
            } else {
                Vec::new()
            };
            return Measured::new(Expr::StdVariant(ty, variant, args), depth, byte);
        }
        // A qualified prefix can own a record, enum variant or scalar
        // trait method. Let the usual postfix grammar distinguish them.
        let module_path = self.scoped_expr_name(name)?;
        let name = module_path.as_deref().unwrap_or(name);
        let applied = if self.starts_nominal_application_at(self.pos) {
            if self.in_default && name == "Self" {
                return Err(self.fail("Self cannot construct a generic type in a scalar default"));
            }
            let name = self.nominal_application(name)?;
            if self.accept(Token::Sym(":")) {
                self.finish_qualification()?;
                let tag = self.name()?;
                return self.user_variant(name, tag, byte, recursion);
            }
            if self.peek() != Token::Sym("{") {
                return Err(self.fail("expected '{' or '::' after generic type arguments"));
            }
            Some(name)
        } else {
            None
        };
        let name = applied.as_deref().unwrap_or(name);
        let qualified;
        let name = if self.accept(Token::Sym(":")) {
            self.finish_qualification()?;
            if self.peek() == Token::Sym("<") {
                if self.in_default {
                    return Err(
                        self.fail("explicit generic calls are not supported in trait defaults")
                    );
                }
                let (signature, _) = self.scalar_type_arguments(
                    super::associated::MAX_EXPLICIT_TYPE_ARGS,
                    "maximum eight explicit generic type arguments",
                )?;
                if self.peek() != Token::Sym("(") {
                    return Err(self.fail("expected explicit generic call arguments"));
                }
                qualified = super::associated::explicit_call_name(name, &signature);
            } else {
                let inferred = self.accept(Token::Name("auto"));
                let ty = if inferred { None } else { Some(self.ty()?) };
                if !self.accept(Token::Sym(":")) {
                    let Some(Type::Named(variant)) = ty else {
                        return Err(
                            self.fail("expected named enum variant or qualified trait call")
                        );
                    };
                    if self.in_default && name == "Self" {
                        return Err(self.fail("Self cannot construct an enum in a scalar default"));
                    }
                    if variant.contains('.')
                        || generic_records::split_application(&variant).is_some()
                    {
                        return Err(self.fail("enum variant must be an unqualified identifier"));
                    }
                    return self.user_variant(name.into(), variant, byte, recursion);
                }
                self.finish_qualification()?;
                let method = self.name()?;
                qualified = match ty {
                    None => format!("@{name}::auto::{method}"),
                    Some(Type::Named(t)) if self.in_default && t == "Self" => {
                        format!("@{name}::Self::{method}")
                    }
                    Some(ty) => method_symbol(name, &ty, &method)
                        .ok_or_else(|| self.fail("static call requires scalar target"))?,
                };
                if self.peek() != Token::Sym("(") {
                    return Err(self.fail("expected static method call arguments"));
                }
            }
            qualified.as_str()
        } else {
            name
        };
        let callee_range = self.range_since(byte);
        if self.accept(Token::Sym("(")) {
            let mut args = Vec::new();
            let mut depth = 1;
            if self.peek() != Token::Sym(")") {
                loop {
                    let arg = self.expr(1, recursion + 1)?;
                    depth = depth.max(arg.depth + 1);
                    args.push(arg.expr);
                    if !self.accept(Token::Sym(",")) {
                        break;
                    }
                }
            }
            self.sym(")")?;
            Measured::new(Expr::Call(name.into(), args, callee_range), depth, byte)
        } else if self.accept(Token::Sym("{")) {
            if self.in_default && name == "Self" {
                return Err(error(
                    byte,
                    "Self cannot construct a record in a static default",
                ));
            }
            let mut fields = Vec::new();
            let mut depth = 1;
            while self.peek() != Token::Sym("}") {
                let field = self.name()?;
                self.sym(":")?;
                let value = self.expr(1, recursion + 1)?;
                depth = depth.max(value.depth + 1);
                fields.push((field, value.expr));
                if !self.accept(Token::Sym(",")) {
                    break;
                }
            }
            self.sym("}")?;
            Measured::new(Expr::Record(name.into(), fields), depth, byte)
        } else {
            Ok(Measured::leaf(Expr::Name(
                name.into(),
                self.range_since(byte),
            )))
        }
    }
}

fn binary(token: Token<'_>) -> Option<(u8, Binary)> {
    Some(match token {
        Token::Sym("||") => (1, Binary::Or),
        Token::Sym("&&") => (2, Binary::And),
        Token::Sym("|") => (3, Binary::BitOr),
        Token::Sym("^") => (4, Binary::BitXor),
        Token::Sym("&") => (5, Binary::BitAnd),
        Token::Sym("==") => (6, Binary::Eq),
        Token::Sym("!=") => (6, Binary::Ne),
        Token::Sym("<") => (7, Binary::Lt),
        Token::Sym("<=") => (7, Binary::Le),
        Token::Sym(">") => (7, Binary::Gt),
        Token::Sym(">=") => (7, Binary::Ge),
        Token::Sym("+") => (9, Binary::Add),
        Token::Sym("-") => (9, Binary::Sub),
        Token::Sym("*") => (10, Binary::Mul),
        Token::Sym("/") => (10, Binary::Div),
        Token::Sym("%") => (10, Binary::Rem),
        _ => return None,
    })
}

fn assignment(token: Token<'_>) -> Option<AssignOp> {
    Some(match token {
        Token::Sym("=") => AssignOp::Set,
        Token::Sym("+=") => AssignOp::Add,
        Token::Sym("-=") => AssignOp::Sub,
        Token::Sym("*=") => AssignOp::Mul,
        Token::Sym("/=") => AssignOp::Div,
        Token::Sym("%=") => AssignOp::Rem,
        Token::Sym("&=") => AssignOp::BitAnd,
        Token::Sym("^=") => AssignOp::BitXor,
        Token::Sym("|=") => AssignOp::BitOr,
        Token::Sym("<<=") => AssignOp::Shl,
        Token::Sym(">>=") => AssignOp::Shr,
        _ => return None,
    })
}

pub fn parse(source: &str) -> Result<Program, String> {
    let mut program = parse_unlinked(source).map_err(|why| why.to_string())?;
    materialize_defaults(&mut program);
    super::associated::normalize_projections(&mut program)?;
    generic_records::materialize(&mut program)?;
    Ok(program)
}

/// Genesis-only extension; regular DUR parser remains unchanged.
pub(super) fn parse_genesis(source: &str) -> Result<Program, String> {
    let mut program = parse_unlinked_mode(source, true).map_err(|why| why.to_string())?;
    materialize_defaults(&mut program);
    super::associated::normalize_projections(&mut program)?;
    generic_records::materialize(&mut program)?;
    Ok(program)
}

fn tokens_need_numeric_bindings(tokens: &[Spanned<'_>]) -> bool {
    tokens.iter().any(|token| match token.token {
        Token::Name(name) => matches!(
            ScalarPlace::from_source(name),
            Some(ScalarPlace::UInt | ScalarPlace::Narrow(_) | ScalarPlace::Wide(_)
                | ScalarPlace::Uint256 | ScalarPlace::Float32)
        ),
        _ => false,
    })
}

pub(super) fn parse_unlinked(source: &str) -> Result<Program, SyntaxError> {
    parse_unlinked_mode(source, false)
}

fn parse_unlinked_mode(source: &str, genesis_integer_match: bool) -> Result<Program, SyntaxError> {
    let tokens = lex(source)?;
    Parser {
        track_bindings: source.contains("const") || tokens_need_numeric_bindings(&tokens),
        tokens,
        pos: 0,
        in_default: false,
        genesis_integer_match,
        genesis_match_count: 0,
        scoped_exports: None,
        binding_scopes: Vec::new(),
        numeric_return: None,
        scan_result_type: false,
        saw_result_projection: false,
        projection_equalities: Vec::new(),
        allows_concrete_projection: false,
        saw_concrete_projection: false,
    }
    .program()
}

pub(super) fn scoped_identifier(name: &str) -> bool {
    !reserved(name) && name.len() <= super::module_scope::MAX_PATH_COMPONENT
}

pub(super) fn parse_unlinked_scoped(
    source: &str,
) -> Result<(Program, BTreeSet<String>), SyntaxError> {
    let tokens = lex(source)?;
    let mut parser = Parser {
        track_bindings: source.contains("const") || tokens_need_numeric_bindings(&tokens),
        tokens,
        pos: 0,
        in_default: false,
        genesis_integer_match: false,
        genesis_match_count: 0,
        scoped_exports: Some(BTreeSet::new()),
        binding_scopes: Vec::new(),
        numeric_return: None,
        scan_result_type: false,
        saw_result_projection: false,
        projection_equalities: Vec::new(),
        allows_concrete_projection: false,
        saw_concrete_projection: false,
    };
    let program = parser.program()?;
    Ok((program, parser.scoped_exports.unwrap_or_default()))
}

/// Materialize after all imports have been loaded, never per file.
/// Do not duplicate work for malformed repeated trait/type pairs; the
/// ordinary checker will reject those unconditionally.
pub(super) fn materialize_defaults(program: &mut Program) {
    let mut defaults = BTreeMap::<&str, BTreeMap<&str, &StaticSignature>>::new();
    for sig in &program.static_methods {
        if sig.default_body.is_some() {
            defaults
                .entry(&sig.trait_name)
                .or_default()
                .insert(&sig.method, sig);
        }
    }
    let mut seen = BTreeSet::new();
    for implementation in &mut program.impls {
        let Some(tag) = scalar_tag(&implementation.ty) else {
            continue;
        };
        let name = implementation.trait_name.as_str();
        let Some(methods) = defaults.get(name) else {
            continue;
        };
        if !seen.insert((name, tag)) {
            continue;
        }
        let explicit = implementation
            .methods
            .iter()
            .map(String::as_str)
            .collect::<BTreeSet<_>>();
        let mut inherited = Vec::new();
        for (method, signature) in methods {
            if explicit.contains(method) {
                continue;
            }
            // The checker diagnoses unresolved and malformed bindings.
            // Never fabricate a type to instantiate a default.
            let Ok((ret, resolved)) = signature.resolve(implementation) else {
                continue;
            };
            let params = resolved
                .into_iter()
                .zip(signature.params.iter().map(|(_, name)| name.clone()))
                .collect();
            let mut body = signature
                .default_body
                .clone()
                .expect("only defaults in map");
            substitute_block(&mut body, &implementation.ty, tag);
            program.functions.push(Function {
                pure: false,
                name: format!("@{name}::{tag}::{method}"),
                type_params: Vec::new(),
                type_bounds: Vec::new(),
                bound_equalities: Vec::new(),
                has_concrete_projections: false,
                params,
                ret,
                return_borrow: None,
                source_file: signature.source_file.clone(),
                body,
            });
            inherited.push((*method).to_owned());
        }
        implementation.methods.extend(inherited);
    }
}

fn substitute_type(ty: &mut Type, concrete: &Type) {
    match ty {
        Type::Named(name) if name == "Self" => *ty = concrete.clone(),
        Type::Array(inner, _) | Type::Option(inner) => substitute_type(inner, concrete),
        Type::Result(ok, err) => {
            substitute_type(ok, concrete);
            substitute_type(err, concrete);
        }
        _ => {}
    }
}

fn substitute_block(body: &mut [Stmt], concrete: &Type, tag: &str) {
    for statement in body {
        match statement {
            Stmt::Let { ty, value, .. } => {
                substitute_type(ty, concrete);
                substitute_calls(value, concrete, tag);
            }
            Stmt::Assign { value, .. }
            | Stmt::AssignField { value, .. }
            | Stmt::AssignDeref { value, .. }
            | Stmt::Return(value, _)
            | Stmt::Drop(value)
            | Stmt::CallStatement(value) => substitute_calls(value, concrete, tag),
            Stmt::AssignIndex { index, value, .. } => {
                substitute_calls(index, concrete, tag);
                substitute_calls(value, concrete, tag);
            }
            Stmt::If { cond, yes, no, .. } => {
                substitute_calls(cond, concrete, tag);
                substitute_block(yes, concrete, tag);
                substitute_block(no, concrete, tag);
            }
            Stmt::Match { value, arms } => {
                substitute_calls(value, concrete, tag);
                for arm in arms {
                    substitute_block(&mut arm.body, concrete, tag);
                }
            }
            Stmt::While { cond, body, .. } => {
                substitute_calls(cond, concrete, tag);
                substitute_block(body, concrete, tag);
            }
            Stmt::Block(body) | Stmt::Loop(body) => substitute_block(body, concrete, tag),
            Stmt::UninitOwner { .. } | Stmt::Break | Stmt::Continue => {}
        }
    }
}

fn substitute_calls(expr: &mut Expr, concrete: &Type, tag: &str) {
    match expr {
        Expr::Call(name, args, _) => {
            if let Some((head, tail)) = name.split_once("::Self::") {
                *name = format!("{head}::{tag}::{tail}");
            }
            for arg in args {
                substitute_calls(arg, concrete, tag);
            }
        }
        Expr::Unary(_, inner)
        | Expr::CodePoint(inner)
        | Expr::ArrayLen(inner)
        | Expr::Cast(_, inner)
        | Expr::Try(inner)
        | Expr::TupleIndex(inner, _)
        | Expr::Field(inner, _, _) => {
            substitute_calls(inner, concrete, tag);
        }
        Expr::Binary(_, left, right) | Expr::Index(left, right) | Expr::ArrayGet(left, right) => {
            substitute_calls(left, concrete, tag);
            substitute_calls(right, concrete, tag);
        }
        Expr::Record(_, fields) => {
            for (_, value) in fields {
                substitute_calls(value, concrete, tag);
            }
        }
        Expr::StdVariant(kind, _, items) => {
            substitute_type(kind, concrete);
            for value in items {
                substitute_calls(value, concrete, tag);
            }
        }
        Expr::Array(items) | Expr::Tuple(items) | Expr::VectorOp(_, items) | Expr::Variant(_, _, items) => {
            for value in items {
                substitute_calls(value, concrete, tag);
            }
        }
        Expr::Unit
        | Expr::Int(_)
        | Expr::Float(_)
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
        | Expr::Name(..)
        | Expr::Move(..)
        | Expr::MoveField { .. }
        | Expr::Borrow(..)
        | Expr::BorrowMut(..)
        | Expr::BorrowField { .. }
        | Expr::Deref(..) => {}
    }
}

#[cfg(test)]
mod tests {
    #[test]
    fn protected_identifier_catalog_matches_parser_and_semantic_checker() {
        let catalog = include_str!("../../docs/specification/DUR-2.1.5-scalar-core.md");
        let lexical = catalog.split("### `DUR-SCALAR-LEXICAL`").nth(1).unwrap();
        let visible = lexical.split_once("```text").unwrap().1.split_once("```").unwrap().0;
        let mut documented: Vec<_> = visible.split_ascii_whitespace().collect();
        documented.sort_unstable();
        let mut protected = super::RESERVED_SPELLINGS.to_vec();
        protected.extend(["Option", "Result", "main"]);
        protected.sort_unstable();
        assert_eq!(documented, protected);
        for name in &protected {
            let program = format!("int main(){{int {name}=0;return 42;}}");
            assert!(crate::next::check(&program).is_err(), "{name}");
        }
        for name in super::RESERVED_SPELLINGS {
            assert!(super::reserved(name));
            assert!(crate::next::check::name_ok(name, false).is_err());
            assert!(crate::next::check::name_ok(name, true).is_err());
        }
        for name in ["Option", "Result", "main"] {
            assert!(!super::reserved(name));
            assert!(crate::next::check::name_ok(name, false).is_err());
        }
        assert!(crate::next::check::name_ok("main", true).is_ok());
        for name in ["item0", "Drop", "_literal", "Optionally"] {
            assert!(!super::reserved(name));
            assert!(crate::next::check::name_ok(name, false).is_ok());
        }
    }


    use super::*;

    #[test]
    fn parses_struct_function_and_control_flow() {
        let program = parse(
            "/* unicode: пример */ struct Point { int64 x; bool known; }
            int pick(Point p, int fallback) {
                if (p.known && p.x >= 0) { return p.x; }
                else if (fallback == 0) { return -1; }
                else { return fallback; }
            }
            int main() {
                mut int count = 0;
                Point p = Point { x: 2, known: true, };
                while (count < 12) {
                    count += pick(p, 0);
                    if (count < 10) { continue; }
                    { break; }
                }
                return count;
            }",
        )
        .expect("valid program");
        assert_eq!(program.structs.len(), 1);
        assert_eq!(program.functions.len(), 2);
        assert!(matches!(
            program.functions[1].body[0],
            Stmt::Let { mutable: true, .. }
        ));
        assert!(matches!(program.functions[1].body[2], Stmt::While { .. }));
    }

    #[test]
    fn parses_type_parameters_only_in_function_headers() {
        let p = parse(
            "T identity<T>(T value) { T copy = value; return copy; }
             B select_second<A,B>(A a, B b) { return b; }
             int eight<A,B,C,D,E,F,G,H>(A value) { return 7; }
             bool below(int lo, int hi) { return identity(lo)<identity(hi); }
             bool between(int lo, int val, int hi) { return lo<val && hi>val; }",
        )
        .unwrap();
        let id = &p.functions[0];
        assert_eq!(id.type_params, ["T"]);
        assert_eq!(id.ret, Type::Named("T".into()));
        assert_eq!(id.params[0].0, Type::Named("T".into()));
        assert!(matches!(&id.body[0], Stmt::Let { ty: Type::Named(n), .. } if n == "T"));
        assert_eq!(p.functions[1].type_params, ["A", "B"]);
        assert_eq!(p.functions[1].params[0].0, Type::Named("A".into()));
        assert_eq!(p.functions[1].params[1].0, Type::Named("B".into()));
        assert_eq!(p.functions[1].ret, Type::Named("B".into()));
        assert_eq!(p.functions[2].type_params.len(), MAX_TYPE_PARAMS);
        assert!(p.functions[3].type_params.is_empty());
        assert!(matches!(&p.functions[3].body[0],
            Stmt::Return(Expr::Binary(Binary::Lt, left, right), _)
            if matches!(left.as_ref(), Expr::Call(name, ..) if name == "identity")
                && matches!(right.as_ref(), Expr::Call(name, ..) if name == "identity")));
        assert!(matches!(
            &p.functions[4].body[0],
            Stmt::Return(Expr::Binary(Binary::And, ..), _)
        ));
    }

    #[test]
    fn generic_header_rejects_bad_syntax_at_exact_offsets() {
        for (src, token, message) in [
            ("T id<>", ">", "expected identifier"),
            ("T id<T,>", ">", "expected identifier"),
            ("/* е */ T id<T,T>", "T>", "duplicate type parameter 'T'"),
            (
                "T id<T:int>",
                "int",
                "reserved word 'int' is not an identifier",
            ),
            ("T id<T=U>", "=", "expected ',' or '>' after type parameter"),
            ("T id<T U>", "U", "expected ',' or '>' after type parameter"),
            (
                "T id<A,B,C,D,E,F,G,H,I>",
                "I>",
                "at most 8 type parameters are supported",
            ),
            (
                "T id<IntResult>",
                "IntResult",
                "reserved word 'IntResult' is not an identifier",
            ),
            (
                "T id<BytesResult>",
                "BytesResult",
                "reserved word 'BytesResult' is not an identifier",
            ),
            // >= is one token; do not steal '>' to close the generic list.
            ("T id<T>=", ">=", "expected ',' or '>' after type parameter"),
            ("T id<T>", "", "expected '('"),
            (
                "enum Point<T: Marker> { At(T) }",
                "{",
                "generic enums accept one or two unbounded type parameters",
            ),
            (
                "int identity<int>(int arg)",
                "int>",
                "reserved word 'int' is not an identifier",
            ),
        ] {
            let byte = src.rfind(token).unwrap();
            assert_eq!(
                parse(src).unwrap_err(),
                format!("byte {byte}: {message}"),
                "{src}"
            );
        }
    }

    #[test]
    fn parses_marker_declarations_and_bounds() {
        let p = parse(
            "trait Observed {}
             trait Built {}
             impl Observed for int {}
             impl Built for Bytes {/* marker only */}
             B select<A: Observed, B>(A a, B b) { return b; }
             T identity<T: Built>(T value) { return value; }",
        )
        .unwrap();
        assert_eq!(p.traits, ["Observed", "Built"]);
        assert_eq!(p.impls.len(), 2);
        assert_eq!(p.impls[0].trait_name, "Observed");
        assert_eq!(p.impls[0].ty, Type::Int);
        assert_eq!(p.impls[1].trait_name, "Built");
        assert_eq!(p.impls[1].ty, Type::Bytes);
        assert_eq!(p.functions[0].type_params, ["A", "B"]);
        assert_eq!(
            p.functions[0].type_bounds,
            [("A".into(), "Observed".into())]
        );
        assert_eq!(p.functions[1].type_bounds, [("T".into(), "Built".into())]);
    }

    #[test]
    fn rejects_nonmarker_traits_and_bad_bound_syntax() {
        for (src, token) in [
            ("trait Observed { int sample(); }", "int"),
            ("trait Observed<T> {}", "<"),
            (
                "impl Observed for int { int sample() { return 1; } }",
                "int sample",
            ),
            ("impl Observed int {}", "int"),
            ("T id<T:>() {}", ">"),
            ("T id<T: Observed: Built>() {}", ": Built"),
            ("T id<T: Observed, T: Built>() {}", "T: Built"),
        ] {
            let at = src.find(token).unwrap();
            let message = parse(src).unwrap_err();
            assert!(
                message.starts_with(&format!("byte {at}: ")),
                "{src}: {message}"
            );
        }
    }

    #[test]
    fn parses_ownership_types_and_only_local_operands() {
        let p = parse(
            "own Bytes take(own Bytes x, ref Bytes a, mut ref Bytes b) {
                 mut own Bytes y = move x;
                 ref Bytes sr = ref y;
                 mut ref Bytes mr = mut ref y;
                 mut ref Bytes rr = mut ref y;
                 return move y;
             }
             int explicit_binding_mutability(own Bytes x) {
                 mut mut ref Bytes a = mut ref x;
                 return 0;
             }
             int owned_array_annotation(own Bytes[2] x) { return 0; }",
        )
        .unwrap();
        let f = &p.functions[0];
        assert_eq!(f.ret, Type::OwnBytes);
        assert_eq!(f.params[0].0, Type::OwnBytes);
        assert_eq!(f.params[1].0, Type::RefBytes);
        assert_eq!(f.params[2].0, Type::MutRefBytes);
        assert!(matches!(&f.body[0],
            Stmt::Let { mutable: true, ty: Type::OwnBytes, value: Expr::Move(n, _), .. } if n == "x"));
        assert!(matches!(&f.body[1],
            Stmt::Let { mutable: false, ty: Type::RefBytes, value: Expr::Borrow(n, _), .. } if n == "y"));
        assert!(matches!(&f.body[2],
            Stmt::Let { mutable: false, ty: Type::MutRefBytes, value: Expr::BorrowMut(n, _), .. } if n == "y"));
        assert!(matches!(&f.body[4], Stmt::Return(Expr::Move(n, _), _) if n == "y"));
        assert!(matches!(
            &p.functions[1].body[0],
            Stmt::Let {
                mutable: true,
                ty: Type::MutRefBytes,
                ..
            }
        ));
        assert_eq!(
            p.functions[2].params[0].0,
            Type::Array(Box::new(Type::OwnBytes), 2)
        );
        for expr in [
            "ref foo()",
            "ref box.data.deep[0]",
            "ref box.data[0]",
            "move x[0]",
            "mut ref (x)",
            "move 3",
            "ref true",
            "mut value",
        ] {
            assert!(
                parse(&format!("int f() {{ return {expr}; }}")).is_err(),
                "{expr}"
            );
        }
        let scalar = parse("int scalar(ref bool flag, mut ref int n){ *n = 2; if (*flag) { return *n; } return 0; }").unwrap();
        assert_eq!(
            scalar.functions[0].params[0].0,
            Type::ScalarRef(ScalarPlace::Bool, false)
        );
        assert_eq!(
            scalar.functions[0].params[1].0,
            Type::ScalarRef(ScalarPlace::Int, true)
        );
        assert!(matches!(
            scalar.functions[0].body[0],
            Stmt::AssignDeref { .. }
        ));
        let borrowed = parse("int f(ref float64 value) { return 0; }").unwrap();
        assert_eq!(
            borrowed.functions[0].params[0].0,
            Type::ScalarRef(ScalarPlace::Float, false)
        );
        for ty in ["own int", "ref void", "mut ref IntVec", "mut Bytes"] {
            assert!(parse(&format!("{ty} f() {{ return 0; }}")).is_err(), "{ty}");
        }
    }

    #[test]
    fn parses_concrete_result_types_in_annotations() {
        let p = parse(
            "struct Status { IntResult length; BytesResult data; }
             IntResult identity(IntResult value) { return value; }
             BytesResult pass(BytesResult value) {
                 BytesResult out = value;
                 return out;
             }",
        )
        .unwrap();
        assert_eq!(p.structs[0].fields[0].0, Type::IntResult);
        assert_eq!(p.structs[0].fields[1].0, Type::BytesResult);
        assert_eq!(p.functions[0].ret, Type::IntResult);
        assert_eq!(p.functions[0].params[0].0, Type::IntResult);
        assert_eq!(p.functions[1].ret, Type::BytesResult);
        assert_eq!(p.functions[1].params[0].0, Type::BytesResult);
        assert!(matches!(
            &p.functions[1].body[0],
            Stmt::Let {
                ty: Type::BytesResult,
                ..
            }
        ));
    }

    #[test]
    fn left_associative_and_unary_postfix() {
        let program = parse("int main() { return -p.x - 3 - 4 * 5; }").expect("valid syntax");
        let Stmt::Return(Expr::Binary(Binary::Sub, ref left, ref right), _) =
            program.functions[0].body[0]
        else {
            panic!("expected subtract");
        };
        assert!(matches!(right.as_ref(), Expr::Binary(Binary::Mul, ..)));
        let Expr::Binary(Binary::Sub, unary, _) = left.as_ref() else {
            panic!("expected left grouping");
        };
        assert!(
            matches!(unary.as_ref(), Expr::Unary(Unary::Neg, inner) if matches!(inner.as_ref(), Expr::Field(..)))
        );
    }

    #[test]
    fn float64_literals_and_integer_literals_remain_distinct() {
        let p = parse("float64 sample(float64[2] x) { return -1.2 + 1e3 * 1.2e-3; }").unwrap();
        let f = &p.functions[0];
        assert_eq!(f.ret, Type::Float);
        assert_eq!(f.params[0].0, Type::Array(Box::new(Type::Float), 2));
        let Stmt::Return(Expr::Binary(Binary::Add, lhs, rhs), _) = &f.body[0] else {
            panic!()
        };
        assert!(
            matches!(lhs.as_ref(), Expr::Unary(Unary::Neg, f) if matches!(f.as_ref(), Expr::Float(v) if *v == 1.2))
        );
        assert!(matches!(rhs.as_ref(), Expr::Binary(Binary::Mul, l, r) if
            matches!(l.as_ref(), Expr::Float(v) if *v == 1000.0) &&
            matches!(r.as_ref(), Expr::Float(v) if *v == 0.0012)));
        for (src, bits) in [
            ("0.0", 0.0_f64.to_bits()),
            ("5E+1", 50.0_f64.to_bits()),
            ("4.9406564584124654e-324", 1),
            ("1.7976931348623157e308", f64::MAX.to_bits()),
        ] {
            assert!(
                matches!(lex(src).unwrap()[0].token, Token::Float(v, _) if v.to_bits() == bits),
                "{src}"
            );
        }
        assert!(matches!(
            lex("9223372036854775807").unwrap()[0].token,
            Token::Int(i64::MAX)
        ));
    }

    #[test]
    fn rejects_unsupported_float_spellings_and_overflow() {
        for s in [
            ".5", "1.", "1.e2", "1e", "1e+", "1e-", "1.0e2e3", "1e2f", "1.0_5", "1e1_2", "0x1.1",
            "1..2", "0.5.2", "1e309", "1.8e308", "1e２", "１.0",
        ] {
            let msg = parse(&format!("float64 f() {{ return {s}; }}")).expect_err(s);
            assert!(msg.starts_with("byte "), "{s}: {msg}");
        }
        // Names never denote special numeric values; resolving an unbound name
        // belongs to the checker, so previously valid bindings remain legal.
        for name in ["NaN", "Inf", "Infinity"] {
            assert!(matches!(lex(name).unwrap()[0].token, Token::Name(n) if n == name));
            parse(&format!("int f(int {name}) {{ return {name}; }}")).unwrap();
        }
        assert!(parse("float64[1.0] f() { return [1.0]; }").is_err());
    }

    #[test]
    fn unicode_escape_decoding_does_not_normalize_and_has_byte_offsets() {
        let source = r#""a\u{E9}e\u{0301}\u{1f642}\u{000000}\u{10ffff}\\u{41}\u{22}""#;
        let tokens = lex(source).unwrap();
        let Token::Text(raw) = tokens[0].token else {
            panic!("expected one string token");
        };
        assert_eq!(tokens[0].end, source.len());
        assert_eq!(
            text_literal(raw, 1).unwrap(),
            "aée\u{301}🙂\0\u{10ffff}\\u{41}\""
        );
        for (src, expected) in [
            (r#""\u{}""#, "byte 4: expected hex digit in Unicode escape"),
            (
                r#""\u{D800}""#,
                "byte 4: Unicode escape is not a scalar value",
            ),
            (
                r#""\u{110000}""#,
                "byte 4: Unicode escape is not a scalar value",
            ),
            (
                r#""\u{0000000}""#,
                "byte 10: Unicode escape has more than six hex digits",
            ),
            (
                r#""\u{1_2}""#,
                "byte 5: expected '}' after Unicode escape digits",
            ),
            (
                r#""\u0041""#,
                "byte 3: expected '{' after Unicode escape marker",
            ),
            (
                r#""π\u{41""#,
                "byte 8: expected '}' after Unicode escape digits",
            ),
        ] {
            assert_eq!(lex(src).unwrap_err().to_string(), expected, "{src}");
        }
    }

    #[test]
    fn integer_base_tokens_are_spanned_and_checked() {
        for (src, expected) in [
            ("0x2_A", Token::Int(42)),
            ("0o5_2", Token::Int(42)),
            ("0b10_1010", Token::Int(42)),
            ("00_42", Token::Int(42)),
            ("0x7fff_ffff_ffff_ffff", Token::Int(i64::MAX)),
            ("0x8000_0000_0000_0000", Token::IntMinMagnitude),
            ("0x8000000000000001", Token::UIntMagnitude(0x8000000000000001)),
            ("18_446_744_073_709_551_615", Token::UIntMagnitude(u64::MAX)),
            ("18_446_744_073_709_551_616", Token::WideMagnitude(18446744073709551616)),
            ("340282366920938463463374607431768211456", Token::Uint256Magnitude(ethnum::U256::from_words(1,0))),
            ("115792089237316195423570985008687907853269984665640564039457584007913129639936", Token::IntegerTooLarge),
            ("0o1000000000000000000000", Token::IntMinMagnitude),
            ("9_223_372_036_854_775_808", Token::IntMinMagnitude),
        ] {
            let tokens = lex(src).unwrap();
            assert_eq!(tokens[0].token, expected, "{src}");
            assert_eq!((tokens[0].byte, tokens[0].end), (0, src.len()), "{src}");
        }
        for (src, expected) in [
            ("0x", "byte 2: expected digit in base-16 integer literal"),
            ("0x_1", "byte 2: integer separator must be between digits"),
            ("0b102", "byte 4: invalid digit in base-2 integer literal"),
            ("0o78", "byte 3: invalid digit in base-8 integer literal"),
            ("0x1g", "byte 3: invalid digit in base-16 integer literal"),
            ("1__2", "byte 1: integer separator must be between digits"),
            ("42_", "byte 2: integer separator must be between digits"),
            (
                "1_2.0",
                "byte 1: separators are not supported in floating-point literals",
            ),
            (
                "1.2_0",
                "byte 3: separators are not supported in floating-point literals",
            ),
            (
                "1e2_0",
                "byte 3: separators are not supported in floating-point literals",
            ),
            ("0x1.2", "byte 3: prefixed float literals are not supported"),
            ("0B1", "byte 1: numeric suffixes are not supported"),
        ] {
            assert_eq!(lex(src).unwrap_err().to_string(), expected, "{src}");
        }
        let mut long = "0b".to_string();
        long.extend(std::iter::repeat_n('0', MAX_SOURCE - 3));
        long.push('1');
        assert_eq!(lex(&long).unwrap()[0].token, Token::Int(1));
    }

    #[test]
    fn rejects_future_features_with_offsets() {
        for program in [
            "import std.io; int main() { return 0; }",
            "int main() { return 0x; }",
            "int main() { return 1__000; }",
            "int main() { mut int a = 0; ++a; return a; }",
            "int main() { return --1; }",
            "int main() { if true { return 1; } return 0; }",
            "int main() { return x.a = 1; }",
            "int main() { return 0; } /* not closed",
            "int main() { return 9223372036854775808; }",
        ] {
            let message = parse(program).expect_err(program);
            assert!(message.starts_with("byte "), "{message}");
        }
    }

    #[test]
    fn parses_arrays_in_signatures_records_and_assignments() {
        let program = parse(
            "struct Batch { bool[2] ready; int64[3] vals; }
             int[3] copy(int[3] data) { return data; }
             int main() {
                 mut int[3] vals = [1, 2, 3,];
                 int[1] order = [0];
                 vals[order[0]] += 2;
                 Batch batch = Batch { ready: [true, false], vals: copy(vals) };
                 if (batch.ready[0]) { return -batch.vals[1] * 2; }
                 return 0;
             }",
        )
        .expect("valid array syntax");
        assert!(
            matches!(program.structs[0].fields[0].0, Type::Array(ref ty, 2) if matches!(ty.as_ref(), Type::Bool))
        );
        assert!(
            matches!(program.functions[0].ret, Type::Array(ref ty, 3) if matches!(ty.as_ref(), Type::Int))
        );
        assert!(
            matches!(program.functions[1].body[0], Stmt::Let { value: Expr::Array(ref items), .. } if items.len() == 3)
        );
        assert!(matches!(
            program.functions[1].body[2],
            Stmt::AssignIndex {
                index: Expr::Index(..),
                op: AssignOp::Add,
                ..
            }
        ));
    }

    #[test]
    fn rejects_bad_arrays_and_bounds_index_chains() {
        for program in [
            "int main() { int[0] a = [1]; return 0; }",
            "int main() { int[65] a = [1]; return 0; }",
            "int main() { int[-1] a = [1]; return 0; }",
            "int main() { int[n] a = [1]; return 0; }",
            "int main() { int[3][2] a = [1]; return 0; }",
            "int main() { int[3] a = []; return 0; }",
            "int main() { mut int[3] a = [1,2,3]; a[1][0] = 4; return 0; }",
        ] {
            assert!(parse(program).is_err(), "{program}");
        }
        let multiple = format!("int main() {{ return [{}1][0]; }}", "1,".repeat(64));
        assert!(parse(&multiple).err().unwrap().contains("exceeds 64"));
        let deep = format!("int main() {{ return a{}; }}", "[0]".repeat(MAX_DEPTH));
        assert!(parse(&deep).err().unwrap().contains("tree depth"));
        let rec = format!(
            "int main() {{ return {}0{}; }}",
            "a[".repeat(MAX_DEPTH),
            "]".repeat(MAX_DEPTH)
        );
        assert!(parse(&rec).err().unwrap().contains("nesting limit"));
    }

    #[test]
    fn enforces_source_and_token_limits() {
        let bytes = " ".repeat(MAX_SOURCE + 1);
        assert!(parse(&bytes)
            .expect_err("too large")
            .contains("source limit"));
        let tokens = format!("int main() {{ {} return 0; }}", "int x = 0;".repeat(2200));
        assert!(parse(&tokens)
            .expect_err("too many tokens")
            .contains("token limit"));
    }

    #[test]
    fn limits_left_associative_field_and_recursive_depth() {
        let left = format!("int main() {{ return 1{}; }}", "+1".repeat(MAX_DEPTH));
        assert!(parse(&left).expect_err("too deep").contains("tree depth"));
        let fields = format!("int main() {{ return p{}; }}", ".x".repeat(MAX_DEPTH));
        assert!(parse(&fields).expect_err("too deep").contains("tree depth"));
        let unary = format!("int main() {{ return {}1; }}", "- ".repeat(MAX_DEPTH));
        assert!(parse(&unary)
            .expect_err("too nested")
            .contains("nesting limit"));
        let blocks = format!(
            "int main() {{{}return 0;{}}}",
            "{".repeat(MAX_DEPTH),
            "}".repeat(MAX_DEPTH)
        );
        assert!(parse(&blocks)
            .expect_err("too many blocks")
            .contains("block nesting limit"));
        let branches = format!(
            "int main() {{ if (false) {{}} {} return 0; }}",
            "else if (false) {} ".repeat(MAX_DEPTH)
        );
        assert!(parse(&branches)
            .expect_err("too many branches")
            .contains("nesting limit"));
    }
}
