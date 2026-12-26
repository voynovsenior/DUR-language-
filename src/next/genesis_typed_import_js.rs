//! Strict JS/TypeScript BigInt/Bool and Java long/boolean source-only fragments. Never executes input.
//! Parse JavaScript precedence before handing exact parenthesized expressions to
//! the existing checked witness/type admission. JS truthiness/coercion is refused.
use super::genesis_typed_import_rust;
type R<T> = Result<T, String>;
const LIMIT: usize = 65_536;
#[derive(Clone, Copy)]
struct Token<'a> {
    text: &'a str,
    offset: usize,
}
fn lex(s: &str, allow_colon: bool) -> R<Vec<Token<'_>>> {
    if s.len() > LIMIT || !s.is_ascii() {
        return Err("Typed JS import: ASCII source <=65536 bytes required".into());
    }
    let b = s.as_bytes();
    let mut i = 0;
    let mut v = Vec::new();
    let mut in_doc = false;
    const OPS: &[&str] = &[
        ">>>=", "===", "!==", "**=", "<<=", ">>=", ">>>", "&&=", "||=", "??=", "/**", "*/", "==",
        "!=", "++", "--", "**", "=>", "??", "?.", "&&", "||", "<=", ">=", "<<", ">>", "+=", "-=",
        "*=", "/=", "%=", "&=", "|=", "^=", "(", ")", "{", "}", ",", ";", "@", "=", "!", "~", "-",
        "+", "*", "/", "%", "&", "|", "^", "<", ">",
    ];
    while i < b.len() {
        if matches!(b[i], b' ' | b'\t' | b'\r' | b'\n') {
            i += 1;
            continue;
        }
        if s[i..].starts_with("//") {
            if in_doc {
                return Err(format!(
                    "Typed JS import at byte {i}: line comment inside canonical JSDoc unsupported"
                ));
            }
            while i < b.len() && !matches!(b[i], b'\r' | b'\n') {
                i += 1;
            }
            continue;
        }
        let at = i;
        if s[i..].starts_with("/**") {
            if in_doc {
                return Err(format!(
                    "Typed JS import at byte {i}: nested JSDoc unsupported"
                ));
            }
            in_doc = true;
        } else if s[i..].starts_with("*/") {
            if !in_doc {
                return Err(format!("Typed JS import at byte {i}: stray comment end"));
            }
            in_doc = false;
        } else if s[i..].starts_with("/*") {
            return Err(format!(
                "Typed JS import at byte {i}: noncanonical block comment unsupported"
            ));
        }
        if b[i].is_ascii_alphanumeric() || b[i] == b'_' {
            i += 1;
            while i < b.len() && (b[i].is_ascii_alphanumeric() || b[i] == b'_') {
                i += 1;
            }
        } else if allow_colon && b[i] == b':' {
            i += 1;
        } else if let Some(op) = OPS.iter().find(|op| s[i..].starts_with(**op)) {
            i += op.len();
        } else {
            return Err(format!("Typed JS import at byte {at}: unsupported token"));
        }
        if v.len() >= 8192 {
            return Err("Typed JS import: token count exceeds 8192".into());
        }
        v.push(Token {
            text: &s[at..i],
            offset: at,
        });
    }
    if in_doc {
        return Err("Typed JS import: unterminated JSDoc".into());
    }
    v.push(Token {
        text: "",
        offset: s.len(),
    });
    Ok(v)
}
fn name_ok(s: &str) -> bool {
    const RESERVED: &[&str] = &[
        "arguments",
        "eval",
        "await",
        "break",
        "case",
        "catch",
        "class",
        "const",
        "continue",
        "debugger",
        "default",
        "delete",
        "do",
        "else",
        "enum",
        "export",
        "extends",
        "false",
        "finally",
        "for",
        "function",
        "if",
        "implements",
        "import",
        "in",
        "instanceof",
        "interface",
        "let",
        "new",
        "null",
        "package",
        "private",
        "protected",
        "public",
        "return",
        "static",
        "super",
        "switch",
        "this",
        "throw",
        "true",
        "try",
        "typeof",
        "var",
        "void",
        "while",
        "with",
        "yield",
        "undefined",
        "NaN",
        "Infinity",
        "bigint",
        "boolean",
        "i64",
        "bool",
        "fn",
        "mut",
    ];
    !s.is_empty()
        && s.len() <= 128
        && !RESERVED.contains(&s)
        && s.as_bytes()[0].is_ascii_alphabetic()
        && s.bytes().all(|c| c.is_ascii_alphanumeric() || c == b'_')
}
#[derive(Clone, Copy, PartialEq, Eq)]
enum Language {
    Js,
    Java,
    Typescript,
}
fn ts_name_ok(n: &str) -> bool {
    const EXTRA: &[&str] = &[
        "type",
        "namespace",
        "declare",
        "abstract",
        "satisfies",
        "infer",
        "keyof",
        "readonly",
        "unknown",
        "never",
        "number",
        "string",
        "symbol",
        "object",
        "any",
        "as",
        "asserts",
        "is",
        "unique",
        "override",
        "using",
    ];
    name_ok(n) && !EXTRA.contains(&n)
}
fn java_name_ok(n: &str) -> bool {
    // Java keywords and restricted/contextual identifiers, and inherited Object
    // method names that could conflict with a static method declaration.
    const EXTRA: &[&str] = &[
        "abstract",
        "assert",
        "byte",
        "char",
        "double",
        "float",
        "final",
        "throws",
        "goto",
        "int",
        "long",
        "short",
        "native",
        "strictfp",
        "synchronized",
        "transient",
        "volatile",
        "record",
        "sealed",
        "permits",
        "module",
        "opens",
        "requires",
        "transitive",
        "exports",
        "provides",
        "uses",
        "to",
        "open",
        "var",
        "when",
        "clone",
        "equals",
        "finalize",
        "getClass",
        "hashCode",
        "notify",
        "notifyAll",
        "toString",
        "wait",
    ];
    name_ok(n) && !EXTRA.contains(&n)
}
struct Parser<'a> {
    s: &'a str,
    t: Vec<Token<'a>>,
    i: usize,
    language: Language,
}
impl<'a> Parser<'a> {
    fn peek(&self) -> &'a str {
        self.t[self.i].text
    }
    fn err(&self, s: &str) -> String {
        format!(
            "Typed {} import at byte {}: {s}",
            match self.language {
                Language::Java => "Java",
                Language::Typescript => "TypeScript",
                Language::Js => "JS",
            },
            self.t[self.i].offset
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
        if !(match self.language {
            Language::Java => java_name_ok(n),
            Language::Typescript => ts_name_ok(n),
            Language::Js => name_ok(n),
        }) {
            return Err(self.err("expected nonreserved simple identifier"));
        }
        self.i += 1;
        Ok(n)
    }
    fn ty(&mut self) -> R<&'static str> {
        self.need("{")?;
        let k = if self.eat("bigint") {
            "i64"
        } else if self.eat("boolean") {
            "bool"
        } else {
            return Err(self.err("JSDoc scalar type must be bigint or boolean"));
        };
        self.need("}")?;
        Ok(k)
    }
    fn ts_ty(&mut self) -> R<&'static str> {
        if self.eat("bigint") {
            Ok("i64")
        } else if self.eat("boolean") {
            Ok("bool")
        } else {
            Err(self.err("exact TypeScript bigint or boolean type required"))
        }
    }
    fn java_ty(&mut self) -> R<&'static str> {
        if self.eat("long") {
            Ok("i64")
        } else if self.eat("boolean") {
            Ok("bool")
        } else {
            Err(self.err("exact Java long or boolean type required"))
        }
    }
    fn expression(&mut self, min: u8, depth: usize) -> R<String> {
        if depth >= 24 {
            return Err(self.err("expression nesting exceeds 24"));
        }
        let mut a = self.prefix(depth + 1)?;
        let mut n = 0;
        loop {
            let op = self.peek();
            let (p, r) = match op {
                "||" => (1, "||"),
                "&&" => (2, "&&"),
                "|" => (3, "|"),
                "^" => (4, "^"),
                "&" => (5, "&"),
                "===" if self.language != Language::Java => (6, "=="),
                "!==" if self.language != Language::Java => (6, "!="),
                "==" if self.language == Language::Java => (6, "=="),
                "!=" if self.language == Language::Java => (6, "!="),
                "<" => (7, "<"),
                "<=" => (7, "<="),
                ">" => (7, ">"),
                ">=" => (7, ">="),
                "<<" => (8, "<<"),
                ">>" => (8, ">>"),
                "+" => (9, "+"),
                "-" => (9, "-"),
                "*" => (10, "*"),
                "/" => (10, "/"),
                "%" => (10, "%"),
                _ => break,
            };
            if p < min {
                break;
            }
            self.i += 1;
            n += 1;
            if n + depth >= 24 {
                return Err(self.err("expression chain exceeds 24"));
            }
            let b = self.expression(p + 1, depth + 1)?;
            a = format!("({a} {r} {b})");
            if a.len() > LIMIT {
                return Err(self.err("translated expression too large"));
            }
        }
        Ok(a)
    }
    fn prefix(&mut self, depth: usize) -> R<String> {
        if depth >= 24 {
            return Err(self.err("prefix nesting exceeds 24"));
        }
        // Force JS operand type rather than Rust's overloaded unary !.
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
                    return Err(self.err("too many arguments"));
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
    fn literal(&mut self) -> R<String> {
        let tok = self.peek();
        let d = tok
            .strip_suffix(if self.language == Language::Java {
                'L'
            } else {
                'n'
            })
            .ok_or_else(|| {
                self.err(if self.language == Language::Java {
                    "only decimal long literals with uppercase L suffix supported"
                } else {
                    "only decimal BigInt literals with n suffix supported"
                })
            })?;
        if d.is_empty()
            || d.len() > 19
            || !d.bytes().all(|b| b.is_ascii_digit())
            || (d.len() > 1 && d.starts_with('0'))
        {
            return Err(self.err(if self.language == Language::Java {
                "noncanonical decimal long literal"
            } else {
                "noncanonical decimal BigInt literal"
            }));
        }
        self.i += 1;
        Ok(format!("{d}i64"))
    }
    fn block(&mut self, out: &mut String, depth: usize) -> R<()> {
        if depth > 16 {
            return Err(self.err("block nesting exceeds 16"));
        }
        self.need("{")?;
        out.push_str("{\n");
        while !self.eat("}") {
            if self.peek().is_empty() {
                return Err(self.err("unterminated block"));
            }
            if self.language == Language::Typescript && matches!(self.peek(), "let" | "const") {
                if depth != 0 {
                    return Err(self.err("only root local declarations supported"));
                }
                let m = if self.eat("let") {
                    "mut "
                } else {
                    self.need("const")?;
                    ""
                };
                let n = self.name()?;
                self.need(":")?;
                let ty = self.ts_ty()?;
                self.need("=")?;
                let e = self.expression(1, 0)?;
                self.need(";")?;
                out.push_str(&format!("let {m}{n}:{ty}={e};\n"));
            } else if self.language == Language::Java
                && matches!(self.peek(), "final" | "long" | "boolean")
            {
                if depth != 0 {
                    return Err(self.err("only root local declarations supported"));
                }
                let m = if self.eat("final") { "" } else { "mut " };
                let ty = self.java_ty()?;
                let n = self.name()?;
                self.need("=")?;
                let e = self.expression(1, 0)?;
                self.need(";")?;
                out.push_str(&format!("let {m}{n}:{ty}={e};\n"));
            } else if self.language == Language::Js && self.eat("/**") {
                if depth != 0 {
                    return Err(self.err("only root local declarations supported"));
                }
                self.need("@")?;
                self.need("type")?;
                let ty = self.ty()?;
                self.need("*/")?;
                let m = if self.eat("let") {
                    "mut "
                } else {
                    self.need("const")?;
                    ""
                };
                let n = self.name()?;
                self.need("=")?;
                let e = self.expression(1, 0)?;
                self.need(";")?;
                out.push_str(&format!("let {m}{n}:{ty}={e};\n"));
            } else if self.eat("return") {
                let prev = self.t[self.i - 1];
                let gap = &self.s[prev.offset + prev.text.len()..self.t[self.i].offset];
                if self.language != Language::Java && gap.contains(['\n', '\r']) {
                    return Err(
                        self.err("line terminator after return would alter JS ASI semantics")
                    );
                }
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
                    "=" | "+=" | "-=" | "*=" | "/=" | "%=" | "&=" | "|=" | "^=" | "<<=" | ">>="
                ) {
                    return Err(self.err("only explicit root scalar assignment allowed"));
                }
                self.i += 1;
                let e = self.expression(1, 0)?;
                self.need(";")?;
                out.push_str(&format!("{n} {op} {e};\n"));
            }
            if out.len() > LIMIT {
                return Err(self.err("translated source exceeds limit"));
            }
        }
        out.push_str("}\n");
        Ok(())
    }
    fn ts_function(&mut self, out: &mut String) -> R<()> {
        self.eat("export");
        self.need("function")?;
        let name = self.name()?;
        self.need("(")?;
        let mut p = Vec::new();
        if !self.eat(")") {
            loop {
                if p.len() >= 16 {
                    return Err(self.err("too many parameters"));
                }
                let n = self.name()?;
                self.need(":")?;
                let t = self.ts_ty()?;
                p.push(format!("{n}:{t}"));
                if self.eat(")") {
                    break;
                }
                self.need(",")?;
            }
        }
        self.need(":")?;
        let ret = self.ts_ty()?;
        out.push_str(&format!("fn {name}({})->{ret} ", p.join(",")));
        self.block(out, 0)
    }
    fn java_function(&mut self, out: &mut String) -> R<()> {
        self.need("public")?;
        self.need("static")?;
        let ret = self.java_ty()?;
        let name = self.name()?;
        self.need("(")?;
        let mut p = Vec::new();
        if !self.eat(")") {
            loop {
                if p.len() >= 16 {
                    return Err(self.err("too many parameters"));
                }
                let t = self.java_ty()?;
                let n = self.name()?;
                p.push(format!("{n}:{t}"));
                if self.eat(")") {
                    break;
                }
                self.need(",")?;
            }
        }
        out.push_str(&format!("fn {name}({})->{ret} ", p.join(",")));
        self.block(out, 0)
    }
    fn function(&mut self, out: &mut String, exported: bool) -> R<&'a str> {
        self.need("/**")?;
        let mut params = Vec::new();
        self.need("@")?;
        while self.eat("param") {
            if params.len() >= 16 {
                return Err(self.err("too many parameters"));
            }
            let t = self.ty()?;
            let n = self.name()?;
            params.push((n, t));
            self.need("@")?;
        }
        self.need("returns")?;
        let ret = self.ty()?;
        self.need("*/")?;
        if exported { self.need("export")?; }
        self.need("function")?;
        let name = self.name()?;
        self.need("(")?;
        let mut p = Vec::new();
        for (i, (n, t)) in params.iter().enumerate() {
            if i > 0 {
                self.need(",")?;
            }
            if self.name()? != *n {
                return Err(self.err("parameter names/order must match JSDoc"));
            }
            p.push(format!("{n}:{t}"));
        }
        self.need(")")?;
        out.push_str(&format!("fn {name}({})->{ret} ", p.join(",")));
        self.block(out, 0)?;
        Ok(name)
    }
}
/// Accept only canonical annotations and checked, explicit scalar code. All
/// arguments and returns are in the declared i64/Bool domain, not arbitrary JS.
pub fn import_js(source: &str) -> R<String> {
    let mut p = Parser {
        s: source,
        t: lex(source, false)?,
        i: 0,
        language: Language::Js,
    };
    let mut rust = String::new();
    while !p.peek().is_empty() {
        p.function(&mut rust, false)?;
        if rust.len() > LIMIT {
            return Err(p.err("translated source too large"));
        }
    }
    genesis_typed_import_rust::import_rust(&rust).map_err(|why| {
        format!("Typed JS import: checked scalar subset rejected normalized program: {why}")
    })
}

