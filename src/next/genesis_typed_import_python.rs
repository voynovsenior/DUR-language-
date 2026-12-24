//! Source-only Python 3 to the opt-in typed Genesis IR8 subset. This parser
//! never executes Python or invokes a foreign parser. Boolean values are exact
//! bool within this closed, pure program, not Python's general truthiness.
//! `main() -> int` returns only explicit signed i64 decimal literals.
use super::genesis_typed::lower;
use std::collections::{BTreeMap, BTreeSet};

const MAX_SOURCE: usize = 65_536;
const MAX_TOKENS: usize = 8192;
const MAX_DEPTH: usize = 32;
type R<T> = Result<T, String>;
struct Line<'a> {
    number: usize,
    indent: usize,
    words: Vec<&'a str>,
}
fn lines(source: &str) -> R<Vec<Line<'_>>> {
    if source.len() > MAX_SOURCE
        || !source.is_ascii()
        || source
            .as_bytes()
            .iter()
            .enumerate()
            .any(|(i, &b)| b == b'\r' && source.as_bytes().get(i + 1) != Some(&b'\n'))
    {
        return Err("typed Python import requires ASCII <= 65536 bytes and LF/CRLF".into());
    }
    let mut result = Vec::new();
    let mut count = 0;
    for (i, line) in source.lines().enumerate() {
        let bytes = line.as_bytes();
        let error = |s: &str| format!("typed Python import line {}: {s}", i + 1);
        if bytes.iter().any(|b| !(32..127).contains(b)) {
            return Err(error("tabs/control characters unsupported"));
        }
        let indent = bytes.iter().take_while(|b| **b == b' ').count();
        let mut at = indent;
        let mut words = Vec::new();
        while at < bytes.len() {
            if bytes[at] == b' ' {
                at += 1;
                continue;
            }
            let start = at;
            if bytes[at].is_ascii_alphanumeric() || bytes[at] == b'_' {
                at += 1;
                while at < bytes.len() && (bytes[at].is_ascii_alphanumeric() || bytes[at] == b'_') {
                    at += 1;
                }
            } else if matches!(bytes.get(at..at + 2), Some(b"->" | b"==" | b"!=")) {
                at += 2;
            } else if b"(),:=-".contains(&bytes[at]) {
                at += 1;
            } else {
                return Err(error(
                    "unsupported token (including comments, encoding and continuation directives)",
                ));
            }
            count += 1;
            if count > MAX_TOKENS {
                return Err(error("token limit"));
            }
            words.push(&line[start..at]);
        }
        if !words.is_empty() {
            if indent % 4 != 0 || indent > 4 * 17 {
                return Err(error(
                    "indentation must be bounded multiples of four spaces",
                ));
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
        "try", "while", "with", "yield", "match", "case", "type", "int", "bool", "main",
    ];
    s.len() <= 128
        && s.as_bytes().first().is_some_and(u8::is_ascii_alphabetic)
        && s.bytes().all(|b| b.is_ascii_alphanumeric() || b == b'_')
        && !RESERVED.contains(&s)
}
struct BoolExpr {
    text: String,
    lazy: bool,
}
impl BoolExpr {
    fn simple(text: impl Into<String>) -> Self {
        Self {
            text: text.into(),
            lazy: false,
        }
    }
}
struct Expr<'a, 'b> {
    words: &'b [&'a str],
    at: usize,
    line: usize,
    scope: &'b BTreeSet<&'a str>,
    functions: &'b BTreeMap<&'a str, usize>,
}
impl<'a, 'b> Expr<'a, 'b> {
    fn new(
        line: &'b Line<'a>,
        scope: &'b BTreeSet<&'a str>,
        functions: &'b BTreeMap<&'a str, usize>,
    ) -> Self {
        Self {
            words: &line.words,
            at: 0,
            line: line.number,
            scope,
            functions,
        }
    }
    fn peek(&self) -> &'a str {
        self.words.get(self.at).copied().unwrap_or("")
    }
    fn error(&self, m: &str) -> String {
        format!("typed Python import line {}: {m}", self.line)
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
        let n = self.peek();
        if !name_ok(n) {
            return Err(self.error("invalid or reserved name"));
        }
        self.at += 1;
        Ok(n)
    }
    fn bounded(&self, depth: usize) -> R<()> {
        if depth > MAX_DEPTH {
            Err(self.error("expression depth limit"))
        } else {
            Ok(())
        }
    }
    fn atom(&mut self, depth: usize, allow_lazy: bool) -> R<BoolExpr> {
        self.bounded(depth)?;
        if self.eat("(") {
            let e = if allow_lazy {
                self.logical_or(depth + 1)?
            } else {
                self.logical_not(depth + 1, false)?
            };
            self.need(")")?;
            return Ok(BoolExpr {
                text: format!("({})", e.text),
                lazy: e.lazy,
            });
        }
        if self.eat("True") {
            return Ok(BoolExpr::simple("true"));
        }
        if self.eat("False") {
            return Ok(BoolExpr::simple("false"));
        }
        let n = self.name()?;
        if self.eat("(") {
            if self.scope.contains(n) {
                return Err(self.error("cannot call Bool binding"));
            }
            let argc = *self
                .functions
                .get(n)
                .ok_or_else(|| self.error("only earlier pure Bool functions may be called"))?;
            let mut args = Vec::new();
            if !self.eat(")") {
                loop {
                    if args.len() >= argc {
                        return Err(self.error("call arity mismatch"));
                    }
                    args.push(self.logical_not(depth + 1, false)?.text);
                    if self.eat(")") {
                        break;
                    }
                    self.need(",")?;
                }
            }
            if args.len() != argc {
                return Err(self.error("call arity mismatch"));
            }
            return Ok(BoolExpr::simple(format!("{n}({})", args.join(", "))));
        }
        if !self.scope.contains(n) {
            return Err(self.error("unbound Bool identifier"));
        }
        Ok(BoolExpr::simple(n))
    }
    fn equality(&mut self, depth: usize, allow_lazy: bool) -> R<BoolExpr> {
        let lhs = self.atom(depth, allow_lazy)?;
        if matches!(self.peek(), "==" | "!=") {
            let op = self.peek();
            self.at += 1;
            let rhs = self.atom(depth + 1, allow_lazy)?;
            if lhs.lazy || rhs.lazy {
                return Err(self.error("lazy comparison operands unsupported"));
            }
            if matches!(self.peek(), "==" | "!=") {
                return Err(self.error("Python chained comparisons unsupported"));
            }
            return Ok(BoolExpr::simple(format!(
                "({} {op} {})",
                lhs.text, rhs.text
            )));
        }
        Ok(lhs)
    }
    // Python: comparisons bind more tightly than not, then and, then or.
    // Parenthesized output prevents DUR's prefix-! precedence from changing it.
    fn logical_not(&mut self, depth: usize, allow_lazy: bool) -> R<BoolExpr> {
        self.bounded(depth)?;
        if self.eat("not") {
            let e = self.logical_not(depth + 1, allow_lazy)?;
            return Ok(BoolExpr {
                text: format!("!({})", e.text),
                lazy: e.lazy,
            });
        }
        self.equality(depth, allow_lazy)
    }
    fn logical_and(&mut self, depth: usize) -> R<BoolExpr> {
        let mut lhs = self.logical_not(depth, true)?;
        let mut count = 0;
        while self.eat("and") {
            count += 1;
            self.bounded(depth + count)?;
            let rhs = self.logical_not(depth + count, true)?;
            lhs = BoolExpr {
                text: format!("({} && {})", lhs.text, rhs.text),
                lazy: true,
            };
        }
        Ok(lhs)
    }
    fn logical_or(&mut self, depth: usize) -> R<BoolExpr> {
        let mut lhs = self.logical_and(depth)?;
        let mut count = 0;
        while self.eat("or") {
            count += 1;
            self.bounded(depth + count)?;
            let rhs = self.logical_and(depth + count)?;
            lhs = BoolExpr {
                text: format!("({} || {})", lhs.text, rhs.text),
                lazy: true,
            };
        }
        Ok(lhs)
    }
    fn integer(&mut self) -> R<String> {
        let neg = self.eat("-");
        let n = self.peek();
        if n.is_empty()
            || !n.bytes().all(|b| b.is_ascii_digit())
            || (n.len() > 1 && n.starts_with('0'))
            || n.len() > 19
        {
            return Err(self.error("main must return a canonical signed decimal i64 literal"));
        }
        self.at += 1;
        let literal = if neg { format!("-{n}") } else { n.to_owned() };
        let value = literal
            .parse::<i64>()
            .map_err(|_| self.error("integer literal out of i64 range"))?;
        Ok(value.to_string())
    }
}
struct Parser<'a> {
    lines: Vec<Line<'a>>,
    at: usize,
    functions: BTreeMap<&'a str, usize>,
    main: bool,
    out: String,
}
impl<'a> Parser<'a> {
    fn line(&self, indent: usize) -> R<&Line<'a>> {
        self.lines
            .get(self.at)
            .filter(|l| l.indent == indent)
            .ok_or_else(|| format!("typed Python import expected line at indentation {indent}"))
    }
    fn append(&mut self, s: &str) -> R<()> {
        if s.len() > MAX_SOURCE.saturating_sub(self.out.len()) {
            return Err("typed Python import output limit".into());
        }
        self.out.push_str(s);
        Ok(())
    }
    fn terminal(
        &mut self,
        indent: usize,
        depth: usize,
        is_main: bool,
        scope: &BTreeSet<&'a str>,
    ) -> R<()> {
        let mut e = Expr::new(self.line(indent)?, scope, &self.functions);
        let pad = " ".repeat(indent);
        if e.eat("if") {
            if depth >= 16 {
                return Err(e.error("terminal branch depth limit"));
            }
            let cond = e.logical_or(0)?.text;
            e.need(":")?;
            e.end()?;
            self.append(&format!("{pad}if ({cond}) {{\n"))?;
            self.at += 1;
            self.terminal(indent + 4, depth + 1, is_main, scope)?;
            let mut other = Expr::new(self.line(indent)?, scope, &self.functions);
            other.need("else")?;
            other.need(":")?;
            other.end()?;
            self.append(&format!("{pad}}} else {{\n"))?;
            self.at += 1;
            self.terminal(indent + 4, depth + 1, is_main, scope)?;
            self.append(&format!("{pad}}}\n"))?;
        } else {
            e.need("return")?;
            let value = if is_main {
                e.integer()?
            } else {
                e.logical_or(0)?.text
            };
            e.end()?;
            self.append(&format!("{pad}return {value};\n"))?;
            self.at += 1;
        }
        Ok(())
    }
    fn function(&mut self) -> R<()> {
        let mut scope = BTreeSet::new();
        let mut e = Expr::new(self.line(0)?, &scope, &self.functions);
        e.need("def")?;
        let is_main = e.eat("main");
        let n = if is_main { "main" } else { e.name()? };
        if (is_main && self.main) || self.functions.contains_key(n) || self.functions.len() > 127 {
            return Err(e.error("duplicate or excessive functions"));
        }
        e.need("(")?;
        let mut params = Vec::new();
        if !e.eat(")") {
            if is_main {
                return Err(e.error("main must be nullary"));
            }
            loop {
                let p = e.name()?;
                if p == n
                    || params.contains(&p)
                    || self.functions.contains_key(p)
                    || params.len() >= 16
                {
                    return Err(e.error("duplicate/shadowing parameter or limit"));
                }
                e.need(":")?;
                e.need("bool")?;
                params.push(p);
                if e.eat(")") {
                    break;
                }
                e.need(",")?;
            }
        }
        e.need("->")?;
        e.need(if is_main { "int" } else { "bool" })?;
        e.need(":")?;
        e.end()?;
        scope.extend(params.iter().copied());
        let declaration = params
            .iter()
            .map(|p| format!("bool {p}"))
            .collect::<Vec<_>>()
            .join(", ");
        self.append(&format!(
            "{} {n}({declaration}) {{\n",
            if is_main { "int" } else { "bool" }
        ))?;
        self.at += 1;
        while self
            .lines
            .get(self.at)
            .is_some_and(|l| l.indent == 4 && !matches!(l.words[0], "return" | "if"))
        {
            let mut local = Expr::new(self.line(4)?, &scope, &self.functions);
            let v = local.name()?;
            if v == n || scope.contains(v) || self.functions.contains_key(v) {
                return Err(local.error("duplicate or shadowing local"));
            }
            local.need(":")?;
            local.need("bool")?;
            local.need("=")?;
            let value = local.logical_not(0, false)?.text;
            local.end()?;
            scope.insert(v);
            self.append(&format!("    bool {v} = {value};\n"))?;
            self.at += 1;
        }
        self.terminal(4, 0, is_main, &scope)?;
        self.append("}\n")?;
        if is_main {
            self.main = true;
        } else {
            self.functions.insert(n, params.len());
        }
        Ok(())
    }
}
/// Parse the bounded source grammar and require canonical typed frontend
/// re-lowering before returning source. This does not execute Python.
pub fn import_python(source: &str) -> R<String> {
    let mut p = Parser {
        lines: lines(source)?,
        at: 0,
        functions: BTreeMap::new(),
        main: false,
        out: String::new(),
    };
    while p.at < p.lines.len() {
        p.function()?;
    }
    if !p.main {
        return Err("typed Python import requires def main() -> int".into());
    }
    lower(&p.out)?.validate()?;
    Ok(p.out)
}
