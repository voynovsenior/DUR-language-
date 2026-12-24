//! Strict source-only Go Boolean fragment; a nullary int64 main is a
//! fragment entry, not a valid native entry signature. No input is executed.
//! The admitted lexer implements Go semicolon insertion for its token set;
//! comments/directives and all other Go forms are intentionally excluded.
use super::genesis_typed;
use std::collections::{BTreeMap, BTreeSet};
use std::fmt::Write as _;

const MAX_SOURCE: usize = 65_536;
const MAX_TOKENS: usize = 8192;
const MAX_DEPTH: usize = 32;
const MAX_RENDERED_DEPTH: usize = 48;
type R<T> = Result<T, String>;

const KEYWORDS: &[&str] = &[
    "break",
    "default",
    "func",
    "interface",
    "select",
    "case",
    "defer",
    "go",
    "map",
    "struct",
    "chan",
    "else",
    "goto",
    "package",
    "switch",
    "const",
    "fallthrough",
    "if",
    "range",
    "type",
    "continue",
    "for",
    "import",
    "return",
    "var",
];
const PREDECLARED: &[&str] = &[
    "_",
    "main",
    "init",
    "any",
    "bool",
    "byte",
    "comparable",
    "complex64",
    "complex128",
    "error",
    "float32",
    "float64",
    "int",
    "int8",
    "int16",
    "int32",
    "int64",
    "rune",
    "string",
    "uint",
    "uint8",
    "uint16",
    "uint32",
    "uint64",
    "uintptr",
    "true",
    "false",
    "iota",
    "nil",
    "append",
    "cap",
    "clear",
    "close",
    "complex",
    "copy",
    "delete",
    "imag",
    "len",
    "make",
    "max",
    "min",
    "new",
    "panic",
    "print",
    "println",
    "real",
    "recover",
];

#[derive(Clone, Copy)]
struct Token<'a> {
    text: &'a str,
    offset: usize,
}

fn ident_start(byte: u8) -> bool {
    byte.is_ascii_alphabetic() || byte == b'_'
}

fn word(byte: u8) -> bool {
    ident_start(byte) || byte.is_ascii_digit()
}

fn name_ok(name: &str) -> bool {
    name.len() <= 128
        && name.as_bytes().first().is_some_and(|&b| ident_start(b))
        && name.bytes().all(word)
        && !KEYWORDS.contains(&name)
        && !PREDECLARED.contains(&name)
}

fn inserts_semicolon(text: &str) -> bool {
    matches!(
        text,
        ")" | "}" | "return" | "break" | "continue" | "fallthrough"
    ) || (text.as_bytes().first().is_some_and(|&b| word(b)) && !KEYWORDS.contains(&text))
}

fn push<'a>(tokens: &mut Vec<Token<'a>>, text: &'a str, offset: usize) -> R<()> {
    if tokens.len() == MAX_TOKENS {
        return Err("Typed Go import: token limit exceeded".into());
    }
    tokens.push(Token { text, offset });
    Ok(())
}

fn line_end(tokens: &mut Vec<Token<'_>>, offset: usize) -> R<()> {
    if tokens.last().is_some_and(|t| inserts_semicolon(t.text)) {
        push(tokens, ";", offset)?;
    }
    Ok(())
}

fn lex(source: &str) -> R<Vec<Token<'_>>> {
    if source.len() > MAX_SOURCE || !source.is_ascii() {
        return Err("Typed Go import: source must be ASCII and <= 65536 bytes".into());
    }
    let bytes = source.as_bytes();
    let mut at = 0;
    let mut tokens = Vec::new();
    while at < bytes.len() {
        let start = at;
        match bytes[at] {
            b' ' | b'\t' => {
                at += 1;
                continue;
            }
            b'\n' => {
                line_end(&mut tokens, at)?;
                at += 1;
                continue;
            }
            b'\r' if bytes.get(at + 1) == Some(&b'\n') => {
                line_end(&mut tokens, at)?;
                at += 2;
                continue;
            }
            b if word(b) => {
                at += 1;
                while at < bytes.len() && word(bytes[at]) {
                    at += 1;
                }
            }
            _ if matches!(bytes.get(at..at + 2), Some(b"==" | b"!=" | b"&&" | b"||")) => {
                at += 2;
            }
            b if b"(){};,=!-".contains(&b) => {
                at += 1;
            }
            _ => {
                return Err(format!(
                    "Typed Go import at byte {start}: unsupported token"
                ));
            }
        }
        push(&mut tokens, &source[start..at], start)?;
    }
    line_end(&mut tokens, source.len())?;
    tokens.push(Token {
        text: "",
        offset: source.len(),
    });
    Ok(tokens)
}

struct Parser<'a> {
    tokens: Vec<Token<'a>>,
    at: usize,
    funcs: BTreeMap<&'a str, usize>,
    scope: BTreeSet<&'a str>,
    local_names: BTreeSet<&'a str>,
    used: BTreeSet<&'a str>,
    all_names: BTreeSet<&'a str>,
    main: bool,
}

