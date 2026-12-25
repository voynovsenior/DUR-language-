//! Strict source-only C11 Bool and signed int64_t subset to typed IR8.
//! int64_t has exact two's-complement width on supported targets, and all
//! Int operands use that type or exact signed INT64_C/MIN/MAX constants.
//! Dynamic signed arithmetic is refused; each admitted arithmetic
//! intermediate is statically known and representable, so no C signed UB.
//! Immutable explicitly typed locals can carry known i64 witnesses; all
//! original bound operations remain in the translated program. Initialized
//! non-const scalar roots with at least one linear assignment are admitted;
//! known witnesses are updated or removed. Bounded root if/else writes
//! analyze both arms from the same incoming witnesses and retain only
//! identical exact i64 facts in the continuation. Signed shifts
//! require nonnegative operands on the left and exact representability.
//! C Bool promotions in !/==/!=/&&/|| remain within {0,1}; mixed Bool/Int
//! arithmetic, bitwise operations and implicit integer truthiness are refused.
//! The existing int main(void) keeps its portable literal-return contract;
//! int64_t main(void) is a fragment entry, not a conforming C entrypoint.
//! No preprocessing or input execution; target ABI is the supported standard
//! C11 environment (int64_t is not promoted to a wider incompatible type).
use super::genesis_typed::{lower, ScalarType};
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
fn lex(mut s: &str) -> R<(bool, bool, Vec<Tok<'_>>)> {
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
    let mut stdint = false;
    while s.starts_with('#') {
        let (header, rest) = s
            .split_once('\n')
            .ok_or("typed C import requires definitions after header")?;
        match header.trim_end_matches('\r') {
            "#include <stdbool.h>" if !stdbool => stdbool = true,
            "#include <stdint.h>" if !stdint => stdint = true,
            _ => {
                return Err(
                    "typed C import only admits exact nonduplicate stdbool.h/stdint.h includes"
                        .into(),
                );
            }
        }
        s = rest.trim_start_matches(|c: char| c.is_ascii_whitespace());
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
        } else if ["--", "//", "/*", "<%", "%>", "<:", ":>", "%:"]
            .iter()
            .any(|op| s[i..].starts_with(op))
        {
            return Err("typed C import increment/decrement/comment/digraph unsupported".into());
        } else if ["<<=", ">>="].iter().any(|op| s[i..].starts_with(op)) {
            i += 3;
            Tok::Sym(&s[start..i])
        } else if [
            "++", "==", "!=", "&&", "||", "<=", ">=", "<<", ">>", "+=", "-=", "*=", "/=", "%=",
            "&=", "|=", "^=",
        ]
        .iter()
        .any(|op| s[i..].starts_with(op))
        {
            i += 2;
            Tok::Sym(&s[start..i])
        } else if b"(){};,=!~+-*/%&^|<>".contains(&b) {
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
    Ok((stdbool, stdint, result))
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
    const KEYWORDS: &str = "auto break case char const continue default do double else enum extern float for goto if inline int long register restrict return short signed sizeof static struct switch typedef union unsigned void volatile while bool true false main alignas alignof noreturn static_assert thread_local complex imaginary I NULL EOF BUFSIZ FOPEN_MAX stdin stdout stderr errno";
    const RESERVED: &str = "abort abs atexit call_once aligned_alloc at_quick_exit calloc exit free getenv malloc quick_exit realloc system bsearch qsort rand srand div ldiv lldiv labs llabs atof atoi atol atoll setlocale localeconv setjmp longjmp signal raise assert perror remove rename tmpfile tmpnam fclose fflush fopen freopen setbuf setvbuf fprintf fscanf printf scanf snprintf sprintf sscanf vfprintf vfscanf vprintf vscanf vsnprintf vsprintf vsscanf fgetc fgets fputc fputs getc getchar putc putchar puts ungetc fread fwrite fgetpos fseek fsetpos ftell rewind clearerr feof ferror clock time difftime mktime asctime ctime gmtime localtime strftime timespec_get va_start va_arg va_end va_copy mblen mbtowc wctomb mbstowcs wcstombs mbrlen mbrtowc mbsinit mbsrtowcs wcrtomb wcsrtombs btowc wctob fwprintf fwscanf swprintf swscanf vfwprintf vfwscanf vswprintf vswscanf vwprintf vwscanf wprintf wscanf fgetwc fgetws fputwc fputws fwide getwc getwchar putwc putwchar ungetwc wctype wctrans towctrans fesetround fegetround feclearexcept fegetexceptflag feraiseexcept fesetexceptflag fetestexcept fegetenv feholdexcept fesetenv feupdateenv imaxabs imaxdiv ctime_s memcpy_s rsize_t size_t ptrdiff_t wchar_t wint_t wctype_t wctrans_t intmax_t uintmax_t intptr_t uintptr_t fenv_t fexcept_t jmp_buf va_list FILE fpos_t time_t clock_t sig_atomic_t";
    // math.h and complex.h reserve every float/double/long-double suffixed
    // spelling. Check the stem rather than trying to infer a foreign ABI.
    const MATH: &str = "acos asin atan atan2 cos sin tan acosh asinh atanh cosh sinh tanh exp exp2 expm1 frexp ilogb ldexp log log10 log1p log2 logb modf scalbn scalbln cbrt fabs hypot pow sqrt erf erfc lgamma tgamma ceil floor nearbyint rint lrint llrint round lround llround trunc fmod remainder remquo copysign nan nextafter nexttoward fdim fmax fmin fma cacos casin catan ccos csin ctan cacosh casinh catanh ccosh csinh ctanh cexp clog cabs cpow csqrt carg cimag conj cproj creal";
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
fn stdint_reserved(n: &str) -> bool {
    ["int_least", "uint_least", "int_fast", "uint_fast"]
        .iter()
        .any(|p| n.starts_with(p))
        || ["int", "uint"].iter().any(|p| {
            n.strip_prefix(p)
                .and_then(|r| r.strip_suffix("_t"))
                .is_some_and(|digits| {
                    !digits.is_empty() && digits.bytes().all(|b| b.is_ascii_digit())
                })
        })
}
#[derive(Clone, Copy)]
enum ReturnMode {
    PortableMain,
    Scalar(ScalarType),
}
impl ReturnMode {
    fn ty(self) -> ScalarType {
        match self {
            Self::PortableMain => ScalarType::Int,
            Self::Scalar(ty) => ty,
        }
    }
}
struct Parser<'a> {
    tokens: Vec<Tok<'a>>,
    i: usize,
    stdbool: bool,
    stdint: bool,
    functions: BTreeMap<&'a str, Signature>,
    vars: BTreeMap<&'a str, ScalarType>,
    known_locals: BTreeMap<&'a str, i64>,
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
            if safe_name(n) && !(self.stdint && stdint_reserved(n)) {
                self.i += 1;
                return Ok(n);
            }
        }
        Err("typed C import invalid or reserved identifier".into())
    }
    fn ty(&mut self) -> R<ScalarType> {
        if self.accept(Tok::Name("_Bool")) || (self.stdbool && self.accept(Tok::Name("bool"))) {
            Ok(ScalarType::Bool)
        } else if self.stdint && self.accept(Tok::Name("int64_t")) {
            Ok(ScalarType::Int)
        } else {
            Err(
                "typed C import requires _Bool, bool from stdbool.h, or int64_t from stdint.h"
                    .into(),
            )
        }
    }
    fn bounded(depth: usize) -> R<()> {
        if depth > MAX_DEPTH {
            Err("typed C import depth limit".into())
        } else {
            Ok(())
        }
    }
    fn expect_type(e: &ValueExpr, ty: ScalarType) -> R<()> {
        if e.ty == ty {
            Ok(())
        } else {
            Err("typed C import explicit scalar type mismatch; no implicit promotions or truthiness".into())
        }
    }
    fn macro_literal(&mut self) -> R<ValueExpr> {
        self.need(Tok::Sym("("))?;
        let Tok::Num(n) = self.peek() else {
            return Err("typed C INT64_C requires a nonnegative decimal integer token".into());
        };
        if n.len() > 19 || (n.len() > 1 && n.starts_with('0')) {
            return Err("typed C INT64_C requires canonical decimal i64 spelling".into());
        }
        let value = n
            .parse::<i64>()
            .map_err(|_| "typed C INT64_C literal exceeds i64")?;
        self.i += 1;
        self.need(Tok::Sym(")"))?;
        Ok(ValueExpr::literal(value))
    }
    fn atom(&mut self, depth: usize, allow_lazy: bool) -> R<ValueExpr> {
        Self::bounded(depth)?;
        if self.accept(Tok::Sym("(")) {
            let mut e = if allow_lazy {
                self.logical_or(depth + 1)?
            } else {
                self.bit_or(depth + 1, false)?
            };
            self.need(Tok::Sym(")"))?;
            e.text = format!("({})", e.text);
            return Ok(e);
        }
        if self.accept(Tok::Sym("!")) {
            let e = self.atom(depth + 1, allow_lazy)?;
            Self::expect_type(&e, ScalarType::Bool)?;
            return Ok(ValueExpr {
                text: format!("!({})", e.text),
                ty: ScalarType::Bool,
                lazy: e.lazy,
                known: None,
            });
        }
        if self.accept(Tok::Sym("~")) {
            let e = self.atom(depth + 1, allow_lazy)?;
            Self::expect_type(&e, ScalarType::Int)?;
            return Ok(ValueExpr {
                text: format!("~({})", e.text),
                ty: ScalarType::Int,
                lazy: false,
                known: e.known.map(|v| !v),
            });
        }
        if self.accept(Tok::Sym("-")) {
            let e = self.atom(depth + 1, allow_lazy)?;
            Self::expect_type(&e, ScalarType::Int)?;
            let known = e
                .known
                .and_then(i64::checked_neg)
                .ok_or("typed C dynamic or overflowing signed negation refused")?;
            return Ok(ValueExpr {
                text: format!("-({})", e.text),
                ty: ScalarType::Int,
                lazy: false,
                known: Some(known),
            });
        }
        if self.accept(Tok::Sym("+")) {
            let e = self.atom(depth + 1, allow_lazy)?;
            Self::expect_type(&e, ScalarType::Int)?;
            if e.known.is_none() {
                return Err("typed C dynamic unary arithmetic refused".into());
            }
            return Ok(e);
        }
        if self.stdbool && self.accept(Tok::Name("true")) {
            return Ok(ValueExpr::simple("true", ScalarType::Bool));
        }
        if self.stdbool && self.accept(Tok::Name("false")) {
            return Ok(ValueExpr::simple("false", ScalarType::Bool));
        }
        if self.stdint && self.accept(Tok::Name("INT64_MIN")) {
            return Ok(ValueExpr::literal(i64::MIN));
        }
        if self.stdint && self.accept(Tok::Name("INT64_MAX")) {
            return Ok(ValueExpr::literal(i64::MAX));
        }
        if self.stdint && self.accept(Tok::Name("INT64_C")) {
            return self.macro_literal();
        }
        let n = self.name()?;
        if self.accept(Tok::Sym("(")) {
            if self.vars.contains_key(n) {
                return Err("typed C import called a scalar binding".into());
            }
            let sig = self
                .functions
                .get(n)
                .cloned()
                .ok_or("typed C import requires earlier pure scalar function")?;
            let mut args = Vec::new();
            if !self.accept(Tok::Sym(")")) {
                loop {
                    let ty = *sig
                        .params
                        .get(args.len())
                        .ok_or("typed C import call arity mismatch")?;
                    let arg = self.bit_or(depth + 1, false)?;
                    Self::expect_type(&arg, ty)?;
                    args.push(arg.text);
                    if self.accept(Tok::Sym(")")) {
                        break;
                    }
                    self.need(Tok::Sym(","))?;
                }
            }
            if args.len() != sig.params.len() {
                return Err("typed C import call arity mismatch".into());
            }
            return Ok(ValueExpr::simple(
                format!("{n}({})", args.join(", ")),
                sig.ret,
            ));
        }
        let ty = *self
            .vars
            .get(n)
            .ok_or("typed C import unbound scalar identifier")?;
        let mut value = ValueExpr::simple(n, ty);
        if ty == ScalarType::Int {
            value.known = self.known_locals.get(n).copied();
        }
        Ok(value)
    }
    fn binary_int(lhs: ValueExpr, op: &str, rhs: ValueExpr) -> R<ValueExpr> {
        Self::expect_type(&lhs, ScalarType::Int)?;
        Self::expect_type(&rhs, ScalarType::Int)?;
        let known = match op {
            "+" | "-" | "*" => {
                let a = lhs
                    .known
                    .ok_or("typed C dynamic signed arithmetic refused")?;
                let b = rhs
                    .known
                    .ok_or("typed C dynamic signed arithmetic refused")?;
                Some(
                    match op {
                        "+" => a.checked_add(b),
                        "-" => a.checked_sub(b),
                        _ => a.checked_mul(b),
                    }
                    .ok_or("typed C literal arithmetic exceeds i64")?,
                )
            }
            "/" | "%" => {
                let a = lhs
                    .known
                    .ok_or("typed C dynamic signed division/remainder refused")?;
                let b = rhs
                    .known
                    .ok_or("typed C dynamic signed division/remainder refused")?;
                let value = if op == "/" {
                    a.checked_div(b)
                } else {
                    a.checked_rem(b)
                };
                Some(value.ok_or("typed C division/remainder by zero or signed MIN/-1 refused")?)
            }
            "<<" | ">>" => {
                let a = lhs.known.ok_or("typed C dynamic signed shift refused")?;
                let b = rhs.known.ok_or("typed C dynamic signed shift refused")?;
                // C11 signed negative left shift is UB; a negative right
                // shift is implementation-defined. Neither is portable IR8.
                if a < 0 || !(0..64).contains(&b) {
                    return Err("typed C shift requires nonnegative left and count 0..63".into());
                }
                Some(if op == "<<" {
                    i64::try_from(i128::from(a) << (b as u32))
                        .map_err(|_| "typed C signed left shift exceeds i64")?
                } else {
                    a >> (b as u32)
                })
            }
            "&" => lhs.known.zip(rhs.known).map(|(a, b)| a & b),
            "^" => lhs.known.zip(rhs.known).map(|(a, b)| a ^ b),
            "|" => lhs.known.zip(rhs.known).map(|(a, b)| a | b),
            _ => return Err("typed C import unknown integer operator".into()),
        };
        Ok(ValueExpr {
            text: format!("({} {op} {})", lhs.text, rhs.text),
            ty: ScalarType::Int,
            lazy: false,
            known,
        })
    }
    fn multiplicative(&mut self, depth: usize, allow_lazy: bool) -> R<ValueExpr> {
        Self::bounded(depth)?;
        let mut lhs = self.atom(depth, allow_lazy)?;
        let mut count = 0;
        while let Tok::Sym(op @ ("*" | "/" | "%")) = self.peek() {
            self.i += 1;
            count += 1;
            Self::bounded(depth + count)?;
            lhs = Self::binary_int(lhs, op, self.atom(depth + count, allow_lazy)?)?;
        }
        Ok(lhs)
    }
    fn additive(&mut self, depth: usize, allow_lazy: bool) -> R<ValueExpr> {
        let mut lhs = self.multiplicative(depth, allow_lazy)?;
        let mut count = 0;
        while let Tok::Sym(op @ ("+" | "-")) = self.peek() {
            self.i += 1;
            count += 1;
            Self::bounded(depth + count)?;
            lhs = Self::binary_int(lhs, op, self.multiplicative(depth + count, allow_lazy)?)?;
        }
        Ok(lhs)
    }
    fn shift(&mut self, depth: usize, allow_lazy: bool) -> R<ValueExpr> {
        let mut lhs = self.additive(depth, allow_lazy)?;
        let mut count = 0;
        while let Tok::Sym(op @ ("<<" | ">>")) = self.peek() {
            self.i += 1;
            count += 1;
            Self::bounded(depth + count)?;
            lhs = Self::binary_int(lhs, op, self.additive(depth + count, allow_lazy)?)?;
        }
        Ok(lhs)
    }
    fn relational(&mut self, depth: usize, allow_lazy: bool) -> R<ValueExpr> {
        let lhs = self.shift(depth, allow_lazy)?;
        if let Tok::Sym(op @ ("<" | "<=" | ">" | ">=")) = self.peek() {
            self.i += 1;
            let rhs = self.shift(depth + 1, allow_lazy)?;
            if matches!(self.peek(), Tok::Sym("<" | "<=" | ">" | ">=")) {
                return Err(
                    "typed C import requires parentheses around chained comparisons".into(),
                );
            }
            Self::expect_type(&lhs, ScalarType::Int)?;
            Self::expect_type(&rhs, ScalarType::Int)?;
            return Ok(ValueExpr::simple(
                format!("({} {op} {})", lhs.text, rhs.text),
                ScalarType::Bool,
            ));
        }
        Ok(lhs)
    }
    fn equality(&mut self, depth: usize, allow_lazy: bool) -> R<ValueExpr> {
        let lhs = self.relational(depth, allow_lazy)?;
        if let Tok::Sym(op @ ("==" | "!=")) = self.peek() {
            self.i += 1;
            let rhs = self.relational(depth + 1, allow_lazy)?;
            if lhs.lazy || rhs.lazy {
                return Err("typed C import rejects lazy equality operands".into());
            }
            if matches!(self.peek(), Tok::Sym("==" | "!=")) {
                return Err(
                    "typed C import requires parentheses around chained Boolean comparisons".into(),
                );
            }
            Self::expect_type(&rhs, lhs.ty)?;
            return Ok(ValueExpr::simple(
                format!("({} {op} {})", lhs.text, rhs.text),
                ScalarType::Bool,
            ));
        }
        Ok(lhs)
    }
    // C precedence puts relational/equality ABOVE &, ^ and |. Never
    // reinterpret a C promotion such as a & (b==c) as a typed comparison.
    fn bit_and(&mut self, depth: usize, allow_lazy: bool) -> R<ValueExpr> {
        let mut lhs = self.equality(depth, allow_lazy)?;
        let mut count = 0;
        while self.accept(Tok::Sym("&")) {
            count += 1;
            Self::bounded(depth + count)?;
            lhs = Self::binary_int(lhs, "&", self.equality(depth + count, allow_lazy)?)?;
        }
        Ok(lhs)
    }
    fn bit_xor(&mut self, depth: usize, allow_lazy: bool) -> R<ValueExpr> {
        let mut lhs = self.bit_and(depth, allow_lazy)?;
        let mut count = 0;
        while self.accept(Tok::Sym("^")) {
            count += 1;
            Self::bounded(depth + count)?;
            lhs = Self::binary_int(lhs, "^", self.bit_and(depth + count, allow_lazy)?)?;
        }
        Ok(lhs)
    }
    fn bit_or(&mut self, depth: usize, allow_lazy: bool) -> R<ValueExpr> {
        let mut lhs = self.bit_xor(depth, allow_lazy)?;
        let mut count = 0;
        while self.accept(Tok::Sym("|")) {
            count += 1;
            Self::bounded(depth + count)?;
            lhs = Self::binary_int(lhs, "|", self.bit_xor(depth + count, allow_lazy)?)?;
        }
        Ok(lhs)
    }
    fn logical_and(&mut self, depth: usize) -> R<ValueExpr> {
        Self::bounded(depth)?;
        let mut lhs = self.bit_or(depth, true)?;
        let mut count = 0;
        while self.accept(Tok::Sym("&&")) {
            count += 1;
            Self::bounded(depth + count)?;
            let rhs = self.bit_or(depth + count, true)?;
            Self::expect_type(&lhs, ScalarType::Bool)?;
            Self::expect_type(&rhs, ScalarType::Bool)?;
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
        Self::bounded(depth)?;
        let mut lhs = self.logical_and(depth)?;
        let mut count = 0;
        while self.accept(Tok::Sym("||")) {
            count += 1;
            Self::bounded(depth + count)?;
            let rhs = self.logical_and(depth + count)?;
            Self::expect_type(&lhs, ScalarType::Bool)?;
            Self::expect_type(&rhs, ScalarType::Bool)?;
            lhs = ValueExpr {
                text: format!("({} || {})", lhs.text, rhs.text),
                ty: ScalarType::Bool,
                lazy: true,
                known: None,
            };
        }
        Ok(lhs)
    }
    fn portable_main_literal(&mut self) -> R<String> {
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
    fn terminal(&mut self, ret: ReturnMode, depth: usize) -> R<()> {
        Self::bounded(depth)?;
        let pad = "    ".repeat(depth + 1);
        if self.accept(Tok::Name("return")) {
            let text = match ret {
                ReturnMode::PortableMain => self.portable_main_literal()?,
                ReturnMode::Scalar(ty) => {
                    let e = if ty == ScalarType::Bool {
                        self.logical_or(depth)?
                    } else {
                        self.bit_or(depth, false)?
                    };
                    Self::expect_type(&e, ty)?;
                    e.text
                }
            };
            self.need(Tok::Sym(";"))?;
            writeln!(self.out, "{pad}return {text};").unwrap();
            return Ok(());
        }
        self.need(Tok::Name("if"))?;
        self.need(Tok::Sym("("))?;
        let cond = self.logical_or(depth)?;
        Self::expect_type(&cond, ScalarType::Bool)?;
        self.need(Tok::Sym(")"))?;
        self.need(Tok::Sym("{"))?;
        writeln!(self.out, "{pad}if ({}) {{", cond.text).unwrap();
        self.terminal(ret, depth + 1)?;
        self.need(Tok::Sym("}"))?;
        self.need(Tok::Name("else"))?;
        self.need(Tok::Sym("{"))?;
        writeln!(self.out, "{pad}}} else {{").unwrap();
        self.terminal(ret, depth + 1)?;
        self.need(Tok::Sym("}"))?;
        writeln!(self.out, "{pad}}}").unwrap();
        Ok(())
    }
    fn is_assignment(&self) -> bool {
        matches!(self.peek(), Tok::Name(_))
            && self.tokens.get(self.i + 1).is_some_and(|t| {
                matches!(
                    t,
                    Tok::Sym(
                        "=" | "+=" | "-=" | "*=" | "/=" | "%=" | "&=" | "|=" | "^=" | "<<=" | ">>="
                    )
                )
            })
    }

    fn assignment(
        &mut self,
        pad: &str,
        mutable_roots: &BTreeSet<&'a str>,
        assigned: &mut BTreeSet<&'a str>,
    ) -> R<()> {
        let v = self.name()?;
        if !mutable_roots.contains(v) {
            return Err(
                "typed C assignment requires an initialized non-const scalar root local".into(),
            );
        }
        let ty = *self.vars.get(v).ok_or("typed C unknown scalar root")?;
        let Tok::Sym(op) = self.peek() else {
            return Err("typed C assignment operator expected".into());
        };
        self.i += 1;
        let rhs = self.bit_or(0, false)?;
        Self::expect_type(&rhs, ty)?;
        self.need(Tok::Sym(";"))?;
        let rendered = rhs.text.clone();
        let known = if op == "=" {
            rhs.known
        } else {
            // Only direct scalar locations and pure RHS expressions
            // are admitted; no unsequenced writes, references, or
            // implicit integer conversions. Reuse the checked C
            // arithmetic gate, including portable signed shifts.
            let old = ValueExpr {
                text: v.to_owned(),
                ty,
                lazy: false,
                known: self.known_locals.get(v).copied(),
            };
            Self::binary_int(old, &op[..op.len() - 1], rhs)?.known
        };
        if let Some(value) = known {
            self.known_locals.insert(v, value);
        } else {
            self.known_locals.remove(v);
        }
        assigned.insert(v);
        writeln!(self.out, "{pad}{v} {op} {rendered};").unwrap();
        if self.out.len() > MAX_SOURCE {
            return Err("typed C import output limit".into());
        }
        Ok(())
    }

    // Distinguish a write join from the existing terminal if/else return
    // tree. No expression in this grammar can write a scalar root, so
    // speculative condition parsing has no effect on proof facts.
    fn root_join(
        &mut self,
        mutable_roots: &BTreeSet<&'a str>,
        assigned: &mut BTreeSet<&'a str>,
    ) -> R<bool> {
        let start = self.i;
        if !self.accept(Tok::Name("if")) {
            return Ok(false);
        }
        self.need(Tok::Sym("("))?;
        let cond = self.logical_or(0)?;
        Self::expect_type(&cond, ScalarType::Bool)?;
        self.need(Tok::Sym(")"))?;
        self.need(Tok::Sym("{"))?;
        if !self.is_assignment() {
            self.i = start;
            return Ok(false);
        }
        let incoming = self.known_locals.clone();
        writeln!(self.out, "    if ({}) {{", cond.text).unwrap();
        self.join_arm(mutable_roots, assigned)?;
        let then_known = std::mem::replace(&mut self.known_locals, incoming);
        self.need(Tok::Name("else"))?;
        self.need(Tok::Sym("{"))?;
        writeln!(self.out, "    }} else {{").unwrap();
        self.join_arm(mutable_roots, assigned)?;
        // Both arms are checked regardless of condition. C signed overflow
        // or undefined/implementation-defined shifts cannot be silently
        // admitted through a stale witness from the other branch.
        self.known_locals
            .retain(|name, value| then_known.get(name) == Some(value));
        self.accept(Tok::Sym(";"));
        writeln!(self.out, "    }}").unwrap();
        if self.out.len() > MAX_SOURCE {
            return Err("typed C import output limit".into());
        }
        Ok(true)
    }

    fn join_arm(
        &mut self,
        mutable_roots: &BTreeSet<&'a str>,
        assigned: &mut BTreeSet<&'a str>,
    ) -> R<()> {
        let mut statements = 0;
        while self.is_assignment() {
            statements += 1;
            if statements > 32 {
                return Err("typed C conditional assignment arm exceeds 32 statements".into());
            }
            self.assignment("        ", mutable_roots, assigned)?;
        }
        if statements == 0 {
            return Err("typed C conditional arm must contain root assignments".into());
        }
        self.need(Tok::Sym("}"))
    }

    // Only the canonical postincrement header is accepted. A signed
    // iteration begins strictly below end <= INT64_MAX, so i++ is safe.
    fn range_literal(&mut self) -> R<i64> {
        if self.accept(Tok::Name("INT64_MIN")) {
            return Ok(i64::MIN);
        }
        if self.accept(Tok::Name("INT64_MAX")) {
            return Ok(i64::MAX);
        }
        let negative = self.accept(Tok::Sym("-"));
        self.need(Tok::Name("INT64_C"))?;
        let n = self
            .macro_literal()?
            .known
            .ok_or("typed C missing literal witness")?;
        Ok(if negative { -n } else { n })
    }
    fn root_range(
        &mut self,
        func: &str,
        roots: &BTreeSet<&'a str>,
        assigned: &mut BTreeSet<&'a str>,
    ) -> R<()> {
        self.need(Tok::Name("for"))?;
        self.need(Tok::Sym("("))?;
        if !self.stdint {
            return Err("typed C range requires stdint.h".into());
        }
        self.need(Tok::Name("int64_t"))?;
        let index = self.name()?;
        if index == func || self.vars.contains_key(index) || self.functions.contains_key(index) {
            return Err("typed C range requires a fresh induction name".into());
        }
        self.need(Tok::Sym("="))?;
        let start = self.range_literal()?;
        self.need(Tok::Sym(";"))?;
        self.need(Tok::Name(index))?;
        self.need(Tok::Sym("<"))?;
        let end = self.range_literal()?;
        self.need(Tok::Sym(";"))?;
        self.need(Tok::Name(index))?;
        self.need(Tok::Sym("++"))?;
        self.need(Tok::Sym(")"))?;
        self.need(Tok::Sym("{"))?;
        let count = (i128::from(end) - i128::from(start)).max(0);
        if count > 32 {
            return Err("typed C range exceeds 32 iterations".into());
        }
        let initial = self.known_locals.clone();
        let body_start = self.i;
        self.vars.insert(index, ScalarType::Int);
        writeln!(self.out, "    for(int {index} in {start}..{end}) {{").unwrap();
        let out_start = self.out.len();
        let mut first_body = None;
        for offset in 0..count.max(1) {
            if count != 0 {
                let v = i64::try_from(i128::from(start) + offset)
                    .map_err(|_| "typed C induction overflow")?;
                self.known_locals.insert(index, v);
            }
            self.i = body_start;
            self.out.truncate(out_start);
            let mut n = 0;
            while self.is_assignment() {
                n += 1;
                if n > 16 {
                    return Err("typed C range body exceeds 16 assignments".into());
                }
                self.assignment("        ", roots, assigned)?;
            }
            if n == 0 {
                return Err("typed C range requires scalar assignments".into());
            }
            self.need(Tok::Sym("}"))?;
            let emitted = &self.out[out_start..];
            if first_body.as_deref().is_some_and(|s| s != emitted) {
                return Err("typed C range output differs by iteration".into());
            }
            if first_body.is_none() {
                first_body = Some(emitted.to_owned());
            }
        }
        self.vars.remove(index);
        self.known_locals.remove(index);
        // Inspect a dead body for grammar/types, but never export its facts.
        if count == 0 {
            self.known_locals = initial;
        }
        self.out.push_str("    }\n");
        self.accept(Tok::Sym(";"));
        Ok(())
    }

    fn function(&mut self) -> R<()> {
        self.vars.clear();
        self.known_locals.clear();
        let portable = self.accept(Tok::Name("int"));
        let ret = if portable {
            ReturnMode::PortableMain
        } else {
            ReturnMode::Scalar(self.ty()?)
        };
        let is_main = portable || self.peek() == Tok::Name("main");
        let n = if is_main {
            if ret.ty() != ScalarType::Int {
                return Err("typed C main must have int or int64_t return".into());
            }
            self.need(Tok::Name("main"))?;
            if self.main {
                return Err("typed C duplicate main".into());
            }
            self.main = true;
            "main"
        } else {
            let n = self.name()?;
            if self.functions.contains_key(n) {
                return Err("typed C duplicate function".into());
            }
            n
        };
        self.need(Tok::Sym("("))?;
        let mut params = Vec::new();
        let mut types = Vec::new();
        if is_main || self.accept(Tok::Name("void")) {
            if is_main {
                self.need(Tok::Name("void"))?;
            }
            self.need(Tok::Sym(")"))?;
        } else {
            loop {
                let ty = self.ty()?;
                let p = self.name()?;
                if p == n
                    || self.functions.contains_key(p)
                    || self.vars.contains_key(p)
                    || params.len() >= 16
                {
                    return Err("typed C duplicate/reserved parameter or parameter limit".into());
                }
                self.vars.insert(p, ty);
                types.push(ty);
                params.push(format!("{} {p}", type_name(ty)));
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
            type_name(ret.ty()),
            params.join(", ")
        )
        .unwrap();
        let mut mutable_roots = BTreeSet::new();
        let mut assigned = BTreeSet::new();
        loop {
            let immutable = self.accept(Tok::Name("const"));
            if !immutable && !matches!(self.peek(), Tok::Name("_Bool" | "bool" | "int64_t")) {
                if self.peek() == Tok::Name("for") {
                    self.root_range(n, &mutable_roots, &mut assigned)?;
                    continue;
                }
                if self.root_join(&mutable_roots, &mut assigned)? {
                    continue;
                }
                if !self.is_assignment() {
                    break;
                }
                self.assignment("    ", &mutable_roots, &mut assigned)?;
                continue;
            }
            let ty = self.ty()?;
            let v = self.name()?;
            if v == n || self.vars.contains_key(v) || self.functions.contains_key(v) {
                return Err("typed C local shadowing rejected".into());
            }
            self.need(Tok::Sym("="))?;
            let value = self.bit_or(0, false)?;
            Self::expect_type(&value, ty)?;
            self.need(Tok::Sym(";"))?;
            self.vars.insert(v, ty);
            if ty == ScalarType::Int {
                if let Some(witness) = value.known {
                    self.known_locals.insert(v, witness);
                }
            }
            let qualifier = if immutable {
                ""
            } else {
                mutable_roots.insert(v);
                "mut "
            };
            writeln!(
                self.out,
                "    {qualifier}{} {v} = {};",
                type_name(ty),
                value.text
            )
            .unwrap();
            if self.out.len() > MAX_SOURCE {
                return Err("typed C import output limit".into());
            }
        }
        // Keep the earlier read-only profile exact: use const declarations
        // unless a scalar is actually written by the supported root stores.
        if mutable_roots != assigned {
            return Err(
                "typed C non-const scalar roots require a root assignment; use const otherwise"
                    .into(),
            );
        }
        self.terminal(ret, 0)?;
        self.need(Tok::Sym("}"))?;
        self.out.push_str("}\n");
        if !is_main {
            self.functions.insert(
                n,
                Signature {
                    params: types,
                    ret: ret.ty(),
                },
            );
        }
        if self.functions.len() > 127 || self.out.len() > MAX_SOURCE {
            return Err("typed C import function/output limit".into());
        }
        Ok(())
    }
}
/// Strictly parse a source-only fragment. Never invoke C or execute source.
pub fn import_c(source: &str) -> R<String> {
    let (stdbool, stdint, tokens) = lex(source)?;
    let mut p = Parser {
        tokens,
        i: 0,
        stdbool,
        stdint,
        functions: BTreeMap::new(),
        vars: BTreeMap::new(),
        known_locals: BTreeMap::new(),
        out: String::new(),
        main: false,
    };
    while p.peek() != Tok::End {
        p.function()?;
    }
    if !p.main {
        return Err("typed C import requires int main(void) or int64_t main(void) fragment".into());
    }
    let ir = lower(&p.out)?;
    ir.validate()?;
    Ok(p.out)
}

/// Genuine separately compiled C11 library source units. The sole admitted
/// include is the independently pinned canonical project header. Its exact
/// declarations are regenerated from parsed definitions before any publish.
/// dp_entry is the ordinary native library entry mapped to DUR main; it may
/// not be called or reused as a binding in the source.
pub(super) fn import_c_project_units(sources: &[&str], header: &str) -> R<Vec<String>> {
    if !(2..=8).contains(&sources.len()) {
        return Err("Typed C project import: requires 2..8 declaration units".into());
    }
    let mut total_source = header.len();
    let mut total_tokens = 0usize;
    let mut total_rendered = 0usize;
    let mut all_bindings = BTreeSet::new();
    let mut p = Parser {
        tokens: Vec::new(),
        i: 0,
        stdbool: true,
        stdint: true,
        functions: BTreeMap::new(),
        vars: BTreeMap::new(),
        known_locals: BTreeMap::new(),
        out: String::new(),
        main: false,
    };
    let mut outputs = Vec::new();
    for (index, source) in sources.iter().enumerate() {
        total_source += source.len();
        if total_source > MAX_SOURCE {
            return Err("Typed C project import: aggregate source limit".into());
        }
        let body = source
            .strip_prefix("#include \"durproject.h\"\n")
            .ok_or("Typed C project import: exact canonical local header include required")?;
        let (stdbool, stdint, mut tokens) = lex(body)?;
        if stdbool || stdint {
            return Err("Typed C project import: no additional includes".into());
        }
        total_tokens += tokens.len();
        if total_tokens > MAX_TOKENS {
            return Err("Typed C project import: aggregate token limit".into());
        }
        let entry_count = tokens
            .iter()
            .filter(|t| **t == Tok::Name("dp_entry"))
            .count();
        let entry_unit = index + 1 == sources.len();
        if entry_count != usize::from(entry_unit) || tokens.contains(&Tok::Name("main")) {
            return Err("Typed C project import: dp_entry exactly once in final unit; native main forbidden".into());
        }
        // Only the designated nullary int64_t definition becomes the typed
        // main fragment. No token substitution can affect another identifier.
        if entry_unit {
            let at = tokens
                .iter()
                .position(|t| *t == Tok::Name("dp_entry"))
                .unwrap();
            if at == 0
                || tokens[at - 1] != Tok::Name("int64_t")
                || tokens.get(at + 1..at + 5)
                    != Some(&[
                        Tok::Sym("("),
                        Tok::Name("void"),
                        Tok::Sym(")"),
                        Tok::Sym("{"),
                    ])
            {
                return Err(
                    "Typed C project import: int64_t dp_entry(void) definition required".into(),
                );
            }
            tokens[at] = Tok::Name("main");
        }
        p.tokens = tokens;
        p.i = 0;
        p.out.clear();
        while p.peek() != Tok::End {
            if !matches!(p.peek(), Tok::Name("int64_t" | "bool" | "_Bool")) {
                return Err(
                    "Typed C project import: explicit scalar function definition required".into(),
                );
            }
            match p.tokens.get(p.i + 1) {
                Some(Tok::Name(n)) if n.starts_with("dp_") && n.len() > 3 => {}
                Some(Tok::Name("main")) if entry_unit => {}
                _ => {
                    return Err(
                        "Typed C project import: function outside dp_ library namespace".into(),
                    )
                }
            }
            p.function()?;
            all_bindings.extend(p.vars.keys().copied());
        }
        if p.out.is_empty() || p.main != entry_unit {
            return Err(
                "Typed C project import: nonempty unit and sole final dp_entry required".into(),
            );
        }
        total_rendered += p.out.len();
        if total_rendered > MAX_SOURCE {
            return Err("Typed C project import: aggregate rendered limit".into());
        }
        outputs.push(std::mem::take(&mut p.out));
    }
    if p.functions.keys().any(|name| all_bindings.contains(name)) {
        return Err(
            "Typed C project import: local/parameter shadowing project function unsupported".into(),
        );
    }
    let mut signatures = p.functions;
    signatures.insert(
        "dp_entry",
        Signature {
            params: vec![],
            ret: ScalarType::Int,
        },
    );
    let native_type = |ty: ScalarType| match ty {
        ScalarType::Int => "int64_t",
        ScalarType::Bool => "bool",
    };
    let mut canonical = String::from("#include <stdbool.h>\n#include <stdint.h>\n");
    for (name, sig) in signatures {
        let params = if sig.params.is_empty() {
            "void".to_owned()
        } else {
            sig.params
                .iter()
                .map(|t| native_type(*t))
                .collect::<Vec<_>>()
                .join(", ")
        };
        writeln!(canonical, "{} {name}({params});", native_type(sig.ret)).unwrap();
    }
    if header != canonical {
        return Err("Typed C project import: header must byte-match canonical checked definition prototypes".into());
    }
    Ok(outputs)
}
