//! Strict Zig source-only public scalar functions. Never executes source or
//! admits wrapping/unchecked arithmetic without exact static witnesses.
use super::genesis_typed_import_rust;
use std::collections::{BTreeMap, BTreeSet};
type R<T> = Result<T, String>;
const LIMIT: usize = 65_536;
#[derive(Clone, Copy)]
struct Token<'a> {
    text: &'a str,
    offset: usize,
}
fn lex(source: &str) -> R<Vec<Token<'_>>> {
    if source.len() > LIMIT || !source.is_ascii() {
        return Err("Typed Zig import: bounded ASCII source required".into());
    }
    let b = source.as_bytes();
    let mut i = 0;
    let mut tokens = Vec::new();
    const OPS: &[&str] = &[
        "@divTrunc",
        "@rem",
        "@as",
        "==",
        "!=",
        "<=",
        ">=",
        "+=",
        "-=",
        "*=",
        "&=",
        "|=",
        "^=",
        "(",
        ")",
        "{",
        "}",
        ",",
        ":",
        ";",
        "=",
        "!",
        "~",
        "-",
        "+",
        "*",
        "<",
        ">",
        "&",
        "|",
        "^",
    ];
    while i < b.len() {
        if matches!(b[i], b' ' | b'\t' | b'\r' | b'\n') {
            i += 1;
            continue;
        }
        let at = i;
        let rest = &source[i..];
        if [
            "//", "/*", "*/", "++", "--", "===", "!==", "+%", "-%", "*%", "+|", "-|", "*|", "<<",
            ">>", "**",
        ]
        .iter()
        .any(|op| rest.starts_with(*op))
        {
            return Err(format!(
                "Typed Zig import at byte {i}: unsupported comment or operator"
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
            return Err(format!("Typed Zig import at byte {at}: unsupported token"));
        }
        if tokens.len() >= 8192 {
            return Err("Typed Zig import: token count exceeds 8192".into());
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
        "addrspace",
        "align",
        "allowzero",
        "and",
        "anyframe",
        "anytype",
        "asm",
        "async",
        "await",
        "break",
        "callconv",
        "catch",
        "comptime",
        "const",
        "continue",
        "defer",
        "else",
        "enum",
        "errdefer",
        "error",
        "export",
        "extern",
        "fn",
        "for",
        "if",
        "inline",
        "noalias",
        "noinline",
        "nosuspend",
        "opaque",
        "or",
        "orelse",
        "packed",
        "pub",
        "resume",
        "return",
        "linksection",
        "struct",
        "suspend",
        "switch",
        "test",
        "threadlocal",
        "try",
        "union",
        "unreachable",
        "var",
        "volatile",
        "while",
        "true",
        "false",
        "undefined",
        "null",
        "i64",
        "bool",
        "void",
        "noreturn",
        "type",
        "anyerror",
        "anyopaque",
        "comptime_int",
        "comptime_float",
        "usize",
        "isize",
        "u8",
        "u16",
        "u32",
        "u64",
        "i8",
        "i16",
        "i32",
        "f16",
        "f32",
        "f64",
        "f80",
        "f128",
        "c_char",
        "c_short",
        "c_ushort",
        "c_int",
        "c_uint",
        "c_long",
        "c_ulong",
        "c_longlong",
        "c_ulonglong",
        "c_longdouble",
        "panic",
    ];
    !n.is_empty()
        && n.len() <= 128
        && n.as_bytes()[0].is_ascii_alphabetic()
        && n.bytes().all(|c| c.is_ascii_alphanumeric() || c == b'_')
        && !RESERVED.contains(&n)
        && !n
            .strip_prefix('i')
            .or_else(|| n.strip_prefix('u'))
            .is_some_and(|digits| !digits.is_empty() && digits.bytes().all(|d| d.is_ascii_digit()))
}
struct Parser<'a> {
    tokens: Vec<Token<'a>>,
    i: usize,
    declared: BTreeMap<&'a str, bool>,
    reads: BTreeSet<&'a str>,
    writes: BTreeSet<&'a str>,
}
impl<'a> Parser<'a> {
    fn peek(&self) -> &'a str {
        self.tokens[self.i].text
    }
    fn err(&self, s: &str) -> String {
        format!(
            "Typed Zig import at byte {}: {s}",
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
        if self.eat("i64") {
            Ok("i64")
        } else if self.eat("bool") {
            Ok("bool")
        } else {
            Err(self.err("explicit i64 or bool required"))
        }
    }
    fn literal(&mut self) -> R<String> {
        self.need("@as")?;
        self.need("(")?;
        self.need("i64")?;
        self.need(",")?;
        let d = self.peek();
        if d.is_empty()
            || d.len() > 19
            || !d.bytes().all(|c| c.is_ascii_digit())
            || (d.len() > 1 && d.starts_with('0'))
            || d.parse::<i64>().is_err()
        {
            return Err(self.err("only @as(i64, nonnegative decimal fitting i64) literals; form MIN by checked subtraction"));
        }
        self.i += 1;
        self.need(")")?;
        Ok(format!("{d}i64"))
    }
    fn expression(&mut self, min: u8, depth: usize) -> R<String> {
        if depth >= 24 {
            return Err(self.err("expression nesting limit"));
        }
        let mut a = self.prefix(depth + 1)?;
        let mut count = 0;
        let mut comparison = false;
        loop {
            // Zig signed bitwise &, ^, | share a single left-associative
            // precedence level above comparison and below arithmetic.
            let (prec, op) = match self.peek() {
                "or" => (1, "||"),
                "and" => (2, "&&"),
                "==" => (3, "=="),
                "!=" => (3, "!="),
                "<" => (3, "<"),
                "<=" => (3, "<="),
                ">" => (3, ">"),
                ">=" => (3, ">="),
                "&" => (4, "&"),
                "^" => (4, "^"),
                "|" => (4, "|"),
                "+" => (5, "+"),
                "-" => (5, "-"),
                "*" => (6, "*"),
                _ => break,
            };
            if prec < min {
                break;
            }
            if prec == 3 {
                if comparison {
                    return Err(self.err("Zig comparison chains require parentheses"));
                }
                comparison = true;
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
        if self.peek() == "@as" {
            return self.literal();
        }
        if matches!(self.peek(), "@divTrunc" | "@rem") {
            let op = if self.eat("@divTrunc") {
                "/"
            } else {
                self.need("@rem")?;
                "%"
            };
            self.need("(")?;
            let a = self.expression(1, depth + 1)?;
            self.need(",")?;
            let b = self.expression(1, depth + 1)?;
            self.need(")")?;
            return Ok(format!("({a} {op} {b})"));
        }
        let name = self.name()?;
        if !self.eat("(") {
            self.reads.insert(name);
            return Ok(name.into());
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
            if matches!(self.peek(), "const" | "var") {
                if depth != 0 {
                    return Err(self.err("only initialized root local declarations supported"));
                }
                let mutable = if self.eat("var") {
                    true
                } else {
                    self.need("const")?;
                    false
                };
                let n = self.name()?;
                self.need(":")?;
                let ty = self.ty()?;
                self.need("=")?;
                let e = self.expression(1, 0)?;
                self.need(";")?;
                if self.declared.insert(n, mutable).is_some() {
                    return Err(self.err("duplicate local or parameter"));
                }
                let m = if mutable { "mut " } else { "" };
                out.push_str(&format!("let {m}{n}:{ty}={e};\n"));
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
                if !matches!(op, "=" | "+=" | "-=" | "*=" | "&=" | "|=" | "^=") {
                    return Err(self.err("only explicit scalar assignment supported"));
                }
                self.i += 1;
                let e = self.expression(1, 0)?;
                self.need(";")?;
                self.writes.insert(n);
                if op != "=" {
                    self.reads.insert(n);
                }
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
        self.declared.clear();
        self.reads.clear();
        self.writes.clear();
        self.need("pub")?;
        self.need("fn")?;
        let name = self.name()?;
        self.need("(")?;
        let mut args = Vec::new();
        if !self.eat(")") {
            loop {
                if args.len() >= 16 {
                    return Err(self.err("parameter limit"));
                }
                let n = self.name()?;
                self.need(":")?;
                let ty = self.ty()?;
                if self.declared.insert(n, false).is_some() {
                    return Err(self.err("duplicate parameter"));
                }
                args.push(format!("{n}:{ty}"));
                if self.eat(")") {
                    break;
                }
                self.need(",")?;
            }
        }
        let ret = self.ty()?;
        out.push_str(&format!("fn {name}({})->{ret} ", args.join(",")));
        self.block(out, 0)?;
        // Zig diagnoses unused locals/parameters and non-mutated `var` as
        // errors. A conservative explicit read and write requirement avoids
        // admitting invalid native source, even though write-only variables
        // can sometimes be legal native Zig.
        for (n, mutable) in &self.declared {
            if !self.reads.contains(n) {
                return Err(self.err("named Zig parameter/local must be read"));
            }
            if *mutable && !self.writes.contains(n) {
                return Err(self.err("Zig var must be mutated"));
            }
        }
        Ok(())
    }
}
/// Normalize only checked scalar source; Rust witness admission validates all
/// types, static arithmetic intermediates, calls, root writes and joins before
/// the normal DUR frontend sees source. No source or target execution.
pub fn import_zig(source: &str) -> R<String> {
    let mut p = Parser {
        tokens: lex(source)?,
        i: 0,
        declared: BTreeMap::new(),
        reads: BTreeSet::new(),
        writes: BTreeSet::new(),
    };
    let mut rust = String::new();
    while !p.peek().is_empty() {
        p.function(&mut rust)?;
        if rust.len() > LIMIT {
            return Err(p.err("translated source limit"));
        }
    }
    genesis_typed_import_rust::import_rust(&rust).map_err(|why| {
        format!("Typed Zig import: checked scalar subset rejected normalized program: {why}")
    })
}
