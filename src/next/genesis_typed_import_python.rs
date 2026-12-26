//! Source-only Python 3 to the opt-in typed Genesis IR8 subset. This parser
//! never executes Python or invokes a foreign parser. Boolean values are exact
//! bool within this closed, pure program, not Python's general truthiness.
//! Int values are exact signed i64. Python bitwise operations preserve that
//! domain; ordinary arithmetic is admitted only when each intermediate is
//! statically proved representable. Explicit immutable local constants retain
//! their proof; parameters and call results remain unknown. Python floor
//! division/remainder is admitted only where it agrees with IR8 truncation.
//! Shift counts and signed left-shift representability are proved as well.
//! Initialized annotated scalar roots may be reassigned linearly. Exact
//! i64 witnesses are updated or forgotten, and only assigned roots are
//! emitted mutable. Compound floor division/remainder requires semantic
//! agreement with IR8, just as a binary expression does.
//! Bounded nonterminal root if/else writes use independent pre-branch
//! witnesses and retain only equal known i64 facts in the continuation.
//! Bounded builtin range loops use canonical literal bounds, a fresh
//! nonescaping induction name and assignment-only bodies. Each actual
//! iteration is analyzed with its own exact induction witness.
//! Explicit immutable root tuple literals and scalar literal-index projections
//! are admitted with the same bounded shape as Genesis tuple flattening.
use super::genesis_typed::{lower, ScalarType};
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
            } else if matches!(bytes.get(at..at + 3), Some(b"//=" | b"<<=" | b">>=")) {
                at += 3;
            } else if matches!(
                bytes.get(at..at + 2),
                Some(
                    b"->"
                        | b"=="
                        | b"!="
                        | b"<="
                        | b">="
                        | b"//"
                        | b"<<"
                        | b">>"
                        | b"+="
                        | b"-="
                        | b"*="
                        | b"%="
                        | b"&="
                        | b"|="
                        | b"^="
                )
            ) {
                at += 2;
            } else if b"()[],:=-+*~&^|<>%".contains(&bytes[at]) {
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
#[derive(Clone)]
struct Signature {
    params: Vec<ScalarType>,
    ret: ScalarType,
}
struct ValueExpr {
    text: String,
    ty: ScalarType,
    lazy: bool,
    known: Option<i64>,
}
impl ValueExpr {
    fn simple(text: impl Into<String>, ty: ScalarType) -> Self {
        Self {
            text: text.into(),
            ty,
            lazy: false,
            known: None,
        }
    }
    fn literal(n: i64) -> Self {
        Self {
            text: n.to_string(),
            ty: ScalarType::Int,
            lazy: false,
            known: Some(n),
        }
    }
}
fn type_name(ty: ScalarType) -> &'static str {
    match ty {
        ScalarType::Bool => "bool",
        ScalarType::Int => "int",
    }
}
#[derive(Clone, Copy)]
struct ScalarBinding {
    ty: ScalarType,
    known: Option<i64>,
}
#[derive(Clone)]
enum Binding {
    Scalar(ScalarBinding),
    Tuple(BTreeMap<Vec<usize>, ScalarBinding>),
}
impl Binding {
    fn parameter(ty: ScalarType) -> Self {
        Self::Scalar(ScalarBinding { ty, known: None })
    }
}
enum TupleType {
    Scalar(ScalarType),
    Tuple(Vec<TupleType>),
}
impl TupleType {
    fn dur(&self) -> String {
        match self {
            Self::Scalar(ty) => type_name(*ty).to_owned(),
            Self::Tuple(items) => format!(
                "Tuple<{}>",
                items.iter().map(Self::dur).collect::<Vec<_>>().join(",")
            ),
        }
    }
}
struct Expr<'a, 'b> {
    words: &'b [&'a str],
    at: usize,
    line: usize,
    scope: &'b BTreeMap<&'a str, Binding>,
    functions: &'b BTreeMap<&'a str, Signature>,
}
impl<'a, 'b> Expr<'a, 'b> {
    fn new(
        line: &'b Line<'a>,
        scope: &'b BTreeMap<&'a str, Binding>,
        functions: &'b BTreeMap<&'a str, Signature>,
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
    fn ty(&mut self) -> R<ScalarType> {
        if self.eat("bool") {
            Ok(ScalarType::Bool)
        } else if self.eat("int") {
            Ok(ScalarType::Int)
        } else {
            Err(self.error("only exact bool/int annotations admitted"))
        }
    }
    fn tuple_type(&mut self, depth: usize, leaves: &mut usize) -> R<TupleType> {
        if self.eat("tuple") {
            if depth >= 3 {
                return Err(self.error("tuple nesting limit"));
            }
            self.need("[")?;
            let mut items = Vec::new();
            loop {
                if items.len() >= 8 {
                    return Err(self.error("tuple item limit"));
                }
                items.push(self.tuple_type(depth + 1, leaves)?);
                if self.eat("]") {
                    break;
                }
                self.need(",")?;
            }
            Ok(TupleType::Tuple(items))
        } else {
            *leaves += 1;
            if *leaves > 32 {
                return Err(self.error("tuple scalar leaf limit"));
            }
            Ok(TupleType::Scalar(self.ty()?))
        }
    }
    fn tuple_literal(
        &mut self,
        shape: &TupleType,
        path: &mut Vec<usize>,
        fields: &mut BTreeMap<Vec<usize>, ScalarBinding>,
    ) -> R<String> {
        match shape {
            TupleType::Scalar(ty) => {
                let value = self.logical_not(0, false)?;
                self.expect_type(&value, *ty)?;
                fields.insert(
                    path.clone(),
                    ScalarBinding {
                        ty: *ty,
                        known: value.known,
                    },
                );
                Ok(value.text)
            }
            TupleType::Tuple(items) => {
                self.need("(")?;
                let mut vals = Vec::with_capacity(items.len());
                for (i, item) in items.iter().enumerate() {
                    if i != 0 {
                        self.need(",")?;
                    }
                    path.push(i);
                    vals.push(self.tuple_literal(item, path, fields)?);
                    path.pop();
                }
                // Python requires a comma for singleton tuple literals.
                if items.len() == 1 {
                    self.need(",")?;
                } else {
                    self.eat(",");
                }
                self.need(")")?;
                let comma = if vals.len() == 1 { "," } else { "" };
                Ok(format!("({}{comma})", vals.join(", ")))
            }
        }
    }
    fn bounded(&self, depth: usize) -> R<()> {
        if depth > MAX_DEPTH {
            Err(self.error("expression depth limit"))
        } else {
            Ok(())
        }
    }
    fn expect_type(&self, e: &ValueExpr, ty: ScalarType) -> R<()> {
        if e.ty != ty {
            Err(self.error("explicit scalar type mismatch; no Python truthiness/coercion"))
        } else {
            Ok(())
        }
    }
    fn decimal(&mut self, negative: bool) -> R<ValueExpr> {
        let n = self.peek();
        if n.is_empty()
            || !n.bytes().all(|b| b.is_ascii_digit())
            || (n.len() > 1 && n.starts_with('0'))
            || n.len() > 19
        {
            return Err(self.error("expected canonical signed decimal i64 literal"));
        }
        self.at += 1;
        let lit = if negative {
            format!("-{n}")
        } else {
            n.to_owned()
        };
        Ok(ValueExpr::literal(lit.parse::<i64>().map_err(|_| {
            self.error("integer literal out of i64 range")
        })?))
    }
    fn atom(&mut self, depth: usize, allow_lazy: bool) -> R<ValueExpr> {
        self.bounded(depth)?;
        if self.eat("(") {
            let mut e = if allow_lazy {
                self.logical_or(depth + 1)?
            } else {
                self.logical_not(depth + 1, false)?
            };
            self.need(")")?;
            e.text = format!("({})", e.text);
            return Ok(e);
        }
        if self.eat("True") {
            return Ok(ValueExpr::simple("true", ScalarType::Bool));
        }
        if self.eat("False") {
            return Ok(ValueExpr::simple("false", ScalarType::Bool));
        }
        if self
            .peek()
            .as_bytes()
            .first()
            .is_some_and(u8::is_ascii_digit)
        {
            return self.decimal(false);
        }
        let n = self.name()?;
        if self.eat("(") {
            if self.scope.contains_key(n) {
                return Err(self.error("cannot call scalar binding"));
            }
            let sig = self
                .functions
                .get(n)
                .ok_or_else(|| self.error("only earlier pure scalar functions may be called"))?;
            let mut args = Vec::new();
            if !self.eat(")") {
                loop {
                    let ty = *sig
                        .params
                        .get(args.len())
                        .ok_or_else(|| self.error("call arity mismatch"))?;
                    let arg = self.logical_not(depth + 1, false)?;
                    self.expect_type(&arg, ty)?;
                    args.push(arg.text);
                    if self.eat(")") {
                        break;
                    }
                    self.need(",")?;
                }
            }
            if args.len() != sig.params.len() {
                return Err(self.error("call arity mismatch"));
            }
            return Ok(ValueExpr::simple(
                format!("{n}({})", args.join(", ")),
                sig.ret,
            ));
        }
        let binding = self
            .scope
            .get(n)
            .ok_or_else(|| self.error("unbound scalar identifier"))?;
        let mut text = n.to_owned();
        let scalar = match binding {
            Binding::Scalar(value) => *value,
            Binding::Tuple(fields) => {
                let mut path = Vec::new();
                while self.eat("[") {
                    let index = self.peek();
                    // Strict nonnegative literal index, no computed or negative
                    // Python indexing, slicing, nor bool-as-int index.
                    if path.len() == 3 || index.len() != 1 || !index.as_bytes()[0].is_ascii_digit()
                    {
                        return Err(
                            self.error("tuple projection requires a nonnegative literal index")
                        );
                    }
                    self.at += 1;
                    self.need("]")?;
                    let k = (index.as_bytes()[0] - b'0') as usize;
                    path.push(k);
                    text.push('.');
                    text.push_str(index);
                }
                *fields.get(&path).ok_or_else(|| {
                    self.error("tuple projection must name an initialized scalar leaf")
                })?
            }
        };
        Ok(ValueExpr {
            text,
            ty: scalar.ty,
            lazy: false,
            known: scalar.known,
        })
    }
    fn unary(&mut self, depth: usize, allow_lazy: bool) -> R<ValueExpr> {
        self.bounded(depth)?;
        if self.eat("-") {
            // Direct negative literal handles i64::MIN without an intermediate
            // positive out-of-range value and preserves existing import bytes.
            if self
                .peek()
                .as_bytes()
                .first()
                .is_some_and(u8::is_ascii_digit)
            {
                return self.decimal(true);
            }
            let e = self.unary(depth + 1, allow_lazy)?;
            self.expect_type(&e, ScalarType::Int)?;
            let known = e
                .known
                .and_then(i64::checked_neg)
                .ok_or_else(|| self.error("Python dynamic or overflowing negation refused"))?;
            return Ok(ValueExpr {
                text: format!("-({})", e.text),
                ty: ScalarType::Int,
                lazy: false,
                known: Some(known),
            });
        }
        if self.eat("~") {
            let e = self.unary(depth + 1, allow_lazy)?;
            self.expect_type(&e, ScalarType::Int)?;
            return Ok(ValueExpr {
                text: format!("~({})", e.text),
                ty: ScalarType::Int,
                lazy: false,
                known: e.known.map(|v| !v),
            });
        }
        self.atom(depth, allow_lazy)
    }
    fn binary_int(&self, l: ValueExpr, op: &str, r: ValueExpr) -> R<ValueExpr> {
        self.expect_type(&l, ScalarType::Int)?;
        self.expect_type(&r, ScalarType::Int)?;
        // Unlike Python's arbitrary integers, the IR8 VM traps outside i64.
        // Prove every arithmetic subexpression by checked constant evaluation;
        // unknown-argument arithmetic is never silently assigned DUR semantics.
        let known = match op {
            "+" | "-" | "*" => {
                let a = l
                    .known
                    .ok_or_else(|| self.error("dynamic Python arithmetic refused"))?;
                let b = r
                    .known
                    .ok_or_else(|| self.error("dynamic Python arithmetic refused"))?;
                Some(
                    match op {
                        "+" => a.checked_add(b),
                        "-" => a.checked_sub(b),
                        _ => a.checked_mul(b),
                    }
                    .ok_or_else(|| self.error("Python literal arithmetic exceeds i64"))?,
                )
            }
            "//" | "%" => {
                let a = l
                    .known
                    .ok_or_else(|| self.error("dynamic Python floor division/remainder refused"))?;
                let b = r
                    .known
                    .ok_or_else(|| self.error("dynamic Python floor division/remainder refused"))?;
                if b == 0 {
                    return Err(self.error("Python literal division/remainder by zero"));
                }
                if a == i64::MIN && b == -1 {
                    return Err(
                        self.error("Python MIN/-1 division/remainder differs from checked i64")
                    );
                }
                // Rust's checked division and remainder have the same
                // truncation-towards-zero semantics as typed IR8. Python's
                // quotient instead floors; its remainder follows the divisor.
                // With opposite signs and a nonzero truncating remainder both
                // operations differ. Refuse rather than silently translate.
                let q = a
                    .checked_div(b)
                    .ok_or_else(|| self.error("Python quotient outside checked i64"))?;
                let rem = a
                    .checked_rem(b)
                    .ok_or_else(|| self.error("Python remainder outside checked i64"))?;
                if rem != 0 && (a < 0) != (b < 0) {
                    return Err(
                        self.error("Python floor division/remainder differs from DUR truncation")
                    );
                }
                Some(if op == "//" { q } else { rem })
            }
            "<<" | ">>" => {
                let a = l
                    .known
                    .ok_or_else(|| self.error("dynamic Python shift refused"))?;
                let b = r
                    .known
                    .ok_or_else(|| self.error("dynamic Python shift refused"))?;
                if !(0..64).contains(&b) {
                    return Err(self.error("Python shift count outside checked i64 0..63"));
                }
                let count = b as u32;
                // For i64 a and count <=63, the signed i128 mathematical
                // product cannot overflow i128. The checked narrowing proves
                // Python's arbitrary-integer left shift has an i64 result.
                Some(if op == "<<" {
                    i64::try_from(i128::from(a) << count)
                        .map_err(|_| self.error("Python left shift exceeds checked i64"))?
                } else {
                    a >> count
                })
            }
            "&" | "^" | "|" => l.known.zip(r.known).map(|(a, b)| match op {
                "&" => a & b,
                "^" => a ^ b,
                _ => a | b,
            }),
            _ => return Err(self.error("unsupported integer operator")),
        };
        Ok(ValueExpr {
            text: format!(
                "({} {} {})",
                l.text,
                if op == "//" { "/" } else { op },
                r.text
            ),
            ty: ScalarType::Int,
            lazy: false,
            known,
        })
    }
    fn binary_level(&mut self, depth: usize, allow_lazy: bool, level: usize) -> R<ValueExpr> {
        // Python precedence from weakest to strongest: | ^ & shifts +,- * // % unary.
        let ops: &[&str] = match level {
            0 => &["|"],
            1 => &["^"],
            2 => &["&"],
            3 => &["<<", ">>"],
            4 => &["+", "-"],
            5 => &["*", "//", "%"],
            _ => return self.unary(depth, allow_lazy),
        };
        let mut lhs = self.binary_level(depth, allow_lazy, level + 1)?;
        let mut count = 0;
        while ops.contains(&self.peek()) {
            let op = self.peek();
            self.at += 1;
            count += 1;
            self.bounded(depth + count)?;
            let rhs = self.binary_level(depth + count, allow_lazy, level + 1)?;
            lhs = self.binary_int(lhs, op, rhs)?;
        }
        Ok(lhs)
    }
    fn equality(&mut self, depth: usize, allow_lazy: bool) -> R<ValueExpr> {
        let lhs = self.binary_level(depth, allow_lazy, 0)?;
        if matches!(self.peek(), "==" | "!=" | "<" | "<=" | ">" | ">=") {
            let op = self.peek();
            self.at += 1;
            let rhs = self.binary_level(depth + 1, allow_lazy, 0)?;
            if lhs.lazy || rhs.lazy {
                return Err(self.error("lazy comparison operands unsupported"));
            }
            self.expect_type(&rhs, lhs.ty)?;
            if !matches!(op, "==" | "!=") {
                self.expect_type(&lhs, ScalarType::Int)?;
            }
            if matches!(self.peek(), "==" | "!=" | "<" | "<=" | ">" | ">=") {
                return Err(self.error("Python chained comparisons unsupported"));
            }
            return Ok(ValueExpr::simple(
                format!("({} {op} {})", lhs.text, rhs.text),
                ScalarType::Bool,
            ));
        }
        Ok(lhs)
    }
    // Python: comparisons bind more tightly than not, then and, then or.
    fn logical_not(&mut self, depth: usize, allow_lazy: bool) -> R<ValueExpr> {
        self.bounded(depth)?;
        if self.eat("not") {
            let e = self.logical_not(depth + 1, allow_lazy)?;
            self.expect_type(&e, ScalarType::Bool)?;
            return Ok(ValueExpr {
                text: format!("!({})", e.text),
                ty: ScalarType::Bool,
                lazy: e.lazy,
                known: None,
            });
        }
        self.equality(depth, allow_lazy)
    }
    fn logical_and(&mut self, depth: usize) -> R<ValueExpr> {
        let mut lhs = self.logical_not(depth, true)?;
        let mut count = 0;
        while self.eat("and") {
            count += 1;
            self.bounded(depth + count)?;
            let rhs = self.logical_not(depth + count, true)?;
            self.expect_type(&lhs, ScalarType::Bool)?;
            self.expect_type(&rhs, ScalarType::Bool)?;
            lhs = ValueExpr {
                text: format!("({} && {})", lhs.text, rhs.text),
                ty: ScalarType::Bool,
                lazy: true,
                known: None,
            };
        }
        Ok(lhs)
    }
    fn logical_or(&mut self, depth: usize) -> R<ValueExpr> {
        let mut lhs = self.logical_and(depth)?;
        let mut count = 0;
        while self.eat("or") {
            count += 1;
            self.bounded(depth + count)?;
            let rhs = self.logical_and(depth + count)?;
            self.expect_type(&lhs, ScalarType::Bool)?;
            self.expect_type(&rhs, ScalarType::Bool)?;
            lhs = ValueExpr {
                text: format!("({} || {})", lhs.text, rhs.text),
                ty: ScalarType::Bool,
                lazy: true,
                known: None,
            };
        }
        Ok(lhs)
    }
}
struct Parser<'a> {
    lines: Vec<Line<'a>>,
    at: usize,
    functions: BTreeMap<&'a str, Signature>,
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
        ret: ScalarType,
        scope: &BTreeMap<&'a str, Binding>,
    ) -> R<()> {
        let mut e = Expr::new(self.line(indent)?, scope, &self.functions);
        let pad = " ".repeat(indent);
        if e.eat("if") {
            if depth >= 16 {
                return Err(e.error("terminal branch depth limit"));
            }
            let cond = e.logical_or(0)?;
            e.expect_type(&cond, ScalarType::Bool)?;
            let cond = cond.text;
            e.need(":")?;
            e.end()?;
            self.append(&format!("{pad}if ({cond}) {{\n"))?;
            self.at += 1;
            self.terminal(indent + 4, depth + 1, ret, scope)?;
            let mut other = Expr::new(self.line(indent)?, scope, &self.functions);
            other.need("else")?;
            other.need(":")?;
            other.end()?;
            self.append(&format!("{pad}}} else {{\n"))?;
            self.at += 1;
            self.terminal(indent + 4, depth + 1, ret, scope)?;
            self.append(&format!("{pad}}}\n"))?;
        } else {
            e.need("return")?;
            let value = e.logical_or(0)?;
            e.expect_type(&value, ret)?;
            let value = value.text;
            e.end()?;
            self.append(&format!("{pad}return {value};\n"))?;
            self.at += 1;
        }
        Ok(())
    }
    fn is_assignment(&self, at: usize, indent: usize) -> bool {
        self.lines.get(at).is_some_and(|line| {
            line.indent == indent
                && line.words.first().is_some_and(|n| name_ok(n))
                && line.words.get(1).is_some_and(|op| {
                    matches!(
                        *op,
                        "=" | "+="
                            | "-="
                            | "*="
                            | "//="
                            | "%="
                            | "&="
                            | "|="
                            | "^="
                            | "<<="
                            | ">>="
                    )
                })
        })
    }

    fn assignment(
        &mut self,
        indent: usize,
        scope: &mut BTreeMap<&'a str, Binding>,
        scalar_roots: &BTreeSet<&'a str>,
        assigned: &mut BTreeSet<&'a str>,
    ) -> R<()> {
        let pad = " ".repeat(indent);
        let mut local = Expr::new(self.line(indent)?, scope, &self.functions);
        let v = local.name()?;
        if !scalar_roots.contains(v) {
            return Err(local.error("assignment requires an initialized annotated scalar root"));
        }
        let Some(Binding::Scalar(old)) = scope.get(v) else {
            return Err(local.error("assignment to non-scalar binding"));
        };
        let old = *old;
        let op = local.peek();
        local.at += 1;
        let rhs = local.logical_not(0, false)?;
        local.expect_type(&rhs, old.ty)?;
        local.end()?;
        let rendered = rhs.text.clone();
        let known = if op == "=" {
            rhs.known
        } else {
            let lhs = ValueExpr {
                text: v.to_owned(),
                ty: old.ty,
                lazy: false,
                known: old.known,
            };
            local.binary_int(lhs, &op[..op.len() - 1], rhs)?.known
        };
        scope.insert(v, Binding::Scalar(ScalarBinding { ty: old.ty, known }));
        assigned.insert(v);
        let dur_op = if op == "//=" { "/=" } else { op };
        self.append(&format!("{pad}{v} {dur_op} {rendered};\n"))?;
        self.at += 1;
        Ok(())
    }

    // Existing terminal condition/return trees are dispatched unchanged.
    // A nonterminal write join starts with an assignment at the first arm's
    // exact indentation; both arms must be nonempty and assignment-only.
    fn root_join(
        &mut self,
        scope: &mut BTreeMap<&'a str, Binding>,
        scalar_roots: &BTreeSet<&'a str>,
        assigned: &mut BTreeSet<&'a str>,
    ) -> R<bool> {
        if !self.is_assignment(self.at + 1, 8) {
            return Ok(false);
        }
        let mut e = Expr::new(self.line(4)?, scope, &self.functions);
        e.need("if")?;
        let cond = e.logical_or(0)?;
        e.expect_type(&cond, ScalarType::Bool)?;
        e.need(":")?;
        e.end()?;
        let incoming = scope.clone();
        self.append(&format!("    if ({}) {{\n", cond.text))?;
        self.at += 1;
        self.join_arm(scope, scalar_roots, assigned)?;
        let then_scope = std::mem::replace(scope, incoming);
        let mut other = Expr::new(self.line(4)?, scope, &self.functions);
        other.need("else")?;
        other.need(":")?;
        other.end()?;
        self.append("    } else {\n")?;
        self.at += 1;
        self.join_arm(scope, scalar_roots, assigned)?;
        // Both arms had identical root declarations; their witness facts
        // intersect, while syntactic mutability is the union of all writes.
        // Tuple values and parameters cannot be assigned by either arm.
        for (name, binding) in scope.iter_mut() {
            if let Binding::Scalar(value) = binding {
                let then = then_scope.get(name);
                if !matches!(then, Some(Binding::Scalar(v)) if v.known == value.known) {
                    value.known = None;
                }
            }
        }
        self.append("    }\n")?;
        Ok(true)
    }

    fn join_arm(
        &mut self,
        scope: &mut BTreeMap<&'a str, Binding>,
        scalar_roots: &BTreeSet<&'a str>,
        assigned: &mut BTreeSet<&'a str>,
    ) -> R<()> {
        let mut statements = 0;
        while self.is_assignment(self.at, 8) {
            statements += 1;
            if statements > 32 {
                return Err("typed Python conditional arm exceeds 32 statements".into());
            }
            self.assignment(8, scope, scalar_roots, assigned)?;
        }
        if statements == 0 {
            return Err("typed Python conditional arm must contain root assignments".into());
        }
        Ok(())
    }

    fn root_range(
        &mut self,
        scope: &mut BTreeMap<&'a str, Binding>,
        scalar_roots: &BTreeSet<&'a str>,
        assigned: &mut BTreeSet<&'a str>,
    ) -> R<()> {
        let header = self.at;
        let mut e = Expr::new(self.line(4)?, scope, &self.functions);
        e.need("for")?;
        let index = e.name()?;
        if index == "range" || scope.contains_key(index) || self.functions.contains_key(index) {
            return Err(e.error("range requires a fresh induction name"));
        }
        e.need("in")?;
        e.need("range")?;
        e.need("(")?;
        let negative = e.eat("-");
        let first = e
            .decimal(negative)?
            .known
            .ok_or("range literal witness missing")?;
        let (start, end) = if e.eat(",") {
            let negative = e.eat("-");
            let second = e
                .decimal(negative)?
                .known
                .ok_or("range literal witness missing")?;
            (first, second)
        } else {
            (0, first)
        };
        e.need(")")?;
        e.need(":")?;
        e.end()?;
        let count = (i128::from(end) - i128::from(start)).max(0);
        if count > 32 {
            return Err(e.error("range iteration count exceeds 32"));
        }
        // Python resolves range at runtime and binds a for-target in the
        // whole function, unlike DUR's local induction variable. Refuse all
        // other module occurrences of the name range and any use/rebinding
        // of induction names outside their exact scoped loop bodies.
        if self.lines.iter().any(|line| {
            let occurrences = line.words.iter().filter(|w| **w == "range").count();
            occurrences != 0
                && !(occurrences == 1
                    && line.indent == 4
                    && line.words.first() == Some(&"for")
                    && line.words.get(2) == Some(&"in")
                    && line.words.get(3) == Some(&"range"))
        }) {
            return Err(e.error("builtin range must not be shadowed or otherwise used"));
        }
        let body_start = header + 1;
        let mut body_end = body_start;
        while self.lines.get(body_end).is_some_and(|l| l.indent > 4) {
            if !self.is_assignment(body_end, 8) {
                return Err("typed Python range body requires only root scalar assignments at indentation 8".into());
            }
            body_end += 1;
        }
        if !(1..=16).contains(&(body_end - body_start)) {
            return Err("typed Python range body requires 1..16 root assignments".into());
        }
        let function_start = (0..header)
            .rev()
            .find(|&at| self.lines[at].indent == 0)
            .ok_or("typed Python range function header missing")?;
        let function_end = (body_end..self.lines.len())
            .find(|&at| self.lines[at].indent == 0)
            .unwrap_or(self.lines.len());
        // A Python induction binding persists after every nonempty iteration.
        // We may erase that lifetime only if all observed reads of this name
        // occur inside a root range whose own header binds precisely it.
        // This permits sequential same-name reuse with no use between loops;
        // it does not permit reading the previous loop's final index from a
        // different range (or from its header, a join, or continuation).
        let mut at = function_start;
        while at < function_end {
            let line = &self.lines[at];
            let scoped_header = line.indent == 4
                && line.words.first() == Some(&"for")
                && line.words.get(1) == Some(&index)
                && line.words.get(2) == Some(&"in")
                && line.words.get(3) == Some(&"range")
                && line.words.iter().filter(|w| **w == index).count() == 1;
            if scoped_header {
                at += 1;
                while at < function_end && self.lines[at].indent > 4 {
                    at += 1;
                }
                continue;
            }
            if line.words.contains(&index) {
                return Err(
                    "typed Python range induction must not escape or shadow other function uses"
                        .into(),
                );
            }
            at += 1;
        }
        self.append(&format!("    for(int {index} in {start}..{end}) {{\n"))?;
        let body_out = self.out.len();
        let initial_scope = scope.clone();
        let mut body_text = None;
        for offset in 0..count.max(1) {
            // Empty ranges still require syntax/type checking, but no facts
            // from the speculative iteration may reach the continuation.
            let known = if count == 0 {
                None
            } else {
                Some(
                    i64::try_from(i128::from(start) + offset)
                        .map_err(|_| "typed Python induction overflow")?,
                )
            };
            scope.insert(
                index,
                Binding::Scalar(ScalarBinding {
                    ty: ScalarType::Int,
                    known,
                }),
            );
            self.at = body_start;
            self.out.truncate(body_out);
            while self.at < body_end {
                self.assignment(8, scope, scalar_roots, assigned)?;
            }
            if self.at != body_end {
                return Err("typed Python invalid range body boundary".into());
            }
            let emitted = &self.out[body_out..];
            if body_text.as_deref().is_some_and(|text| text != emitted) {
                return Err("typed Python inconsistent range rendering".into());
            }
            if body_text.is_none() {
                body_text = Some(emitted.to_owned());
            }
        }
        scope.remove(index);
        if count == 0 {
            *scope = initial_scope;
        }
        self.append("    }\n")?;
        Ok(())
    }

    fn function(&mut self) -> R<()> {
        let mut scope = BTreeMap::new();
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
                    || params.iter().any(|(name, _)| *name == p)
                    || self.functions.contains_key(p)
                    || params.len() >= 16
                {
                    return Err(e.error("duplicate/shadowing parameter or limit"));
                }
                e.need(":")?;
                let ty = e.ty()?;
                params.push((p, ty));
                if e.eat(")") {
                    break;
                }
                e.need(",")?;
            }
        }
        e.need("->")?;
        let ret = e.ty()?;
        if is_main && ret != ScalarType::Int {
            return Err(e.error("main must return int"));
        }
        e.need(":")?;
        e.end()?;
        scope.extend(
            params
                .iter()
                .map(|(name, ty)| (*name, Binding::parameter(*ty))),
        );
        let declaration = params
            .iter()
            .map(|(p, ty)| format!("{} {p}", type_name(*ty)))
            .collect::<Vec<_>>()
            .join(", ");
        self.append(&format!("{} {n}({declaration}) {{\n", type_name(ret)))?;
        self.at += 1;
        let mut scalar_roots = BTreeSet::new();
        let mut assigned = BTreeSet::new();
        let mut declarations = Vec::new();
        while self
            .lines
            .get(self.at)
            .is_some_and(|l| l.indent == 4 && l.words[0] != "return")
        {
            if self.lines[self.at].words[0] == "for" {
                self.root_range(&mut scope, &scalar_roots, &mut assigned)?;
                continue;
            }
            if self.lines[self.at].words[0] == "if" {
                if self.root_join(&mut scope, &scalar_roots, &mut assigned)? {
                    continue;
                }
                break;
            }
            if self.is_assignment(self.at, 4) {
                self.assignment(4, &mut scope, &scalar_roots, &mut assigned)?;
                continue;
            }
            let mut local = Expr::new(self.line(4)?, &scope, &self.functions);
            let v = local.name()?;
            if v == n || scope.contains_key(v) || self.functions.contains_key(v) {
                return Err(local.error("duplicate or shadowing local"));
            }
            local.need(":")?;
            let (binding, declaration) = if local.peek() == "tuple" {
                let shape = local.tuple_type(0, &mut 0)?;
                local.need("=")?;
                let mut fields = BTreeMap::new();
                let value = local.tuple_literal(&shape, &mut Vec::new(), &mut fields)?;
                (
                    Binding::Tuple(fields),
                    format!("    {} {v} = {value};\n", shape.dur()),
                )
            } else {
                let ty = local.ty()?;
                local.need("=")?;
                let value = local.logical_not(0, false)?;
                let binding = Binding::Scalar(ScalarBinding {
                    ty,
                    known: value.known,
                });
                local.expect_type(&value, ty)?;
                (
                    binding,
                    format!("    {} {v} = {};\n", type_name(ty), value.text),
                )
            };
            local.end()?;
            if matches!(binding, Binding::Scalar(_)) {
                scalar_roots.insert(v);
                declarations.push((self.out.len() + 4, v));
            }
            scope.insert(v, binding);
            self.append(&declaration)?;
            self.at += 1;
        }
        self.terminal(4, 0, ret, &scope)?;
        // Mark only actual stores. Reverse insertion preserves all offsets and
        // old immutable source/IR bytes.
        for (offset, local) in declarations.into_iter().rev() {
            if assigned.contains(local) {
                self.out.insert_str(offset, "mut ");
            }
        }
        if self.out.len() > MAX_SOURCE {
            return Err("typed Python import output limit".into());
        }
        self.append("}\n")?;
        if is_main {
            self.main = true;
        } else {
            self.functions.insert(
                n,
                Signature {
                    params: params.into_iter().map(|(_, ty)| ty).collect(),
                    ret,
                },
            );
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

/// Project profile: independent named flat helper modules and an entry whose
/// leading from-import rows exactly enumerate the declared helper functions.
/// Parse source only; never resolve or execute Python imports here.
pub(super) fn import_python_project_units<'a>(
    entry: &'a str, names: &[&str], modules: &[&'a str],
) -> R<Vec<String>> {
    if names.len() != modules.len() || modules.is_empty() {
        return Err("typed Python project requires named independent modules".into());
    }
    let mut global = BTreeMap::new();
    let mut prefix = String::new();
    let mut out = Vec::new();
    for (name, source) in names.iter().zip(modules) {
        let mut p = Parser {
            lines: lines(source)?, at: 0, functions: BTreeMap::new(),
            main: false, out: String::new(),
        };
        while p.at < p.lines.len() { p.function()?; }
        if p.main || p.functions.is_empty() {
            return Err("typed Python helper unit requires named non-main functions".into());
        }
        let symbols = p.functions.keys().copied().collect::<Vec<_>>();
        prefix.push_str(&format!("from {name} import {}\n", symbols.join(", ")));
        for (symbol, signature) in p.functions {
            if symbol == "range" {
                return Err("typed Python project reserves builtin range in imported modules".into());
            }
            if global.insert(symbol, signature).is_some() {
                return Err("typed Python project duplicate helper function".into());
            }
        }
        out.push(p.out);
    }
    let entry = entry.strip_prefix(&prefix)
        .ok_or("typed Python project requires exact explicit helper imports")?;
    let mut p = Parser {
        lines: lines(entry)?, at: 0, functions: global,
        main: false, out: String::new(),
    };
    while p.at < p.lines.len() { p.function()?; }
    if !p.main { return Err("typed Python project entry requires main".into()); }
    out.push(p.out);
    // Canonical project assembly independently checks the complete output.
    Ok(out)
}
