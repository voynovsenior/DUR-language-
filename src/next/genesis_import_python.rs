//! Strict metadata-free, scalar Python-source import. Annotations describe
//! the exact-i64 input contract, not a claim about arbitrary Python values.
//! This parser never evaluates Python or launches an external parser.
use super::genesis;
use super::genesis_import_shift::safe_literal_shift;
use std::collections::{BTreeMap, BTreeSet};

const MAX_SOURCE: usize = 65_536;
const MAX_TOKENS: usize = 8192;
const MAX_DEPTH: usize = 32;
const MAX_NAME: usize = 128;
type R<T> = Result<T, String>;

struct Line<'a> {
    number: usize,
    indent: usize,
    words: Vec<&'a str>,
}

fn lines(source: &str) -> R<Vec<Line<'_>>> {
    if source.len() > MAX_SOURCE || !source.is_ascii() {
        return Err("Python import: source must be ASCII and <= 65536 bytes".into());
    }
    let mut result = Vec::new();
    let mut count = 0;
    for (i, line) in source.lines().enumerate() {
        let bytes = line.as_bytes();
        let err = |why: &str| format!("Python import at line {}: {why}", i + 1);
        // Except ordinary CRLF line separators, exclude controls and tabs.
        if bytes.iter().any(|b| !(32..127).contains(b)) {
            return Err(err("unsupported control character or tab"));
        }
        // Reject encoding cookies rather than having to emulate Python's
        // source decoding (notably encodings that transform ASCII bytes).
        if i < 2
            && line.split_once('#').is_some_and(|(_, comment)| {
                comment.contains("coding:") || comment.contains("coding=")
            })
        {
            return Err(err("source encoding declaration unsupported"));
        }
        let indent = bytes.iter().take_while(|b| **b == b' ').count();
        let mut at = indent;
        let mut words = Vec::new();
        while at < bytes.len() {
            if bytes[at] == b' ' {
                at += 1;
                continue;
            }
            if bytes[at] == b'#' {
                break;
            }
            let start = at;
            if bytes[at].is_ascii_alphanumeric() || bytes[at] == b'_' {
                at += 1;
                while at < bytes.len() && (bytes[at].is_ascii_alphanumeric() || bytes[at] == b'_') {
                    at += 1;
                }
            } else if matches!(
                bytes.get(at..at + 2),
                Some(b"->" | b"==" | b"!=" | b"<=" | b">=" | b"<<" | b">>")
            ) {
                at += 2;
            } else if b"(),:=<>-&|^~".contains(&bytes[at]) {
                at += 1;
            } else {
                return Err(err("unsupported token"));
            }
            count += 1;
            if count > MAX_TOKENS {
                return Err(err("token limit exceeded"));
            }
            words.push(&line[start..at]);
        }
        if !words.is_empty() {
            if indent % 4 != 0 || indent > 4 * 17 {
                return Err(err("indentation must be bounded multiples of four spaces"));
            }
            result.push(Line {
                number: i + 1,
                indent,
                words,
            });
        }
    }
    Ok(result)
}

fn name_ok(s: &str) -> bool {
    const RESERVED: &[&str] = &[
        "False", "None", "True", "and", "as", "assert", "async", "await", "break", "class",
        "continue", "def", "del", "elif", "else", "except", "finally", "for", "from", "global",
        "if", "import", "in", "is", "lambda", "nonlocal", "not", "or", "pass", "raise", "return",
        "try", "while", "with", "yield", "match", "case", "type", "int",
    ];
    !s.is_empty()
        && s.len() <= MAX_NAME
        && !s.starts_with("__")
        && !RESERVED.contains(&s)
        && s.as_bytes()[0].is_ascii_alphabetic()
        && s.bytes().all(|b| b.is_ascii_alphanumeric() || b == b'_')
}