/// Java source-only, one final class of public static primitive methods. The
/// source contract excludes any Java Unicode escapes (including in comments),
/// because lexical preprocessing would otherwise change tokenization.
pub fn import_java(source: &str) -> R<String> {
    import_java_with_name(source, None)
}

pub fn import_java_named(source: &str, file_stem: &str) -> R<String> {
    import_java_with_name(source, Some(file_stem))
}

fn import_java_with_name(source: &str, file_stem: Option<&str>) -> R<String> {
    if source.as_bytes().contains(&b'\\')
        || source
            .bytes()
            .any(|b| (b < 0x20 && !matches!(b, b'\t' | b'\r' | b'\n')) || b == 0x7f)
    {
        return Err("Typed Java import: lexical escapes/control characters unsupported".into());
    }
    let t = lex(source, false)
        .map_err(|why| why.replacen("Typed JS import", "Typed Java import", 1))?;
    let mut p = Parser {
        s: source,
        t,
        i: 0,
        language: Language::Java,
    };
    p.need("public")?;
    p.need("final")?;
    p.need("class")?;
    let name = p.name()?;
    if file_stem.is_some_and(|stem| stem != name) {
        return Err(p.err("public class name must match input filename"));
    }
    p.need("{")?;
    let mut rust = String::new();
    while !p.eat("}") {
        p.java_function(&mut rust)?;
        if rust.len() > LIMIT {
            return Err(p.err("translated source too large"));
        }
    }
    if !p.peek().is_empty() {
        return Err(p.err("unexpected code after final class"));
    }
    genesis_typed_import_rust::import_rust(&rust).map_err(|why| {
        format!("Typed Java import: checked scalar subset rejected normalized program: {why}")
    })
}

