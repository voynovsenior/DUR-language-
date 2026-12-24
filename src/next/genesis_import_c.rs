//! Strict metadata-free importer for an explicitly bounded C11 scalar subset.
//! Pure int64_t function definitions only; source is never executed.
//! Signed overflow is checked in DUR, whereas plain C has undefined behavior.
//! Equivalence is limited to defined C inputs; this is not a general C parser.
//! The selected LP64/LLP64-like targets (ARM64/x86-64) have 32-bit int and
//! signed 64-bit int64_t. Pure int32 literal expressions must not overflow
//! or divide by zero. Division/remainder use signed truncation toward zero;
//! checked i64 semantics apply where the C expression has signed 64-bit type,
//! including traps for the zero divisor and MIN / -1 or MIN % -1.
//! Bitwise operations use the full two's-complement pattern and preserve C
//! precedence. Signed int32 literal-only expressions are sign-extended into
//! DUR i64; sign extension commutes with &, |, ^ and ~, and intermediate
//! i32 arithmetic remains checked before any usual arithmetic conversion.
//! A headerless fragment assumes int64_t is already defined. Its logical
//! int64_t main is DUR's entry function, not an ISO C hosted main signature.
use super::genesis::lower;
use std::collections::{BTreeMap, BTreeSet};

const MAX_SOURCE: usize = 65_536;
const MAX_TOKENS: usize = 10_000;
const MAX_DEPTH: usize = 48;
type R<T> = Result<T, String>;

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
enum Token<'a> {
    Name(&'a str),
    Num(&'a str),
    Sym(&'a str),
    Eof,
}

fn lex(mut source: &str) -> R<Vec<Token<'_>>> {
    if source.len() > MAX_SOURCE
        || !source.is_ascii()
        || source.contains('\\')
        || source.contains("??")
        || source.contains('\0')
        || source
            .as_bytes()
            .iter()
            .enumerate()
            .any(|(i, &b)| b == b'\r' && source.as_bytes().get(i + 1) != Some(&b'\n'))
    {
        return Err("C import source size/encoding or preprocessing escape rejected".into());
    }
    source = source.trim_start_matches(|c: char| c.is_ascii_whitespace());
    if source.starts_with('#') {
        let (header, remaining) = source
            .split_once('\n')
            .ok_or("C import missing definitions")?;
        if header.trim_end_matches('\r') != "#include <stdint.h>" {
            return Err("only exact #include <stdint.h> is admitted".into());
        }
        source = remaining;
    }
    let bytes = source.as_bytes();
    let mut i = 0;
    let mut tokens = Vec::new();
    while i < bytes.len() {
        let start = i;
        let c = bytes[i];
        if c.is_ascii_whitespace() {
            i += 1;
            continue;
        }
        if source[i..].starts_with("//") {
            i = source[i..].find('\n').map_or(bytes.len(), |n| i + n + 1);
            continue;
        }
        if source[i..].starts_with("/*") {
            i += 2;
            i += source[i..].find("*/").ok_or("unterminated C comment")? + 2;
            continue;
        }
        let tok = if c.is_ascii_alphabetic() || c == b'_' {
            i += 1;
            while i < bytes.len() && (bytes[i].is_ascii_alphanumeric() || bytes[i] == b'_') {
                i += 1;
            }
            Token::Name(&source[start..i])
        } else if c.is_ascii_digit() {
            i += 1;
            while i < bytes.len() && bytes[i].is_ascii_digit() {
                i += 1;
            }
            Token::Num(&source[start..i])
        } else {
            let tail = &source[i..];
            if [
                "++", "--", "->", "<<", ">>", "+=", "-=", "*=", "/=", "%=", "&=", "|=", "^=",
            ]
            .iter()
            .any(|op| tail.starts_with(op))
            {
                return Err("C importer rejects mutation, pointer and shift syntax".into());
            }
            if ["==", "!=", "<=", ">=", "&&", "||"]
                .iter()
                .any(|op| tail.starts_with(op))
            {
                i += 2;
            } else if b"(){};,+-*/%<>=&|^~!".contains(&c) {
                i += 1;
            } else {
                return Err(format!("unsupported C character at byte {start}"));
            }
            Token::Sym(&source[start..i])
        };
        if tokens.len() >= MAX_TOKENS {
            return Err("C import token limit".into());
        }
        tokens.push(tok);
    }
    tokens.push(Token::Eof);
    Ok(tokens)
}

fn valid_name(s: &str) -> bool {
    !s.starts_with('_')
        && !s.ends_with("_t")
        && !s.starts_with("INT")
        && !s.starts_with("UINT")
        && !s.starts_with("PTRDIFF")
        && !s.starts_with("SIZE_")
        && !s.starts_with("SIG_ATOMIC")
        && !s.starts_with("WCHAR")
        && !s.starts_with("WINT")
        && s.len() <= 128
        && !matches!(
            s,
            "auto"
                | "break"
                | "case"
                | "char"
                | "const"
                | "continue"
                | "default"
                | "do"
                | "double"
                | "else"
                | "enum"
                | "extern"
                | "float"
                | "for"
                | "goto"
                | "if"
                | "inline"
                | "int"
                | "long"
                | "register"
                | "restrict"
                | "return"
                | "short"
                | "signed"
                | "sizeof"
                | "static"
                | "struct"
                | "switch"
                | "typedef"
                | "union"
                | "unsigned"
                | "void"
                | "volatile"
                | "while"
                | "int64_t"
        )
}

struct Expr {
    text: String,
    boolean: bool,
    depth: usize,
    // Some only for a pure expression of C signed int (32-bit) literals.
    small: Option<i32>,
}
impl Expr {
    fn leaf(text: String) -> Self {
        Self {
            text,
            boolean: false,
            depth: 1,
            small: None,
        }
    }
    fn bounded(text: String, boolean: bool, depth: usize) -> R<Self> {
        if text.len() > MAX_SOURCE || depth > MAX_DEPTH {
            return Err("C import expression limit".into());
        }
        Ok(Self {
            text,
            boolean,
            depth,
            small: None,
        })
    }
    fn integer(self) -> R<Self> {
        if self.boolean {
            Err("C import comparison admitted only as terminal if condition".into())
        } else {
            Ok(self)
        }
    }
}

struct Parser<'a> {
    tokens: Vec<Token<'a>>,
    pos: usize,
    // Functions must be defined before use (no implicit C declarations).
    known: BTreeMap<&'a str, usize>,
    bindings: BTreeSet<&'a str>,
    output: String,
}
impl<'a> Parser<'a> {
    fn peek(&self) -> Token<'a> {
        self.tokens[self.pos]
    }
    fn take(&mut self) -> Token<'a> {
        let t = self.peek();
        if t != Token::Eof {
            self.pos += 1;
        }
        t
    }
    fn accept(&mut self, t: Token<'_>) -> bool {
        if self.peek() == t {
            self.take();
            true
        } else {
            false
        }
    }
    fn expect(&mut self, t: Token<'_>) -> R<()> {
        if self.accept(t) {
            Ok(())
        } else {
            Err(format!("C import expected {t:?}, found {:?}", self.peek()))
        }
    }
    fn name(&mut self) -> R<&'a str> {
        if let Token::Name(s) = self.take() {
            if valid_name(s) {
                return Ok(s);
            }
        }
        Err("invalid or reserved C identifier".into())
    }
    fn push(&mut self, s: &str) -> R<()> {
        if s.len() > MAX_SOURCE - self.output.len() {
            return Err("C import output source limit".into());
        }
        self.output.push_str(s);
        Ok(())
    }
    fn primary(&mut self, nesting: usize) -> R<Expr> {
        if nesting > MAX_DEPTH {
            return Err("C import recursion limit".into());
        }
        match self.take() {
            Token::Num(n) => {
                if n.len() > 1 && n.starts_with('0') {
                    return Err("C import octal literals not admitted".into());
                }
                let value = n
                    .parse::<i64>()
                    .map_err(|_| "C import requires signed decimal i64 literals")?;
                let mut e = Expr::leaf(value.to_string());
                e.small = i32::try_from(value).ok();
                Ok(e)
            }
            Token::Name(s) if valid_name(s) => {
                if self.accept(Token::Sym("(")) {
                    if self.bindings.contains(s) {
                        return Err("C import local cannot be called".into());
                    }
                    let n = *self
                        .known
                        .get(s)
                        .ok_or("C import call target must be an earlier defined function")?;
                    let mut arguments = Vec::new();
                    let mut depth = 1;
                    if !self.accept(Token::Sym(")")) {
                        loop {
                            let arg = self.expr(1, nesting + 1)?.integer()?;
                            depth = depth.max(arg.depth + 1);
                            arguments.push(arg.text);
                            if arguments.len() > 16 {
                                return Err("C import argument limit".into());
                            }
                            if !self.accept(Token::Sym(",")) {
                                break;
                            }
                        }
                        self.expect(Token::Sym(")"))?;
                    }
                    if arguments.len() != n {
                        return Err("C import function arity mismatch".into());
                    }
                    Expr::bounded(format!("{s}({})", arguments.join(", ")), false, depth)
                } else {
                    if !self.bindings.contains(s) {
                        return Err("C import unknown integer binding".into());
                    }
                    Ok(Expr::leaf(s.into()))
                }
            }
            Token::Sym("!") => {
                let inner = self.primary(nesting + 1)?;
                if !inner.boolean {
                    return Err("C import logical not requires a comparison condition".into());
                }
                Expr::bounded(format!("(!({}))", inner.text), true, inner.depth + 1)
            }
            Token::Sym("~") => {
                let inner = self.primary(nesting + 1)?.integer()?;
                let mut result =
                    Expr::bounded(format!("(~({}))", inner.text), false, inner.depth + 1)?;
                result.small = inner.small.map(|v| !v);
                Ok(result)
            }
            Token::Sym("-") => {
                let inner = self.primary(nesting + 1)?.integer()?;
                let mut result =
                    Expr::bounded(format!("(-({}))", inner.text), false, inner.depth + 1)?;
                result.small = match inner.small {
                    Some(v) => Some(
                        v.checked_neg()
                            .ok_or("C int32 literal expression overflow")?,
                    ),
                    None => None,
                };
                Ok(result)
            }
            Token::Sym("(") => {
                let e = self.expr(1, nesting + 1)?;
                self.expect(Token::Sym(")"))?;
                Ok(e)
            }
            _ => Err("unsupported C expression".into()),
        }
    }
    fn expr(&mut self, min_prec: u8, nesting: usize) -> R<Expr> {
        if nesting > MAX_DEPTH {
            return Err("C import recursion limit".into());
        }
        let mut left = self.primary(nesting)?;
        while let Token::Sym(op) = self.peek() {
            let prec = match op {
                "||" => 1,
                "&&" => 2,
                "|" => 3,
                "^" => 4,
                "&" => 5,
                "==" | "!=" => 6,
                "<" | "<=" | ">" | ">=" => 7,
                "+" | "-" => 8,
                "*" | "/" | "%" => 9,
                _ => break,
            };
            if prec < min_prec {
                break;
            }
            self.take();
            let right = self.expr(prec + 1, nesting + 1)?;
            if matches!(op, "&&" | "||") {
                if !left.boolean || !right.boolean {
                    return Err("C import logical operators require comparison conditions".into());
                }
                let depth = left.depth.max(right.depth) + 1;
                left = Expr::bounded(format!("({} {op} {})", left.text, right.text), true, depth)?;
                continue;
            }
            let right = right.integer()?;
            left = left.integer()?;
            let depth = left.depth.max(right.depth) + 1;
            let small = match (left.small, right.small, op) {
                (Some(a), Some(b), "+") => Some(
                    a.checked_add(b)
                        .ok_or("C int32 literal expression overflow")?,
                ),
                (Some(a), Some(b), "-") => Some(
                    a.checked_sub(b)
                        .ok_or("C int32 literal expression overflow")?,
                ),
                (Some(a), Some(b), "*") => Some(
                    a.checked_mul(b)
                        .ok_or("C int32 literal expression overflow")?,
                ),
                (Some(a), Some(b), "/") => Some(
                    a.checked_div(b)
                        .ok_or("C int32 literal division overflow or zero divisor")?,
                ),
                (Some(a), Some(b), "%") => Some(
                    a.checked_rem(b)
                        .ok_or("C int32 literal remainder overflow or zero divisor")?,
                ),
                (Some(a), Some(b), "&") => Some(a & b),
                (Some(a), Some(b), "|") => Some(a | b),
                (Some(a), Some(b), "^") => Some(a ^ b),
                _ => None,
            };
            left = Expr::bounded(
                format!("({} {op} {})", left.text, right.text),
                matches!(op, "==" | "!=" | "<" | "<=" | ">" | ">="),
                depth,
            )?;
            left.small = small;
        }
        Ok(left)
    }
    fn ret(&mut self, indent: &str) -> R<()> {
        self.expect(Token::Name("return"))?;
        let expr = self.expr(1, 0)?.integer()?;
        self.expect(Token::Sym(";"))?;
        self.push(&format!("{indent}return {};\n", expr.text))
    }
    fn terminal(&mut self, depth: usize) -> R<()> {
        let indent = "    ".repeat(depth + 1);
        if self.accept(Token::Name("if")) {
            if depth >= 16 {
                return Err("C import branch depth exceeds 16".into());
            }
            self.expect(Token::Sym("("))?;
            let cond = self.expr(1, 0)?;
            if !cond.boolean {
                return Err("C import if requires signed comparison condition".into());
            }
            self.expect(Token::Sym(")"))?;
            self.expect(Token::Sym("{"))?;
            self.push(&format!("{indent}if ({}) {{\n", cond.text))?;
            self.terminal(depth + 1)?;
            self.expect(Token::Sym("}"))?;
            self.expect(Token::Name("else"))?;
            self.expect(Token::Sym("{"))?;
            self.push(&format!("{indent}}} else {{\n"))?;
            self.terminal(depth + 1)?;
            self.expect(Token::Sym("}"))?;
            self.push(&format!("{indent}}}\n"))?;
        } else {
            self.ret(&indent)?;
        }
        Ok(())
    }
    fn function(&mut self) -> R<()> {
        self.expect(Token::Name("int64_t"))?;
        let name = self.name()?;
        if self.known.contains_key(name) {
            return Err("C import duplicate function".into());
        }
        self.bindings.clear();
        self.expect(Token::Sym("("))?;
        let mut params = Vec::new();
        if self.accept(Token::Name("void")) {
            self.expect(Token::Sym(")"))?;
        } else if !self.accept(Token::Sym(")")) {
            loop {
                self.expect(Token::Name("int64_t"))?;
                let param = self.name()?;
                if !self.bindings.insert(param) {
                    return Err("C import duplicate parameter".into());
                }
                params.push(format!("int {param}"));
                if params.len() > 16 {
                    return Err("C import parameter limit".into());
                }
                if !self.accept(Token::Sym(",")) {
                    break;
                }
            }
            self.expect(Token::Sym(")"))?;
        }
        self.expect(Token::Sym("{"))?;
        self.push(&format!("int {name}({}) {{\n", params.join(", ")))?;
        while matches!(self.peek(), Token::Name("const" | "int64_t")) {
            let before = self.accept(Token::Name("const"));
            self.expect(Token::Name("int64_t"))?;
            if !before {
                self.accept(Token::Name("const"));
            }
            let local = self.name()?;
            // C scope starts at the declaration itself; reject shadowing to
            // avoid differing source-level scope or uninitialized self-use.
            if self.bindings.contains(local) || self.known.contains_key(local) {
                return Err("C import local shadowing rejected".into());
            }
            self.expect(Token::Sym("="))?;
            let expr = self.expr(1, 0)?.integer()?;
            self.expect(Token::Sym(";"))?;
            self.bindings.insert(local);
            self.push(&format!("    int {local} = {};\n", expr.text))?;
        }
        self.terminal(0)?;
        self.expect(Token::Sym("}"))?;
        self.push("}\n\n")?;
        self.known.insert(name, params.len());
        if self.known.len() > 128 {
            return Err("C import function limit".into());
        }
        Ok(())
    }
}

/// Import bounded, pure scalar C11 function definitions into checked DUR.
/// Metadata or compilation of the C source is not required.
pub fn import_c(source: &str) -> R<String> {
    let mut p = Parser {
        tokens: lex(source)?,
        pos: 0,
        known: BTreeMap::new(),
        bindings: BTreeSet::new(),
        output: String::new(),
    };
    while p.peek() != Token::Eof {
        p.function()?;
    }
    lower(&p.output).map_err(|why| format!("C import rejected by DUR admission: {why}"))?;
    Ok(p.output)
}