struct Expr<'a, 'b> {
    words: &'b [&'a str],
    at: usize,
    number: usize,
    bindings: &'b BTreeSet<&'a str>,
    functions: &'b BTreeMap<&'a str, usize>,
}
impl<'a, 'b> Expr<'a, 'b> {
    fn new(
        line: &'b Line<'a>,
        bindings: &'b BTreeSet<&'a str>,
        functions: &'b BTreeMap<&'a str, usize>,
    ) -> Self {
        Self {
            words: &line.words,
            at: 0,
            number: line.number,
            bindings,
            functions,
        }
    }
    fn peek(&self) -> &'a str {
        self.words.get(self.at).copied().unwrap_or("")
    }
    fn error(&self, why: &str) -> String {
        format!("Python import at line {}: {why}", self.number)
    }
    fn eat(&mut self, s: &str) -> bool {
        if self.peek() == s {
            self.at += 1;
            true
        } else {
            false
        }
    }
    fn need(&mut self, s: &str) -> R<()> {
        if self.eat(s) {
            Ok(())
        } else {
            Err(self.error(&format!("expected {s:?}")))
        }
    }
    fn end(&self) -> R<()> {
        if self.peek().is_empty() {
            Ok(())
        } else {
            Err(self.error("unexpected trailing tokens"))
        }
    }
    fn name(&mut self) -> R<&'a str> {
        let s = self.peek();
        if !name_ok(s) {
            return Err(self.error("expected a simple nonreserved identifier"));
        }
        self.at += 1;
        Ok(s)
    }
    fn literal(&mut self, negative: bool) -> R<String> {
        let s = self.peek();
        if s.is_empty()
            || s.len() > 19
            || !s.bytes().all(|b| b.is_ascii_digit())
            || (s.len() > 1 && s.starts_with('0'))
        {
            return Err(self.error("expected canonical decimal i64 literal"));
        }
        let n = format!("{}{s}", if negative { "-" } else { "" })
            .parse::<i64>()
            .map_err(|_| self.error("literal outside i64"))?;
        self.at += 1;
        Ok(n.to_string())
    }
    fn bitwise(&mut self, depth: usize, minimum: u8) -> R<String> {
        if depth >= MAX_DEPTH {
            return Err(self.error("expression nesting limit exceeded"));
        }
        let mut lhs = self.prefix(depth)?;
        loop {
            let op = self.peek();
            let priority = match op {
                "|" => 1,
                "^" => 2,
                "&" => 3,
                "<<" | ">>" => 4,
                _ => break,
            };
            if priority < minimum {
                break;
            }
            self.at += 1;
            let rhs = self.bitwise(depth + 1, priority + 1)?;
            if matches!(op, "<<" | ">>") && !safe_literal_shift(&lhs, &rhs, op) {
                return Err(self.error(
                    "shift requires two signed i64 literals, valid count and signed result",
                ));
            }
            if lhs.len() + rhs.len() + 5 > MAX_SOURCE {
                return Err(self.error("translated expression exceeds limit"));
            }
            lhs = format!("({lhs} {op} {rhs})");
        }
        Ok(lhs)
    }
    fn boolean_group(&self) -> bool {
        if self.peek() != "(" {
            return false;
        }
        let mut depth = 0usize;
        let mut boolean = false;
        for word in &self.words[self.at..] {
            match *word {
                "(" => depth += 1,
                ")" => {
                    depth -= 1;
                    if depth == 0 {
                        return boolean;
                    }
                }
                "==" | "!=" | "<" | "<=" | ">" | ">=" | "and" | "or" | "not" | "True" | "False" => {
                    boolean = true
                }
                _ => {}
            }
        }
        false
    }

    fn condition(&mut self, depth: usize, minimum: u8) -> R<String> {
        if depth >= MAX_DEPTH {
            return Err(self.error("condition nesting limit exceeded"));
        }
        let mut left = self.condition_atom(depth)?;
        loop {
            let (priority, op) = match self.peek() {
                "or" => (1, "||"),
                "and" => (2, "&&"),
                _ => break,
            };
            if priority < minimum {
                break;
            }
            self.at += 1;
            let right = self.condition(depth + 1, priority + 1)?;
            if left.len() + right.len() + 8 > MAX_SOURCE {
                return Err(self.error("translated condition exceeds limit"));
            }
            left = format!("({left}) {op} ({right})");
        }
        Ok(left)
    }

    fn condition_atom(&mut self, depth: usize) -> R<String> {
        if depth >= MAX_DEPTH {
            return Err(self.error("condition nesting limit exceeded"));
        }
        // Python not binds after comparisons but before and/or.
        if self.eat("not") {
            let child = self.condition_atom(depth + 1)?;
            if child.len() + 3 > MAX_SOURCE {
                return Err(self.error("translated condition exceeds limit"));
            }
            return Ok(format!("!({child})"));
        }
        // Python bool is distinct from the admitted exact-int domain.
        // Its literals are accepted in conditions only; never in bitwise
        // expressions, comparisons, values or call arguments.
        if self.eat("True") {
            return Ok("true".into());
        }
        if self.eat("False") {
            return Ok("false".into());
        }
        if self.boolean_group() {
            self.need("(")?;
            let child = self.condition(depth + 1, 1)?;
            self.need(")")?;
            return Ok(format!("({child})"));
        }
        let left = self.bitwise(depth, 1)?;
        let cmp = self.peek();
        if !matches!(cmp, "==" | "!=" | "<" | "<=" | ">" | ">=") {
            return Err(self.error("condition requires one i64 comparison"));
        }
        self.at += 1;
        let right = self.bitwise(depth, 1)?;
        if left.len() + right.len() + 4 > MAX_SOURCE {
            return Err(self.error("translated condition exceeds limit"));
        }
        Ok(format!("{left} {cmp} {right}"))
    }

    fn prefix(&mut self, depth: usize) -> R<String> {
        if depth >= MAX_DEPTH {
            return Err(self.error("expression nesting limit exceeded"));
        }
        if self.eat("~") {
            let child = self.prefix(depth + 1)?;
            if child.len() + 3 > MAX_SOURCE {
                return Err(self.error("translated expression exceeds limit"));
            }
            return Ok(format!("(~{child})"));
        }
        if self.eat("-") {
            // Only a signed literal, not unbounded Python unary arithmetic.
            return self.literal(true);
        }
        if self.eat("(") {
            let expr = self.bitwise(depth + 1, 1)?;
            self.need(")")?;
            return Ok(expr);
        }
        if self
            .peek()
            .as_bytes()
            .first()
            .is_some_and(|b| b.is_ascii_digit())
        {
            return self.literal(false);
        }
        let name = self.name()?;
        if self.eat("(") {
            let count = self
                .functions
                .get(name)
                .copied()
                .filter(|_| !self.bindings.contains(name))
                .ok_or_else(|| self.error("calls require an earlier declared pure function"))?;
            let mut args = Vec::new();
            if !self.eat(")") {
                loop {
                    if args.len() == 16 {
                        return Err(self.error("too many arguments"));
                    }
                    args.push(self.bitwise(depth + 1, 1)?);
                    if self.eat(")") {
                        break;
                    }
                    self.need(",")?;
                    if self.eat(")") {
                        break;
                    }
                }
            }
            if args.len() != count {
                return Err(self.error("unexpected argument count"));
            }
            let expr = format!("{name}({})", args.join(", "));
            if expr.len() > MAX_SOURCE {
                return Err(self.error("translated call exceeds limit"));
            }
            Ok(expr)
        } else if self.bindings.contains(name) {
            Ok(name.to_string())
        } else {
            Err(self.error("unknown integer binding"))
        }
    }
}