/// Explicit TypeScript primitive annotations, not a general TS compiler.
pub fn import_typescript(source: &str) -> R<String> {
    let t = lex(source, true)
        .map_err(|why| why.replacen("Typed JS import", "Typed TypeScript import", 1))?;
    let mut p = Parser {
        s: source,
        t,
        i: 0,
        language: Language::Typescript,
    };
    let mut rust = String::new();
    while !p.peek().is_empty() {
        p.ts_function(&mut rust)?;
        if rust.len() > LIMIT {
            return Err(p.err("translated source too large"));
        }
    }
    genesis_typed_import_rust::import_rust(&rust).map_err(|why| {
        format!("Typed TypeScript import: checked scalar subset rejected normalized program: {why}")
    })
}

/// Normalize one project unit, requiring explicit top-level exports. The
/// existing single-source route remains byte-for-byte unchanged.
fn typescript_project_unit(source: &str) -> R<(String, String, Vec<String>)> {
    let mut p = Parser {
        s: source, t: lex(source, true)?, i: 0, language: Language::Typescript,
    };
    let mut private = String::new();
    let mut public = String::new();
    let mut names = Vec::new();
    while !p.peek().is_empty() {
        if p.peek() != "export" || p.t.get(p.i + 1).map(|t| t.text) != Some("function") {
            return Err(p.err("TypeScript project requires explicit exported scalar functions"));
        }
        let name = p.t.get(p.i + 2).ok_or("TypeScript project missing function name")?.text.to_owned();
        let mut f = String::new();
        p.ts_function(&mut f)?;
        if names.contains(&name) {
            return Err("TypeScript project duplicate function".into());
        }
        names.push(name);
        private.push_str(&f);
        public.push_str("pub ");
        public.push_str(&f);
        if public.len() > LIMIT {
            return Err("TypeScript project unit exceeds translated source limit".into());
        }
    }
    if names.is_empty() {
        return Err("TypeScript project requires non-empty declaration unit".into());
    }
    names.sort();
    Ok((private, public, names))
}

