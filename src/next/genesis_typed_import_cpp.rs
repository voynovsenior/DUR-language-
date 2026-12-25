//! Strict C++17 source-only checked scalar functions in namespace dur_source.
//! Never executes source or admits wrapping arithmetic without static witnesses.
use super::genesis_typed_import_rust;
use std::collections::BTreeSet;
type R<T> = Result<T, String>;
const LIMIT: usize = 65_536;
#[derive(Clone, Copy)]
struct Token<'a> {
    text: &'a str,
    offset: usize,
}
fn lex(source: &str) -> R<Vec<Token<'_>>> {
    if source.len() > LIMIT || !source.is_ascii() {
        return Err("Typed C++17 import: bounded ASCII source required".into());
    }
    let b = source.as_bytes();
    let mut i = 0;
    let mut tokens = Vec::new();
    const OPS: &[&str] = &[
        "::", "==", "!=", "<=", ">=", "&&", "||", "+=", "-=", "*=", "/=", "%=", "&=", "|=", "^=",
        "(", ")", "{", "}", ",", ";", "=", "!", "~", "-", "+", "*", "/", "%", "<", ">", "&", "|",
        "^",
    ];
    while i < b.len() {
        if matches!(b[i], b' ' | b'\t' | b'\r' | b'\n') {
            i += 1;
            continue;
        }
        let at = i;
        let rest = &source[i..];
        if ["//", "/*", "*/", "++", "--", "===", "!=="]
            .iter()
            .any(|op| rest.starts_with(*op))
        {
            return Err(format!(
                "Typed C++17 import at byte {i}: unsupported comment or operator"
            ));
        }
        if b[i].is_ascii_alphanumeric() || b[i] == b'_' {
            i += 1;
            while i < b.len() && (b[i].is_ascii_alphanumeric() || b[i] == b'_') {
                i += 1;
            }
        } else if let Some(op) = OPS.iter().find(|op| rest.starts_with(**op)) {
            i += op.len();
        } else {
            return Err(format!(
                "Typed C++17 import at byte {at}: unsupported token"
            ));
        }
        if tokens.len() >= 8192 {
            return Err("Typed C++17 import: token count exceeds 8192".into());
        }
        tokens.push(Token {
            text: &source[at..i],
            offset: at,
        });
    }
    tokens.push(Token {
        text: "",
        offset: source.len(),
    });
    Ok(tokens)
}
fn name_ok(n: &str) -> bool {
    const RESERVED: &[&str] = &[
        "alignas",
        "alignof",
        "and",
        "and_eq",
        "asm",
        "auto",
        "bitand",
        "bitor",
        "bool",
        "break",
        "case",
        "catch",
        "char",
        "char16_t",
        "char32_t",
        "class",
        "compl",
        "const",
        "constexpr",
        "const_cast",
        "continue",
        "decltype",
        "default",
        "delete",
        "do",
        "double",
        "dynamic_cast",
        "else",
        "enum",
        "explicit",
        "export",
        "extern",
        "false",
        "float",
        "for",
        "friend",
        "goto",
        "if",
        "inline",
        "int",
        "long",
        "mutable",
        "namespace",
        "new",
        "noexcept",
        "not",
        "not_eq",
        "nullptr",
        "operator",
        "or",
        "or_eq",
        "private",
        "protected",
        "public",
        "register",
        "reinterpret_cast",
        "return",
        "short",
        "signed",
        "sizeof",
        "static",
        "static_assert",
        "static_cast",
        "struct",
        "switch",
        "template",
        "this",
        "thread_local",
        "throw",
        "true",
        "try",
        "typedef",
        "typeid",
        "typename",
        "union",
        "unsigned",
        "using",
        "virtual",
        "void",
        "volatile",
        "wchar_t",
        "while",
        "xor",
        "xor_eq",
        "final",
        "override",
        "std",
        "dur_source",
        "int64_t",
        "INT64_C",
        "INT64_MAX",
        "INT64_MIN",
        "INT8_C",
        "UINT8_C",
        "INT16_C",
        "UINT16_C",
        "INT32_C",
        "UINT32_C",
        "UINT64_C",
        "INTMAX_C",
        "UINTMAX_C",
    ];
    !n.is_empty()
        && n.len() <= 128
        && n.as_bytes()[0].is_ascii_alphabetic()
        && n.bytes().all(|c| c.is_ascii_alphanumeric() || c == b'_')
        && !n.contains("__")
        && !RESERVED.contains(&n)
        && !n
            .bytes()
            .all(|c| c.is_ascii_uppercase() || c.is_ascii_digit() || c == b'_')
}
struct Parser<'a> {
    tokens: Vec<Token<'a>>,
    i: usize,
    declared: BTreeSet<String>,
}
impl<'a> Parser<'a> {
    fn peek(&self) -> &'a str {
        self.tokens[self.i].text
    }
    fn err(&self, s: &str) -> String {
        format!(
            "Typed C++17 import at byte {}: {s}",
            self.tokens[self.i].offset
        )
    }
    fn eat(&mut self, s: &str) -> bool {
        if self.peek() == s {
            self.i += 1;
            true
        } else {
            false
        }
    }
    fn need(&mut self, s: &str) -> R<()> {
        if self.eat(s) {
            Ok(())
        } else {
            Err(self.err(&format!("expected {s:?}")))
        }
    }
    fn name(&mut self) -> R<&'a str> {
        let n = self.peek();
        if !name_ok(n) {
            return Err(self.err("expected nonreserved identifier"));
        }
        self.i += 1;
        Ok(n)
    }
    fn ty(&mut self) -> R<&'static str> {
        if self.eat("std") {
            self.need("::")?;
            self.need("int64_t")?;
            Ok("i64")
        } else if self.eat("bool") {
            Ok("bool")
        } else {
            Err(self.err("explicit std::int64_t or bool required"))
        }
    }
    fn literal(&mut self) -> R<String> {
        self.need("std")?;
        self.need("::")?;
        self.need("int64_t")?;
        self.need("{")?;
        let d = self.peek();
        if d.is_empty()
            || d.len() > 19
            || !d.bytes().all(|c| c.is_ascii_digit())
            || (d.len() > 1 && d.starts_with('0'))
            || d.parse::<i64>().is_err()
        {
            return Err(self.err(
                "decimal int64_t literal magnitude must fit i64; form MIN by checked subtraction",
            ));
        }
        self.i += 1;
        self.need("}")?;
        Ok(format!("{d}i64"))
    }
    fn expression(&mut self, min: u8, depth: usize) -> R<String> {
        if depth >= 24 {
            return Err(self.err("expression nesting limit"));
        }
        let mut a = self.prefix(depth + 1)?;
        let mut count = 0;
        loop {
            // C++17 equality and ordered comparisons bind more tightly than
            // signed bitwise &, ^, |. Keep the actual precedence grouping.
            let (prec, op) = match self.peek() {
                "||" => (1, "||"),
                "&&" => (2, "&&"),
                "|" => (3, "|"),
                "^" => (4, "^"),
                "&" => (5, "&"),
                "==" => (6, "=="),
                "!=" => (6, "!="),
                "<" => (7, "<"),
                "<=" => (7, "<="),
                ">" => (7, ">"),
                ">=" => (7, ">="),
                "+" => (8, "+"),
                "-" => (8, "-"),
                "*" => (9, "*"),
                "/" => (9, "/"),
                "%" => (9, "%"),
                _ => break,
            };
            if prec < min {
                break;
            }
            self.i += 1;
            count += 1;
            if count + depth >= 24 {
                return Err(self.err("expression chain limit"));
            }
            let b = self.expression(prec + 1, depth + 1)?;
            a = format!("({a} {op} {b})");
            if a.len() > LIMIT {
                return Err(self.err("rendered expression limit"));
            }
        }
        Ok(a)
    }
    fn prefix(&mut self, depth: usize) -> R<String> {
        if depth >= 24 {
            return Err(self.err("prefix nesting limit"));
        }
        if self.eat("!") {
            return Ok(format!("({} == false)", self.prefix(depth + 1)?));
        }
        if self.eat("~") {
            return Ok(format!("({} ^ -1i64)", self.prefix(depth + 1)?));
        }
        if self.eat("-") {
            if self.peek() == "std" {
                return Ok(format!("-{}", self.literal()?));
            }
            return Ok(format!("(-{})", self.prefix(depth + 1)?));
        }
        if self.eat("(") {
            let a = self.expression(1, depth + 1)?;
            self.need(")")?;
            return Ok(format!("({a})"));
        }
        if self.eat("true") {
            return Ok("true".into());
        }
        if self.eat("false") {
            return Ok("false".into());
        }
        if self.peek() == "std" {
            return self.literal();
        }
        let name = self.name()?;
        if !self.eat("(") {
            return Ok(name.into());
        }
        if !self.declared.contains(name) {
            return Err(self.err("C++17 calls require previously defined functions"));
        }
        let mut args = Vec::new();
        if !self.eat(")") {
            loop {
                if args.len() >= 16 {
                    return Err(self.err("argument limit"));
                }
                args.push(self.expression(1, depth + 1)?);
                if self.eat(")") {
                    break;
                }
                self.need(",")?;
            }
        }
        Ok(format!("{name}({})", args.join(",")))
    }
    fn block(&mut self, out: &mut String, depth: usize) -> R<()> {
        if depth > 16 {
            return Err(self.err("block nesting limit"));
        }
        self.need("{")?;
        out.push_str("{\n");
        while !self.eat("}") {
            if self.peek().is_empty() {
                return Err(self.err("unterminated block"));
            }
            if matches!(self.peek(), "std" | "bool" | "const") {
                if depth != 0 {
                    return Err(self.err("only initialized root local declarations supported"));
                }
                let immutable = self.eat("const");
                let ty = self.ty()?;
                let n = self.name()?;
                self.need("=")?;
                let e = self.expression(1, 0)?;
                self.need(";")?;
                let qual = if immutable { "" } else { "mut " };
                out.push_str(&format!("let {qual}{n}:{ty}={e};\n"));
            } else if self.eat("return") {
                let e = self.expression(1, 0)?;
                self.need(";")?;
                out.push_str(&format!("return {e};\n"));
            } else if self.eat("if") {
                self.need("(")?;
                let e = self.expression(1, 0)?;
                self.need(")")?;
                out.push_str(&format!("if ({e}) "));
                self.block(out, depth + 1)?;
                self.need("else")?;
                out.push_str("else ");
                self.block(out, depth + 1)?;
            } else {
                let n = self.name()?;
                let op = self.peek();
                if !matches!(
                    op,
                    "=" | "+=" | "-=" | "*=" | "/=" | "%=" | "&=" | "|=" | "^="
                ) {
                    return Err(self.err("only explicit scalar assignment supported"));
                }
                self.i += 1;
                let e = self.expression(1, 0)?;
                self.need(";")?;
                out.push_str(&format!("{n} {op} {e};\n"));
            }
            if out.len() > LIMIT {
                return Err(self.err("translated source size limit"));
            }
        }
        out.push_str("}\n");
        Ok(())
    }
    fn function(&mut self, out: &mut String) -> R<()> {
        let ret = self.ty()?;
        let name = self.name()?;
        self.need("(")?;
        let mut args = Vec::new();
        if !self.eat(")") {
            loop {
                if args.len() >= 16 {
                    return Err(self.err("parameter limit"));
                }
                let ty = self.ty()?;
                let n = self.name()?;
                args.push(format!("{n}:{ty}"));
                if self.eat(")") {
                    break;
                }
                self.need(",")?;
            }
        }
        out.push_str(&format!("fn {name}({})->{ret} ", args.join(",")));
        self.block(out, 0)?;
        if !self.declared.insert(name.to_owned()) {
            return Err(self.err("duplicate or overloaded function unsupported"));
        }
        Ok(())
    }
}
/// Normalize only checked scalar source; Rust witness admission validates all
/// types, static arithmetic intermediates, calls, root writes and joins before
/// the normal DUR frontend sees source. No source or target execution.
pub fn import_cpp(source: &str) -> R<String> {
    // No arbitrary preprocessing, aliases, namespaces or includes: only
    // canonical cstdint header and a single controlled namespace.
    let rest = source
        .strip_prefix("#include <cstdint>\n")
        .or_else(|| source.strip_prefix("#include <cstdint>\r\n"))
        .ok_or("Typed C++17 import: exact #include <cstdint> header required")?;
    if source.len() > LIMIT {
        return Err("Typed C++17 import: bounded source required".into());
    }
    let mut p = Parser {
        tokens: lex(rest)?,
        i: 0,
        declared: BTreeSet::new(),
    };
    p.need("namespace")?;
    p.need("dur_source")?;
    p.need("{")?;
    let mut rust = String::new();
    while !p.eat("}") {
        p.function(&mut rust)?;
        if rust.len() > LIMIT {
            return Err(p.err("translated source limit"));
        }
    }
    if !p.peek().is_empty() {
        return Err(p.err("unexpected code after single namespace"));
    }
    genesis_typed_import_rust::import_rust(&rust).map_err(|why| {
        format!("Typed C++17 import: checked scalar subset rejected normalized program: {why}")
    })
}