impl<'a> Parser<'a> {
    fn peek(&self) -> &'a str {
        self.tokens[self.at].text
    }
    fn error(&self, msg: &str) -> String {
        format!(
            "Typed Go import at byte {}: {msg}",
            self.tokens[self.at].offset
        )
    }
    fn eat(&mut self, text: &str) -> bool {
        if self.peek() == text {
            self.at += 1;
            true
        } else {
            false
        }
    }
    fn need(&mut self, text: &str) -> R<()> {
        if self.eat(text) {
            Ok(())
        } else {
            Err(self.error(&format!("expected {text:?}")))
        }
    }
    fn name(&mut self) -> R<&'a str> {
        let text = self.peek();
        if !name_ok(text) {
            return Err(self.error("expected a safe ordinary Go identifier"));
        }
        self.at += 1;
        Ok(text)
    }
    fn depth(&self, depth: usize) -> R<()> {
        if depth >= MAX_DEPTH {
            Err(self.error("expression nesting limit exceeded"))
        } else {
            Ok(())
        }
    }
    fn has_lazy(expr: &str) -> bool {
        expr.contains("&&") || expr.contains("||")
    }

    fn expression(&mut self, depth: usize, allow_lazy: bool) -> R<String> {
        self.depth(depth)?;
        let mut lhs = self.and(depth, allow_lazy)?;
        let mut count = 0;
        while allow_lazy && self.eat("||") {
            count += 1;
            self.depth(depth + count)?;
            let rhs = self.and(depth, allow_lazy)?;
            lhs = format!("({lhs} || {rhs})");
        }
        Ok(lhs)
    }
    fn and(&mut self, depth: usize, allow_lazy: bool) -> R<String> {
        let mut lhs = self.comparison(depth, allow_lazy)?;
        let mut count = 0;
        while allow_lazy && self.eat("&&") {
            count += 1;
            self.depth(depth + count)?;
            let rhs = self.comparison(depth, allow_lazy)?;
            lhs = format!("({lhs} && {rhs})");
        }
        Ok(lhs)
    }
    fn comparison(&mut self, depth: usize, allow_lazy: bool) -> R<String> {
        let lhs = self.prefix(depth, allow_lazy)?;
        if matches!(self.peek(), "==" | "!=") {
            let op = self.peek();
            self.at += 1;
            let rhs = self.prefix(depth, allow_lazy)?;
            if matches!(self.peek(), "==" | "!=") {
                return Err(self.error("parenthesize chained comparisons"));
            }
            if Self::has_lazy(&lhs) || Self::has_lazy(&rhs) {
                return Err(self.error("lazy logical expression cannot be a comparison operand"));
            }
            Ok(format!("({lhs} {op} {rhs})"))
        } else {
            Ok(lhs)
        }
    }
    fn prefix(&mut self, depth: usize, allow_lazy: bool) -> R<String> {
        self.depth(depth)?;
        if self.eat("!") {
            return Ok(format!("(!{})", self.prefix(depth + 1, allow_lazy)?));
        }
        if self.eat("(") {
            let expression = self.expression(depth + 1, allow_lazy)?;
            self.need(")")?;
            return Ok(format!("({expression})"));
        }
        if self.eat("true") {
            return Ok("true".into());
        }
        if self.eat("false") {
            return Ok("false".into());
        }
        let name = self.name()?;
        if self.eat("(") {
            if self.scope.contains(name) {
                return Err(self.error("cannot call a scalar binding"));
            }
            let arity = self
                .funcs
                .get(name)
                .copied()
                .ok_or_else(|| self.error("expected an earlier pure Bool function"))?;
            let mut args = Vec::new();
            if !self.eat(")") {
                loop {
                    if args.len() == arity {
                        return Err(self.error("call arity mismatch"));
                    }
                    args.push(self.expression(depth + 1, false)?);
                    if self.eat(")") {
                        break;
                    }
                    self.need(",")?;
                    if self.eat(")") {
                        break;
                    } // valid trailing comma
                }
            }
            if args.len() != arity {
                return Err(self.error("call arity mismatch"));
            }
            Ok(format!("{name}({})", args.join(", ")))
        } else if self.scope.contains(name) {
            self.used.insert(name);
            Ok(name.to_owned())
        } else {
            Err(self.error("unbound Bool identifier"))
        }
    }

    fn signed_literal(&mut self) -> R<String> {
        let neg = self.eat("-");
        let digits = self.peek();
        if digits.is_empty()
            || digits.len() > 19
            || !digits.bytes().all(|b| b.is_ascii_digit())
            || (digits.len() > 1 && digits.starts_with('0'))
        {
            return Err(self.error("main requires a signed decimal int64 literal"));
        }
        let value: i64 = format!("{}{digits}", if neg { "-" } else { "" })
            .parse()
            .map_err(|_| self.error("literal outside i64 range"))?;
        self.at += 1;
        Ok(value.to_string())
    }

    // Before '}', Go permits omitted statement semicolons on the same line.
    // Every other missing semicolon is refused, including before 'else'.
    fn statement_end(&mut self) -> R<()> {
        if self.eat(";") || self.peek() == "}" {
            Ok(())
        } else {
            Err(self.error("expected statement terminator"))
        }
    }

    fn terminal(&mut self, out: &mut String, depth: usize, main: bool) -> R<()> {
        let indent = "    ".repeat(depth + 1);
        if self.eat("if") {
            if depth >= 16 {
                return Err(self.error("branch depth exceeds 16"));
            }
            let condition = self.expression(0, true)?;
            self.need("{")?;
            writeln!(out, "{indent}if ({condition}) {{").unwrap();
            self.terminal(out, depth + 1, main)?;
            self.need("}")?;
            self.need("else")?;
            self.need("{")?;
            writeln!(out, "{indent}}} else {{").unwrap();
            self.terminal(out, depth + 1, main)?;
            self.need("}")?;
            writeln!(out, "{indent}}}").unwrap();
            self.statement_end()?;
        } else {
            self.need("return")?;
            let expr = if main {
                self.signed_literal()?
            } else {
                self.expression(0, true)?
            };
            self.statement_end()?;
            writeln!(out, "{indent}return {expr};").unwrap();
        }
        if out.len() > MAX_SOURCE {
            return Err(self.error("translated function exceeds limit"));
        }
        Ok(())
    }

    fn function(&mut self) -> R<String> {
        self.need("func")?;
        self.scope.clear();
        self.local_names.clear();
        self.used.clear();
        let main = self.eat("main");
        let name = if main {
            if self.main {
                return Err(self.error("duplicate main"));
            }
            self.main = true;
            "main"
        } else {
            let n = self.name()?;
            if self.funcs.len() >= 127 || self.funcs.contains_key(n) {
                return Err(self.error("duplicate or excessive functions"));
            }
            n
        };
        self.need("(")?;
        let mut decl = Vec::new();
        if main {
            self.need(")")?;
            self.need("int64")?;
        } else {
            if !self.eat(")") {
                loop {
                    let p = self.name()?;
                    if decl.len() == 16
                        || p == name
                        || self.funcs.contains_key(p)
                        || !self.scope.insert(p)
                    {
                        return Err(self.error("shadowed/duplicate parameter or parameter limit"));
                    }
                    self.all_names.insert(p);
                    self.need("bool")?;
                    decl.push(format!("bool {p}"));
                    if self.eat(")") {
                        break;
                    }
                    self.need(",")?;
                    if self.eat(")") {
                        break;
                    }
                }
            }
            self.need("bool")?;
        }
        self.need("{")?;
        let mut out = format!(
            "{} {name}({}) {{\n",
            if main { "int" } else { "bool" },
            decl.join(", ")
        );
        while self.eat("var") {
            let local = self.name()?;
            if local == name || self.scope.contains(local) || self.funcs.contains_key(local) {
                return Err(self.error("shadowed or duplicate binding unsupported"));
            }
            self.need("bool")?;
            self.need("=")?;
            let expr = self.expression(0, false)?;
            self.need(";")?;
            self.scope.insert(local);
            self.local_names.insert(local);
            self.all_names.insert(local);
            writeln!(out, "    bool {local} = {expr};").unwrap();
            if out.len() > MAX_SOURCE {
                return Err(self.error("translated function exceeds limit"));
            }
        }
        self.terminal(&mut out, 0, main)?;
        if self
            .local_names
            .iter()
            .any(|local| !self.used.contains(local))
        {
            return Err(self.error("unused local declaration is invalid Go"));
        }
        self.need("}")?;
        self.need(";")?;
        out.push_str("}\n");
        if !main {
            self.funcs.insert(name, decl.len());
        }
        Ok(out)
    }
}