/// Source-only ESM project profile. Helpers are closed modules; entry must
/// enumerate every helper symbol in exact explicit import rows. Importing
/// source here never resolves installed packages or invokes TypeScript/Node.
pub(super) fn import_typescript_project_units(
    entry: &str, names: &[&str], modules: &[&str],
) -> R<Vec<String>> {
    if names.len() != modules.len() || modules.is_empty() {
        return Err("TypeScript project requires named independent modules".into());
    }
    let mut prefix = String::new();
    let mut normalized = Vec::new();
    let mut symbols = std::collections::BTreeSet::new();
    for (name, source) in names.iter().zip(modules) {
        let (mut private, public, functions) = typescript_project_unit(source)?;
        if functions.iter().any(|f| f == "main" || !symbols.insert(f.clone())) {
            return Err("TypeScript project duplicate helper or helper main".into());
        }
        // Validate the helper in a closed source context before global
        // assembly, so missing module imports cannot become valid by joining.
        private.push_str("fn main()->i64 {0i64}\n");
        genesis_typed_import_rust::import_rust(&private)?;
        prefix.push_str(&format!("import {{ {} }} from './{name}.mjs';\n", functions.join(", ")));
        normalized.push(public);
    }
    let source = entry.strip_prefix(&prefix)
        .ok_or("TypeScript project requires exact explicit helper imports")?;
    let (_, public, entry_symbols) = typescript_project_unit(source)?;
    if !entry_symbols.iter().any(|f| f == "main") || entry_symbols.iter().any(|f| symbols.contains(f)) {
        return Err("TypeScript project entry requires main and unique local functions".into());
    }
    normalized.push(public);
    let units = normalized.iter().map(String::as_str).collect::<Vec<_>>();
    genesis_typed_import_rust::import_rust_project_units(&units)
}

