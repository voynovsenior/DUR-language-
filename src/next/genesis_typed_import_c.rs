//! Source-only C11 Boolean subset to the explicitly selected Genesis typed IR8.
//! No preprocessing or C execution; all admitted expressions are pure, total
//! and Boolean-valued (C's promotions for !/==/!=/&&/|| are harmless in {0,1}).
//! Lazy &&/|| and negation are admitted only under terminal Bool return
//! or if conditions, not in local initializers, call arguments or equality operands.
//! `int main(void)` returns only nonnegative portable signed-int literals.
//! The result is a DUR source program, not a reconstruction of a C executable.
use super::genesis_typed::lower;
use std::collections::{BTreeMap, BTreeSet};
use std::fmt::Write as _;

const MAX_SOURCE: usize = 65_536;
const MAX_TOKENS: usize = 10_000;
const MAX_DEPTH: usize = 32;
type R<T> = Result<T, String>;
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Tok<'a> {
    Name(&'a str),
    Num(&'a str),
    Sym(&'a str),
    End,
}
fn lex(mut s: &str) -> R<(bool, Vec<Tok<'_>>)> {
    if s.len() > MAX_SOURCE
        || !s.is_ascii()
        || s.contains('\\')
        || s.contains("??")
        || s.contains('\0')
        || s.as_bytes()
            .iter()
            .enumerate()
            .any(|(i, &b)| b == b'\r' && s.as_bytes().get(i + 1) != Some(&b'\n'))
    {
        return Err("typed C import rejects source size, encoding or preprocessing escape".into());
    }
    s = s.trim_start_matches(|c: char| c.is_ascii_whitespace());
    let mut stdbool = false;
    if s.starts_with('#') {
        let (header, rest) = s
            .split_once('\n')
            .ok_or("typed C import requires definitions after header")?;
        if header.trim_end_matches('\r') != "#include <stdbool.h>" {
            return Err("typed C import only admits exact #include <stdbool.h>".into());
        }
        stdbool = true;
        s = rest;
    }
    let bytes = s.as_bytes();
    let mut i = 0;
    let mut result = Vec::new();
    while i < bytes.len() {
        let start = i;
        let b = bytes[i];
        if b.is_ascii_whitespace() {
            i += 1;
            continue;
        }
        // Comments and all preprocessing except the one exact header are
        // deliberately outside this initial grammar. No trigraph/digraph or
        // line-splice interpretation by a foreign compiler is admitted.
        let token = if b.is_ascii_alphabetic() || b == b'_' {
            i += 1;
            while i < bytes.len() && (bytes[i].is_ascii_alphanumeric() || bytes[i] == b'_') {
                i += 1;
            }
            Tok::Name(&s[start..i])
        } else if b.is_ascii_digit() {
            i += 1;
            while i < bytes.len() && bytes[i].is_ascii_digit() {
                i += 1;
            }
            Tok::Num(&s[start..i])
        } else if ["==", "!=", "&&", "||"]
            .iter()
            .any(|op| s[i..].starts_with(op))
        {
            i += 2;
            Tok::Sym(&s[start..i])
        } else if b"(){};,=!".contains(&b) {
            i += 1;
            Tok::Sym(&s[start..i])
        } else {
            return Err(format!("typed C import unsupported token at byte {start}"));
        };
        result.push(token);
        if result.len() > MAX_TOKENS {
            return Err("typed C import token limit".into());
        }
    }
    result.push(Tok::End);
    Ok((stdbool, result))
}
// Standard C keywords, C11 stdbool macros, reserved external names and
// future-library identifier families. A conservative subset intentionally
// rejects names beyond these where the implementation could treat them specially.
fn safe_name(n: &str) -> bool {
    if n.len() > 128
        || !n.as_bytes().first().is_some_and(u8::is_ascii_alphabetic)
        || n.contains("__")
    {
        return false;
    }
    const KEYWORDS:&str="auto break case char const continue default do double else enum extern float for goto if inline int long register restrict return short signed sizeof static struct switch typedef union unsigned void volatile while bool true false main alignas alignof noreturn static_assert thread_local complex imaginary I NULL EOF BUFSIZ FOPEN_MAX stdin stdout stderr errno";
    const RESERVED:&str="abort abs atexit call_once aligned_alloc at_quick_exit calloc exit free getenv malloc quick_exit realloc system bsearch qsort rand srand div ldiv lldiv labs llabs atof atoi atol atoll setlocale localeconv setjmp longjmp signal raise assert perror remove rename tmpfile tmpnam fclose fflush fopen freopen setbuf setvbuf fprintf fscanf printf scanf snprintf sprintf sscanf vfprintf vfscanf vprintf vscanf vsnprintf vsprintf vsscanf fgetc fgets fputc fputs getc getchar putc putchar puts ungetc fread fwrite fgetpos fseek fsetpos ftell rewind clearerr feof ferror clock time difftime mktime asctime ctime gmtime localtime strftime timespec_get va_start va_arg va_end va_copy mblen mbtowc wctomb mbstowcs wcstombs mbrlen mbrtowc mbsinit mbsrtowcs wcrtomb wcsrtombs btowc wctob fwprintf fwscanf swprintf swscanf vfwprintf vfwscanf vswprintf vswscanf vwprintf vwscanf wprintf wscanf fgetwc fgetws fputwc fputws fwide getwc getwchar putwc putwchar ungetwc wctype wctrans towctrans fesetround fegetround feclearexcept fegetexceptflag feraiseexcept fesetexceptflag fetestexcept fegetenv feholdexcept fesetenv feupdateenv imaxabs imaxdiv ctime_s memcpy_s rsize_t size_t ptrdiff_t wchar_t wint_t wctype_t wctrans_t intmax_t uintmax_t intptr_t uintptr_t fenv_t fexcept_t jmp_buf va_list FILE fpos_t time_t clock_t sig_atomic_t";
    // math.h and complex.h reserve every float/double/long-double suffixed
    // spelling. Check the stem rather than trying to infer a foreign ABI.
    const MATH:&str="acos asin atan atan2 cos sin tan acosh asinh atanh cosh sinh tanh exp exp2 expm1 frexp ilogb ldexp log log10 log1p log2 logb modf scalbn scalbln cbrt fabs hypot pow sqrt erf erfc lgamma tgamma ceil floor nearbyint rint lrint llrint round lround llround trunc fmod remainder remquo copysign nan nextafter nexttoward fdim fmax fmin fma cacos casin catan ccos csin ctan cacosh casinh catanh ccosh csinh ctanh cexp clog cabs cpow csqrt carg cimag conj cproj creal";
    let word = |list: &str, needle: &str| list.split_ascii_whitespace().any(|x| x == needle);
    if word(KEYWORDS, n)
        || word(RESERVED, n)
        || word(MATH, n)
        || n.strip_suffix('f').is_some_and(|s| word(MATH, s))
        || n.strip_suffix('l').is_some_and(|s| word(MATH, s))
    {
        return false;
    }
    ![
        "str", "mem", "is", "to", "wcs", "wmem", "atomic_", "thrd_", "cnd_", "mtx_", "tss_", "SIG",
        "LC_", "FE_", "INT", "UINT", "PRI", "SCN", "FLT_", "DBL_", "LDBL_", "HUGE_", "FP_",
        "MATH_", "TIME_", "EXIT_", "RSIZE_", "ATOMIC_",
    ]
    .iter()
    .any(|p| n.starts_with(p))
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
struct Parser<'a> {
    tokens: Vec<Tok<'a>>,
    i: usize,
    stdbool: bool,
    functions: BTreeMap<&'a str, usize>,
    vars: BTreeSet<&'a str>,
    out: String,
    main: bool,
}
impl<'a> Parser<'a> {
    fn peek(&self) -> Tok<'a> {
        self.tokens.get(self.i).copied().unwrap_or(Tok::End)
    }
    fn accept(&mut self, t: Tok<'a>) -> bool {
        if self.peek() == t {
            self.i += 1;
            true
        } else {
            false
        }
    }
    fn need(&mut self, t: Tok<'a>) -> R<()> {
        if self.accept(t) {
            Ok(())
        } else {
            Err(format!(
                "typed C import expected {t:?}, found {:?}",
                self.peek()
            ))
        }
    }
    fn name(&mut self) -> R<&'a str> {
        if let Tok::Name(n) = self.peek() {
            if safe_name(n) {
                self.i += 1;
                return Ok(n);
            }
        }
        Err("typed C import invalid or reserved identifier".into())
    }
    fn bool_ty(&mut self) -> R<()> {
        if self.accept(Tok::Name("_Bool")) || (self.stdbool && self.accept(Tok::Name("bool"))) {
            Ok(())
        } else {
            Err("typed C import requires _Bool or bool from stdbool.h".into())
        }
    }
    fn bounded(depth: usize) -> R<()> {
        if depth > MAX_DEPTH {
            Err("typed C import depth limit".into())
        } else {
            Ok(())
        }
    }
    fn atom(&mut self, depth: usize, allow_lazy: bool) -> R<BoolExpr> {
        Self::bounded(depth)?;
        if self.accept(Tok::Sym("(")) {
            let e = if allow_lazy {
                self.logical_or(depth + 1)?
            } else {
                self.equality(depth + 1, false)?
            };
            self.need(Tok::Sym(")"))?;
            return Ok(BoolExpr {
                text: format!("({})", e.text),
                lazy: e.lazy,
            });
        }
        if self.accept(Tok::Sym("!")) {
            let e = self.atom(depth + 1, allow_lazy)?;
            return Ok(BoolExpr {
                text: format!("!({})", e.text),
                lazy: e.lazy,
            });
        }
        if self.stdbool && self.accept(Tok::Name("true")) {
            return Ok(BoolExpr::simple("true"));
        }
        if self.stdbool && self.accept(Tok::Name("false")) {
            return Ok(BoolExpr::simple("false"));
        }
        let n = self.name()?;
        if self.accept(Tok::Sym("(")) {
            if self.vars.contains(n) {
                return Err("typed C import called a scalar binding".into());
            }
            let arity = *self
                .functions
                .get(n)
                .ok_or("typed C import requires earlier pure Boolean function")?;
            let mut args = Vec::new();
            if !self.accept(Tok::Sym(")")) {
                loop {
                    if args.len() >= arity {
                        return Err("typed C import call arity mismatch".into());
                    }
                    // Call argument expressions never admit && or ||, even
                    // when the call itself appears in a terminal condition.
                    args.push(self.expr(depth + 1)?);
                    if self.accept(Tok::Sym(")")) {
                        break;
                    }
                    self.need(Tok::Sym(","))?;
                }
            }
            if args.len() != arity {
                return Err("typed C import call arity mismatch".into());
            }
            return Ok(BoolExpr::simple(format!("{n}({})", args.join(", "))));
        }
        if !self.vars.contains(n) {
            return Err("typed C import unbound Boolean identifier".into());
        }
        Ok(BoolExpr::simple(n))
    }
    fn equality(&mut self, depth: usize, allow_lazy: bool) -> R<BoolExpr> {
        Self::bounded(depth)?;
        let lhs = self.atom(depth, allow_lazy)?;
        if matches!(self.peek(), Tok::Sym("==" | "!=")) {
            let Tok::Sym(op) = self.peek() else {
                unreachable!()
            };
            self.i += 1;
            let rhs = self.atom(depth + 1, allow_lazy)?;
            if lhs.lazy || rhs.lazy {
                return Err("typed C import rejects lazy equality operands".into());
            }
            if matches!(self.peek(), Tok::Sym("==" | "!=")) {
                return Err(
                    "typed C import requires parentheses around chained Boolean comparisons".into(),
                );
            }
            return Ok(BoolExpr::simple(format!(
                "({} {op} {})",
                lhs.text, rhs.text
            )));
        }
        Ok(lhs)
    }
    fn expr(&mut self, depth: usize) -> R<String> {
        Ok(self.equality(depth, false)?.text)
    }
    // C precedence: prefix !, equality, logical AND, then logical OR.
    // Explicit parentheses preserve the grouping and evaluation order through
    // the canonical DUR frontend; no eager bitwise replacement of lazy ops.
    fn logical_and(&mut self, depth: usize) -> R<BoolExpr> {
        Self::bounded(depth)?;
        let mut lhs = self.equality(depth, true)?;
        let mut count = 0;
        while self.accept(Tok::Sym("&&")) {
            count += 1;
            Self::bounded(depth + count)?;
            let rhs = self.equality(depth + count, true)?;
            lhs = BoolExpr {
                text: format!("({} && {})", lhs.text, rhs.text),
                lazy: true,
            };
        }
        Ok(lhs)
    }
    fn logical_or(&mut self, depth: usize) -> R<BoolExpr> {
        Self::bounded(depth)?;
        let mut lhs = self.logical_and(depth)?;
        let mut count = 0;
        while self.accept(Tok::Sym("||")) {
            count += 1;
            Self::bounded(depth + count)?;
            let rhs = self.logical_and(depth + count)?;
            lhs = BoolExpr {
                text: format!("({} || {})", lhs.text, rhs.text),
                lazy: true,
            };
        }
        Ok(lhs)
    }
    fn integer(&mut self) -> R<String> {
        let Tok::Num(n) = self.peek() else {
            return Err("typed C main must return a portable decimal int literal".into());
        };
        if n.len() > 1 && n.starts_with('0') {
            return Err("typed C import rejects octal spelling".into());
        }
        let value = n
            .parse::<u16>()
            .map_err(|_| "typed C integer literal out of range")?;
        if value > 32767 {
            return Err("typed C integer literal out of portable int range".into());
        }
        self.i += 1;
        Ok(value.to_string())
    }
    fn terminal(&mut self, is_main: bool, depth: usize) -> R<()> {
        Self::bounded(depth)?;
        let pad = "    ".repeat(depth + 1);
        if self.accept(Tok::Name("return")) {
            let v = if is_main {
                self.integer()?
            } else {
                self.logical_or(depth)?.text
            };
            self.need(Tok::Sym(";"))?;
            writeln!(self.out, "{pad}return {v};").unwrap();
            return Ok(());
        }
        self.need(Tok::Name("if"))?;
        self.need(Tok::Sym("("))?;
        let cond = self.logical_or(depth)?.text;
        self.need(Tok::Sym(")"))?;
        self.need(Tok::Sym("{"))?;
        writeln!(self.out, "{pad}if ({cond}) {{").unwrap();
        self.terminal(is_main, depth + 1)?;
        self.need(Tok::Sym("}"))?;
        self.need(Tok::Name("else"))?;
        self.need(Tok::Sym("{"))?;
        writeln!(self.out, "{pad}}} else {{").unwrap();
        self.terminal(is_main, depth + 1)?;
        self.need(Tok::Sym("}"))?;
        writeln!(self.out, "{pad}}}").unwrap();
        Ok(())
    }
    fn function(&mut self) -> R<()> {
        self.vars.clear();
        let is_main = self.accept(Tok::Name("int"));
        let n = if is_main {
            self.need(Tok::Name("main"))?;
            if self.main {
                return Err("typed C duplicate main".into());
            }
            self.main = true;
            "main"
        } else {
            self.bool_ty()?;
            let n = self.name()?;
            if self.functions.contains_key(n) {
                return Err("typed C duplicate function".into());
            }
            n
        };
        self.need(Tok::Sym("("))?;
        let mut params = Vec::new();
        if is_main || self.accept(Tok::Name("void")) {
            if is_main {
                self.need(Tok::Name("void"))?;
            }
            self.need(Tok::Sym(")"))?;
        } else {
            loop {
                self.bool_ty()?;
                let p = self.name()?;
                if p == n
                    || self.functions.contains_key(p)
                    || !self.vars.insert(p)
                    || params.len() >= 16
                {
                    return Err("typed C duplicate/reserved parameter or parameter limit".into());
                }
                params.push(format!("bool {p}"));
                if self.accept(Tok::Sym(")")) {
                    break;
                }
                self.need(Tok::Sym(","))?;
            }
        }
        self.need(Tok::Sym("{"))?;
        writeln!(
            self.out,
            "{} {n}({}) {{",
            if is_main { "int" } else { "bool" },
            params.join(", ")
        )
        .unwrap();
        while self.accept(Tok::Name("const")) {
            self.bool_ty()?;
            let v = self.name()?;
            // Reject shadowing functions/parameters and self-initialization,
            // which would have different name binding or undefined behavior.
            if v == n || self.vars.contains(v) || self.functions.contains_key(v) {
                return Err("typed C local shadowing rejected".into());
            }
            self.need(Tok::Sym("="))?;
            let value = self.expr(0)?;
            self.need(Tok::Sym(";"))?;
            self.vars.insert(v);
            writeln!(self.out, "    bool {v} = {value};").unwrap();
        }
        self.terminal(is_main, 0)?;
        self.need(Tok::Sym("}"))?;
        self.out.push_str("}\n");
        if !is_main {
            self.functions.insert(n, params.len());
        }
        if self.functions.len() > 127 || self.out.len() > MAX_SOURCE {
            return Err("typed C import function/output limit".into());
        }
        Ok(())
    }
}
/// Strictly parse a source-only fragment. Never invoke C or execute source.
/// A second typed lower/validation pass ensures the generated DUR is admitted
/// by the same typed frontend/IR profile and canonical re-lowering semantics.
pub fn import_c(source: &str) -> R<String> {
    let (stdbool, tokens) = lex(source)?;
    let mut p = Parser {
        tokens,
        i: 0,
        stdbool,
        functions: BTreeMap::new(),
        vars: BTreeSet::new(),
        out: String::new(),
        main: false,
    };
    while p.peek() != Tok::End {
        p.function()?;
    }
    if !p.main {
        return Err("typed C import requires int main(void)".into());
    }
    let ir = lower(&p.out)?;
    ir.validate()?;
    Ok(p.out)
}