pub fn import_go(source: &str) -> R<String> {
    let mut p = Parser {
        tokens: lex(source)?,
        at: 0,
        funcs: BTreeMap::new(),
        scope: BTreeSet::new(),
        local_names: BTreeSet::new(),
        used: BTreeSet::new(),
        all_names: BTreeSet::new(),
        main: false,
    };
    p.need("package")?;
    p.need("main")?;
    p.need(";")?;
    let mut out = String::new();
    while !p.peek().is_empty() {
        out.push_str(&p.function()?);
        if out.len() > MAX_SOURCE {
            return Err("Typed Go import: translated source exceeds limit".into());
        }
    }
    if !p.main {
        return Err("Typed Go import: requires nullary int64 main fragment".into());
    }
    if p.funcs.keys().any(|name| p.all_names.contains(name)) {
        return Err(
            "Typed Go import: local/parameter shadowing package function unsupported".into(),
        );
    }
    let mut depth = 0usize;
    for byte in out.bytes() {
        match byte {
            b'(' => {
                depth += 1;
                if depth > MAX_RENDERED_DEPTH {
                    return Err("Typed Go import: translated nesting limit exceeded".into());
                }
            }
            b')' => {
                depth = depth
                    .checked_sub(1)
                    .ok_or("Typed Go import: unbalanced rendered expression")?;
            }
            _ => {}
        }
    }
    if depth != 0 {
        return Err("Typed Go import: unbalanced rendered expression".into());
    }
    let module = genesis_typed::lower(&out)
        .map_err(|why| format!("Typed Go import: DUR subset rejected translation: {why}"))?;
    module.validate()?;
    Ok(out)
}
