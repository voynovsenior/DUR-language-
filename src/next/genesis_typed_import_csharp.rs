//! Strict C# source-only one static class of explicit primitive scalar methods.
//! Never executes source or admits wrapping arithmetic without static witnesses.
use super::genesis_typed_import_rust;
type R<T> = Result<T, String>;
const LIMIT: usize = 65_536;
#[derive(Clone, Copy)]
struct Token<'a> {
    text: &'a str,
    offset: usize,
}
fn lex(source: &str) -> R<Vec<Token<'_>>> {
    if source.len() > LIMIT || !source.is_ascii() {
        return Err("Typed C# import: bounded ASCII source required".into());
    }
    let b = source.as_bytes();
    let mut i = 0;
    let mut tokens = Vec::new();
    const OPS: &[&str] = &[
        "==", "!=", "<=", ">=", "&&", "||", "+=", "-=", "*=", "/=", "%=", "&=", "|=", "^=", "(",
        ")", "{", "}", ",", ";", "=", "!", "~", "-", "+", "*", "/", "%", "<", ">", "&", "|", "^",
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
                "Typed C# import at byte {i}: unsupported comment or operator"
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
            return Err(format!("Typed C# import at byte {at}: unsupported token"));
        }
        if tokens.len() >= 8192 {
            return Err("Typed C# import: token count exceeds 8192".into());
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
        "abstract",
        "as",
        "base",
        "bool",
        "break",
        "byte",
        "case",
        "catch",
        "char",
        "checked",
        "class",
        "const",
        "continue",
        "decimal",
        "default",
        "delegate",
        "do",
        "double",
        "else",
        "enum",
        "event",
        "explicit",
        "extern",
        "false",
        "finally",
        "fixed",
        "float",
        "for",
        "foreach",
        "goto",
        "if",
        "implicit",
        "in",
        "int",
        "interface",
        "internal",
        "is",
        "lock",
        "long",
        "namespace",
        "new",
        "null",
        "object",
        "operator",
        "out",
        "override",
        "params",
        "private",
        "protected",
        "public",
        "readonly",
        "ref",
        "return",
        "sbyte",
        "sealed",
        "short",
        "sizeof",
        "stackalloc",
        "static",
        "string",
        "struct",
        "switch",
        "this",
        "throw",
        "true",
        "try",
        "typeof",
        "uint",
        "ulong",
        "unchecked",
        "unsafe",
        "ushort",
        "using",
        "virtual",
        "void",
        "volatile",
        "while",
        "add",
        "alias",
        "and",
        "ascending",
        "args",
        "async",
        "await",
        "by",
        "descending",
        "dynamic",
        "equals",
        "file",
        "from",
        "get",
        "global",
        "group",
        "init",
        "into",
        "join",
        "let",
        "managed",
        "nameof",
        "nint",
        "not",
        "notnull",
        "nuint",
        "on",
        "or",
        "orderby",
        "partial",
        "record",
        "remove",
        "required",
        "scoped",
        "set",
        "unmanaged",
        "value",
        "var",
        "when",
        "where",
        "with",
        "yield",
        "Equals",
        "GetHashCode",
        "GetType",
        "ToString",
        "ReferenceEquals",
        "MemberwiseClone",
        "Finalize",
    ];
    !n.is_empty()
        && n.len() <= 128
        && n.as_bytes()[0].is_ascii_alphabetic()
        && n.bytes().all(|c| c.is_ascii_alphanumeric() || c == b'_')
        && !RESERVED.contains(&n)
}
struct Parser<'a> {
    tokens: Vec<Token<'a>>,
    i: usize,
}
impl<'a> Parser<'a> {
    fn peek(&self) -> &'a str {
        self.tokens[self.i].text
    }
    fn err(&self, s: &str) -> String {
        format!(
            "Typed C# import at byte {}: {s}",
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
        if self.eat("long") {
            Ok("i64")
        } else if self.eat("bool") {
            Ok("bool")
        } else {
            Err(self.err("explicit long or bool required"))
        }
    }
    fn literal(&mut self) -> R<String> {
        let s = self.peek();
        let d = s
            .strip_suffix('L')
            .ok_or_else(|| self.err("only decimal uppercase-L Long literals"))?;
        if d.is_empty()
            || d.len() > 19
            || !d.bytes().all(|c| c.is_ascii_digit())
            || (d.len() > 1 && d.starts_with('0'))
            || d.parse::<i64>().is_err()
        {
            return Err(
                self.err("Long literal magnitude must fit i64; form MIN by checked subtraction")
            );
        }
        self.i += 1;
        Ok(format!("{d}i64"))
    }
    fn expression(&mut self, min: u8, depth: usize) -> R<String> {
        if depth >= 24 {
            return Err(self.err("expression nesting limit"));
        }
        let mut a = self.prefix(depth + 1)?;
        let mut count = 0;
        loop {
            // C# equality and ordered comparisons bind more tightly than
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
            if self
                .peek()
                .as_bytes()
                .first()
                .is_some_and(u8::is_ascii_digit)
            {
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
        if self
            .peek()
            .as_bytes()
            .first()
            .is_some_and(u8::is_ascii_digit)
        {
            return self.literal();
        }
        let name = self.name()?;
        if !self.eat("(") {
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
            if matches!(self.peek(), "long" | "bool") {
                if depth != 0 {
                    return Err(self.err("only initialized root local declarations supported"));
                }
                let ty = self.ty()?;
                let n = self.name()?;
                self.need("=")?;
                let e = self.expression(1, 0)?;
                self.need(";")?;
                // C# ordinary locals are mutable; Rust witness admission
                // still refuses unsupported parameter rebinding and effects.
                out.push_str(&format!("let mut {n}:{ty}={e};\n"));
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
    fn function(&mut self, out: &mut String, class_name: &str) -> R<()> {
        self.need("public")?;
        self.need("static")?;
        let ret = self.ty()?;
        let name = self.name()?;
        if name == class_name {
            return Err(self.err("C# member name cannot equal enclosing class name"));
        }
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
        self.block(out, 0)
    }
}
/// Normalize only checked scalar source; Rust witness admission validates all
/// types, static arithmetic intermediates, calls, root writes and joins before
/// the normal DUR frontend sees source. No source or target execution.
pub fn import_csharp(source: &str) -> R<String> {
    let mut p = Parser {
        tokens: lex(source)?,
        i: 0,
    };
    p.need("public")?;
    p.need("static")?;
    p.need("class")?;
    let class_name = p.name()?;
    p.need("{")?;
    let mut rust = String::new();
    while !p.eat("}") {
        p.function(&mut rust, class_name)?;
        if rust.len() > LIMIT {
            return Err(p.err("translated source limit"));
        }
    }
    if !p.peek().is_empty() {
        return Err(p.err("unexpected code after single static class"));
    }
    genesis_typed_import_rust::import_rust(&rust).map_err(|why| {
        format!("Typed C# import: checked scalar subset rejected normalized program: {why}")
    })
}