struct Parser<'a> {
    lines: Vec<Line<'a>>,
    at: usize,
    functions: BTreeMap<&'a str, usize>,
    out: String,
}
fn append(out: &mut String, text: &str) -> R<()> {
    if text.len() > MAX_SOURCE.saturating_sub(out.len()) {
        return Err("Python import: translated source exceeds limit".into());
    }
    out.push_str(text);
    Ok(())
}
impl<'a> Parser<'a> {
    fn line(&self, indent: usize) -> R<&Line<'a>> {
        self.lines
            .get(self.at)
            .filter(|l| l.indent == indent)
            .ok_or_else(|| format!("Python import: expected statement at indentation {indent}"))
    }
    fn terminal(&mut self, indent: usize, depth: usize, scope: &BTreeSet<&'a str>) -> R<()> {
        let mut e = Expr::new(self.line(indent)?, scope, &self.functions);
        if e.eat("if") {
            if depth >= 16 {
                return Err(e.error("branch depth exceeds 16"));
            }
            let condition = e.condition(0, 1)?;
            e.need(":")?;
            e.end()?;
            append(&mut self.out, &format!("if ({condition}) {{\n"))?;
            self.at += 1;
            self.terminal(indent + 4, depth + 1, scope)?;
            let mut other = Expr::new(self.line(indent)?, scope, &self.functions);
            other.need("else")?;
            other.need(":")?;
            other.end()?;
            append(&mut self.out, "} else {\n")?;
            self.at += 1;
            self.terminal(indent + 4, depth + 1, scope)?;
            append(&mut self.out, "}\n")
        } else {
            e.need("return")?;
            let value = e.bitwise(0, 1)?;
            e.end()?;
            append(&mut self.out, &format!("return {value};\n"))?;
            self.at += 1;
            Ok(())
        }
    }
    fn function(&mut self) -> R<()> {
        let mut scope = BTreeSet::new();
        let mut e = Expr::new(self.line(0)?, &scope, &self.functions);
        e.need("def")?;
        let name = e.name()?;
        if self.functions.len() >= 128 || self.functions.contains_key(name) {
            return Err(e.error("duplicate or excessive functions"));
        }
        e.need("(")?;
        let mut params = Vec::new();
        if !e.eat(")") {
            loop {
                let p = e.name()?;
                if params.len() >= 16
                    || params.contains(&p)
                    || p == name
                    || self.functions.contains_key(p)
                {
                    return Err(e.error("duplicate or shadowing parameter"));
                }
                e.need(":")?;
                e.need("int")?;
                params.push(p);
                if e.eat(")") {
                    break;
                }
                e.need(",")?;
                if e.eat(")") {
                    break;
                }
            }
        }
        e.need("->")?;
        e.need("int")?;
        e.need(":")?;
        e.end()?;
        let decl = params
            .iter()
            .map(|p| format!("int {p}"))
            .collect::<Vec<_>>()
            .join(", ");
        scope.extend(params.iter().copied());
        append(&mut self.out, &format!("int {name}({decl}) {{\n"))?;
        self.at += 1;
        while self
            .lines
            .get(self.at)
            .is_some_and(|l| l.indent == 4 && !matches!(l.words[0], "return" | "if"))
        {
            let mut local = Expr::new(self.line(4)?, &scope, &self.functions);
            let n = local.name()?;
            if scope.contains(n) || self.functions.contains_key(n) || n == name {
                return Err(local.error("duplicate or shadowing local"));
            }
            local.need(":")?;
            local.need("int")?;
            local.need("=")?;
            let value = local.bitwise(0, 1)?;
            local.end()?;
            scope.insert(n);
            append(&mut self.out, &format!("int {n} = {value};\n"))?;
            self.at += 1;
        }
        self.terminal(4, 0, &scope)?;
        append(&mut self.out, "}\n")?;
        self.functions.insert(name, params.len());
        Ok(())
    }
}

/// Admit only explicitly int-annotated, pure, bounded functions. Every
/// argument and result is an exact signed i64; unsupported Python is rejected.
pub fn import_python(source: &str) -> R<String> {
    let mut p = Parser {
        lines: lines(source)?,
        at: 0,
        functions: BTreeMap::new(),
        out: String::new(),
    };
    while p.at < p.lines.len() {
        p.function()?;
    }
    let mut depth = 0usize;
    for b in p.out.bytes() {
        if b == b'(' {
            depth += 1;
            if depth > 48 {
                return Err("Python import: translated expression nesting limit exceeded".into());
            }
        } else if b == b')' {
            depth = depth
                .checked_sub(1)
                .ok_or("Python import: invalid rendered balance")?;
        }
    }
    if depth != 0 {
        return Err("Python import: invalid rendered balance".into());
    }
    genesis::lower(&p.out)
        .map_err(|why| format!("Python import: DUR subset rejected translation: {why}"))?;
    Ok(p.out)
}