/// Normalize one project unit, requiring explicit top-level exports. The
/// existing single-source route remains byte-for-byte unchanged.
fn javascript_project_unit(source: &str) -> R<(String, String, Vec<String>)> {
    let mut p = Parser {
        s: source, t: lex(source, false)?, i: 0, language: Language::Js,
    };
    let mut private = String::new();
    let mut public = String::new();
    let mut names = Vec::new();
    while !p.peek().is_empty() {
        let mut f = String::new();
        let name = p.function(&mut f, true)?.to_owned();
        if names.contains(&name) {
            return Err("JavaScript project duplicate function".into());
        }
        names.push(name);
        private.push_str(&f);
        public.push_str("pub ");
        public.push_str(&f);
        if public.len() > LIMIT {
            return Err("JavaScript project unit exceeds translated source limit".into());
        }
    }
    if names.is_empty() {
        return Err("JavaScript project requires non-empty declaration unit".into());
    }
    names.sort();
    Ok((private, public, names))
}

/// Source-only ESM project profile. Helpers are closed modules; entry must
/// enumerate every helper symbol in exact explicit import rows. Importing
/// source here never resolves installed packages or invokes JavaScript/Node.
pub(super) fn import_javascript_project_units(
    entry: &str, names: &[&str], modules: &[&str],
) -> R<Vec<String>> {
    if names.len() != modules.len() || modules.is_empty() {
        return Err("JavaScript project requires named independent modules".into());
    }
    let mut prefix = String::new();
    let mut normalized = Vec::new();
    let mut symbols = std::collections::BTreeSet::new();
    for (name, source) in names.iter().zip(modules) {
        let (mut private, public, functions) = javascript_project_unit(source)?;
        if functions.iter().any(|f| f == "main" || !symbols.insert(f.clone())) {
            return Err("JavaScript project duplicate helper or helper main".into());
        }
        // Validate the helper in a closed source context before global
        // assembly, so missing module imports cannot become valid by joining.
        private.push_str("fn main()->i64 {0i64}\n");
        genesis_typed_import_rust::import_rust(&private)?;
        prefix.push_str(&format!("import {{ {} }} from './{name}.mjs';\n", functions.join(", ")));
        normalized.push(public);
    }
    let source = entry.strip_prefix(&prefix)
        .ok_or("JavaScript project requires exact explicit helper imports")?;
    let (_, public, entry_symbols) = javascript_project_unit(source)?;
    if !entry_symbols.iter().any(|f| f == "main") || entry_symbols.iter().any(|f| symbols.contains(f)) {
        return Err("JavaScript project entry requires main and unique local functions".into());
    }
    normalized.push(public);
    let units = normalized.iter().map(String::as_str).collect::<Vec<_>>();
    genesis_typed_import_rust::import_rust_project_units(&units)
}
