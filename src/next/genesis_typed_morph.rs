//! Separate typed scalar Morph export; no foreign importer or legacy wire changes.
use super::genesis_morph::BranchLayout;
use super::genesis_typed::{Module, Op, ScalarType};
use std::fmt::Write as _;

#[derive(Clone, Copy, PartialEq, Eq)]
enum Target {
    C,
    Rust,
    Python,
    Go,
    Javascript,
    Cpp,
    Typescript,
    Java,
    Zig,
    Kotlin,
    Csharp,
    Swift,
}
impl Target {
    fn ty(self, t: ScalarType) -> &'static str {
        match (self, t) {
            (Self::C, ScalarType::Int) => "int64_t",
            (Self::Cpp, ScalarType::Int) => "std::int64_t",
            (Self::C, ScalarType::Bool) => "_Bool",
            (Self::Rust | Self::Zig, ScalarType::Int) => "i64",
            (Self::Go, ScalarType::Int) => "int64",
            (Self::Python, ScalarType::Int) => "int",
            (Self::Javascript | Self::Typescript, ScalarType::Int) => "bigint",
            (Self::Typescript | Self::Java, ScalarType::Bool) => "boolean",
            (Self::Java | Self::Csharp, ScalarType::Int) => "long",
            (Self::Kotlin, ScalarType::Int) => "Long",
            (Self::Kotlin, ScalarType::Bool) => "Boolean",
            (Self::Swift, ScalarType::Int) => "Int64",
            (Self::Swift, ScalarType::Bool) => "Bool",
            (_, ScalarType::Bool) => "bool",
        }
    }
    fn literal(self, n: i64) -> String {
        match self {
            Self::C if n == i64::MIN => "INT64_MIN".into(),
            Self::C if n < 0 => format!("(-INT64_C({}))", -n),
            Self::C => format!("INT64_C({n})"),
            Self::Rust if n == i64::MIN => "i64::MIN".into(),
            Self::Rust => format!("{n}i64"),
            Self::Go => format!("int64({n})"),
            Self::Python => n.to_string(),
            Self::Javascript | Self::Typescript => format!("{n}n"),
            Self::Swift if n == i64::MIN => "Int64.min".into(),
            Self::Swift => format!("Int64({n})"),
            Self::Csharp if n == i64::MIN => "long.MinValue".into(),
            Self::Csharp => format!("{n}L"),
            Self::Java | Self::Kotlin if n == i64::MIN => "Long.MIN_VALUE".into(),
            Self::Java | Self::Kotlin => format!("{n}L"),
            Self::Zig => format!("@as(i64, {n})"),
            Self::Cpp if n == i64::MIN => "std::int64_t{INT64_MIN}".into(),
            Self::Cpp if n < 0 => format!("std::int64_t{{-INT64_C({})}}", -n),
            Self::Cpp => format!("std::int64_t{{INT64_C({n})}}"),
        }
    }
    fn boolean(self, b: bool) -> &'static str {
        match (self, b) {
            (Self::Python, true) => "True",
            (Self::Python, false) => "False",
            (_, true) => "true",
            (_, false) => "false",
        }
    }
    fn decl(self, name: &str, ty: ScalarType, expr: &str) -> String {
        match self {
            Self::C => format!("{} {name} = {expr}; (void){name};", self.ty(ty)),
            Self::Rust => format!("let {name}: {} = {expr};", self.ty(ty)),
            Self::Python => format!("{name} = {expr}"),
            Self::Go => format!("var {name} {} = {expr}; _ = {name}", self.ty(ty)),
            Self::Javascript => format!("const {name} = {expr};"),
            Self::Typescript => format!("const {name}: {} = {expr};", self.ty(ty)),
            Self::Java => format!("final {} {name} = {expr};", self.ty(ty)),
            Self::Zig => format!("const {name}: {} = {expr};", self.ty(ty)),
            Self::Swift => format!("let {name}: {} = {expr}; _ = {name}",self.ty(ty)),
            Self::Csharp => format!("{} {name} = {expr}; _ = {name};", self.ty(ty)),
            Self::Kotlin => format!("val {name}: {} = {expr}", self.ty(ty)),
            Self::Cpp => format!("[[maybe_unused]] const {} {name} = {expr};", self.ty(ty)),
        }
    }
    fn signature(self, f: &super::genesis_typed::Function) -> String {
        let name = ident(
            if matches!(self, Self::Java | Self::Zig | Self::Csharp) {
                "dur_impl_"
            } else {
                "dur_fn_"
            },
            &f.name,
        );
        let args = f
            .params
            .iter()
            .map(|(p, t)| {
                let p = ident("dur_arg_", p);
                match self {
                    Self::C | Self::Cpp | Self::Java | Self::Csharp => format!("{} {p}", self.ty(*t)),
                    Self::Go => format!("{p} {}", self.ty(*t)),
                    Self::Javascript => p,
                    Self::Swift => format!("_ {p}: {}", self.ty(*t)),
                    _ => format!("{p}: {}", self.ty(*t)),
                }
            })
            .collect::<Vec<_>>()
            .join(", ");
        let ret = self.ty(f.ret);
        match self {
            Self::C => format!(
                "{ret} {name}({})",
                if args.is_empty() { "void" } else { &args }
            ),
            Self::Rust => format!("fn {name}({args}) -> {ret}"),
            Self::Python => format!("def {name}({args}) -> {ret}"),
            Self::Go => format!("func {name}({args}) {ret}"),
            Self::Javascript => format!("export function {name}({args})"),
            Self::Typescript => format!("export function {name}({args}): {ret}"),
            Self::Java | Self::Csharp => format!("private static {ret} {name}({args})"),
            Self::Zig => format!("fn {name}({args}) DurError!{ret}"),
            Self::Swift => format!("public func {name}({args}) throws -> {ret}"),
            Self::Kotlin => format!("fun {name}({args}): {ret}"),
            Self::Cpp => format!("inline {ret} {name}({args})"),
        }
    }
}
fn ident(prefix: &str, name: &str) -> String {
    let mut s = prefix.to_owned();
    for b in name.bytes() {
        if b.is_ascii_alphanumeric() {
            s.push(char::from(b));
        } else {
            write!(s, "_{b:02x}").unwrap();
        }
    }
    s
}
const C_HELPERS: &str = concat!(
    include_str!("genesis_morph/checked.c.inc"),
    r#"
#include <stdlib.h>
static inline int64_t dur_take(dur_result r) { if (!r.ok) { fputs("DUR: arithmetic trap\n",stderr); exit(1); } return r.value; }
static inline dur_result dur_div(int64_t a,int64_t b) { if (!b || (a==INT64_MIN && b==-1)) return dur_overflow(); return dur_ok(a/b); }
static inline dur_result dur_rem(int64_t a,int64_t b) { if (!b || (a==INT64_MIN && b==-1)) return dur_overflow(); return dur_ok(a%b); }
static inline int64_t dur_from_bits(uint64_t u) { if (u <= (uint64_t)INT64_MAX) return (int64_t)u; return -INT64_C(1) - (int64_t)(UINT64_MAX-u); }
static inline dur_result dur_shl(int64_t a,int64_t b) {
    if (b<0 || b>63) return dur_overflow();
    uint64_t magnitude=a<0 ? UINT64_C(0)-(uint64_t)a : (uint64_t)a;
    uint64_t bound=a<0 ? UINT64_C(1)<<63 : (uint64_t)INT64_MAX;
    if (magnitude > (bound>>b)) return dur_overflow();
    return dur_ok(dur_from_bits((uint64_t)a<<b));
}
static inline dur_result dur_shr(int64_t a,int64_t b) {
    if (b<0 || b>63) return dur_overflow();
    uint64_t bits=(uint64_t)a>>b;
    if(a<0 && b!=0) bits|=UINT64_MAX<<(64-b);
    return dur_ok(dur_from_bits(bits));
}
"#
);
const RUST_HELPERS: &str = r#"// DUR Genesis typed scalar export: checked i64 and bool.
#![allow(dead_code, unused_variables, non_snake_case)]
fn dur_take(x: Option<i64>) -> i64 { match x { Some(n) => n, None => { eprintln!("DUR: arithmetic trap"); std::process::exit(1) } } }
fn dur_shl(a:i64,b:i64)->Option<i64> {
    if !(0..=63).contains(&b) { return None; }
    <i64 as std::convert::TryFrom<i128>>::try_from((a as i128) << (b as u32)).ok()
}
fn dur_shr(a:i64,b:i64)->Option<i64> { if !(0..=63).contains(&b) {None} else {Some(a>>(b as u32))} }
"#;
const PY_HELPERS: &str = r#"# DUR Genesis typed scalar export: checked i64 and bool.
class DurTrap(ArithmeticError):
    pass

def dur_checked(value):
    if type(value) is not int:
        raise TypeError('DUR: exact int required')
    if not -(1<<63) <= value <= (1<<63)-1:
        raise DurTrap()
    return value

def dur_bool(value):
    if type(value) is not bool:
        raise TypeError('DUR: exact bool required')

def dur_div(a,b):
    if b == 0 or (a == -(1<<63) and b == -1):
        raise DurTrap()
    q = abs(a)//abs(b)
    return -q if (a<0)!=(b<0) else q

def dur_rem(a,b):
    return a-dur_div(a,b)*b

def dur_shl(a,b):
    if not 0<=b<=63:
        raise DurTrap()
    return dur_checked(a<<b)

def dur_shr(a,b):
    if not 0<=b<=63:
        raise DurTrap()
    return dur_checked(a>>b)
"#;
const GO_HELPERS: &str = r#"// DUR Genesis Morph: editable Go, checked signed 64-bit arithmetic.
package main

import (
    "fmt"
    "os"
)

const durMin int64 = -9223372036854775808
const durMax int64 = 9223372036854775807

func durAdd(a, b int64) (int64, bool) {
    if (b > 0 && a > durMax-b) || (b < 0 && a < durMin-b) {
        return 0, false
    }
    return a+b, true
}

func durSub(a, b int64) (int64, bool) {
    if (b > 0 && a < durMin+b) || (b < 0 && a > durMax+b) {
        return 0, false
    }
    return a-b, true
}

func durMul(a, b int64) (int64, bool) {
    if (a > 0 && b > 0 && a > durMax/b) ||
        (a > 0 && b < 0 && b < durMin/a) ||
        (a < 0 && b > 0 && a < durMin/b) ||
        (a < 0 && b < 0 && a < durMax/b) {
        return 0, false
    }
    return a*b, true
}

func durNeg(a int64) (int64, bool) {
    if a == durMin { return 0, false }
    return -a, true
}

func durDiv(a, b int64) (int64, bool) {
    if b == 0 || (a == durMin && b == -1) { return 0, false }
    return a/b, true
}

func durRem(a, b int64) (int64, bool) {
    if b == 0 || (a == durMin && b == -1) { return 0, false }
    return a%b, true
}

func durShl(a, b int64) (int64, bool) {
    if b < 0 || b > 63 { return 0, false }
    magnitude := uint64(a)
    bound := uint64(durMax)
    if a < 0 {
        magnitude = uint64(0) - magnitude
        bound = uint64(1) << 63
    }
    if magnitude > (bound >> uint(b)) { return 0, false }
    return int64(uint64(a) << uint(b)), true
}

func durShr(a, b int64) (int64, bool) {
    if b < 0 || b > 63 { return 0, false }
    return a >> uint(b), true
}
"#;

const GO_TAKE: &str = r#"
func durTake(v int64, ok bool) int64 { if !ok { fmt.Fprintln(os.Stderr, "DUR: arithmetic trap"); os.Exit(1) }; return v }
"#;

// Node ESM is both an importable module and a standalone entrypoint.
// BigInt, never JS Number, holds every DUR i64, including input and output.
const JS_HELPERS: &str = r#"// DUR Genesis typed scalar export: checked BigInt i64 and bool (Node ESM).
import process from 'node:process';
import { fileURLToPath } from 'node:url';
import { realpathSync } from 'node:fs';
const durMin = -9223372036854775808n;
const durMax = 9223372036854775807n;
export class DurTrap extends RangeError {
    constructor(kind) {
        super('DUR: arithmetic trap');
        this.name = 'DurTrap';
        this.kind = kind;
    }
}
function durChecked(value) {
    if (value < durMin || value > durMax) throw new DurTrap('overflow');
    return value;
}
function durIntArg(value) {
    if (typeof value !== 'bigint') throw new TypeError('DUR: exact bigint required');
    if (value < durMin || value > durMax) throw new RangeError('DUR: bigint argument outside i64');
}
function durBoolArg(value) {
    if (typeof value !== 'boolean') throw new TypeError('DUR: exact bool required');
}
function durDivCheck(a, b) {
    if (b === 0n) throw new DurTrap('division_by_zero');
    if (a === durMin && b === -1n) throw new DurTrap('overflow');
}
function durDiv(a, b) { durDivCheck(a,b); return a / b; }
function durRem(a, b) { durDivCheck(a,b); return a % b; }
function durShiftCheck(b) {
    if (b < 0n || b > 63n) throw new DurTrap('invalid_shift');
}
function durShl(a, b) { durShiftCheck(b); return durChecked(a << b); }
function durShr(a, b) { durShiftCheck(b); return a >> b; }
"#;
const JS_ENTRY: &str = r#"
function durIsMain() {
    const entry = process.argv[1];
    if (!entry || entry === '-' || process.execArgv.some(arg =>
        arg === '-e' || arg === '--eval' || arg === '-p' || arg === '--print' ||
        arg.startsWith('--eval=') || arg.startsWith('--print='))) return false;
    try {
        return realpathSync(fileURLToPath(import.meta.url)) === realpathSync(entry);
    } catch { return false; }
}
if (durIsMain()) {
    try {
        console.log(dur_fn_main().toString());
    } catch (error) {
        if (!(error instanceof DurTrap)) throw error;
        console.error('DUR: arithmetic trap');
        process.exitCode = 1;
    }
}
"#;

// TypeScript ESM is an importable pure module, deliberately not a Node
// host-specific CLI wrapper. Actual strict tsc typechecking precedes Node
// execution in its qualification; runtime guards also protect JS consumers.
const TS_HELPERS: &str = r#"// DUR Genesis typed TypeScript ESM export: checked bigint i64 and boolean.
const durMin: bigint = -9223372036854775808n;
const durMax: bigint = 9223372036854775807n;
export type DurTrapKind = 'overflow' | 'division_by_zero' | 'invalid_shift';
export class DurTrap extends RangeError {
    readonly kind: DurTrapKind;
    constructor(kind: DurTrapKind) {
        super('DUR: arithmetic trap');
        this.name = 'DurTrap';
        this.kind = kind;
    }
}
function durChecked(value: bigint): bigint {
    if (value < durMin || value > durMax) throw new DurTrap('overflow');
    return value;
}
function durIntArg(value: unknown): asserts value is bigint {
    if (typeof value !== 'bigint') throw new TypeError('DUR: exact bigint required');
    if (value < durMin || value > durMax) throw new RangeError('DUR: bigint argument outside i64');
}
function durBoolArg(value: unknown): asserts value is boolean {
    if (typeof value !== 'boolean') throw new TypeError('DUR: exact bool required');
}
function durDivCheck(a: bigint, b: bigint): void {
    if (b === 0n) throw new DurTrap('division_by_zero');
    if (a === durMin && b === -1n) throw new DurTrap('overflow');
}
function durDiv(a: bigint, b: bigint): bigint { durDivCheck(a,b); return a / b; }
function durRem(a: bigint, b: bigint): bigint { durDivCheck(a,b); return a % b; }
function durShiftCheck(b: bigint): void {
    if (b < 0n || b > 63n) throw new DurTrap('invalid_shift');
}
function durShl(a: bigint, b: bigint): bigint { durShiftCheck(b); return durChecked(a << b); }
function durShr(a: bigint, b: bigint): bigint { durShiftCheck(b); return a >> b; }
"#;

// Portable C++17 checked semantics; no signed arithmetic or signed shift
// executes before its representability guard. No unrepresentable signed
// conversion is used for bit-pattern reconstruction.
const CPP_HELPERS: &str = r#"// DUR Genesis typed scalar export: checked C++17 i64 and bool.
#include <cstdint>
#include <limits>
#include <exception>
#include <tuple>
#include <type_traits>
#include <iostream>

namespace dur_genesis {
using I64 = std::int64_t;
using U64 = std::uint64_t;
inline constexpr I64 durMin = std::numeric_limits<I64>::min();
inline constexpr I64 durMax = std::numeric_limits<I64>::max();
static_assert(std::numeric_limits<I64>::digits == 63 && durMin == -durMax-1);
static_assert(std::numeric_limits<U64>::digits == 64);
enum class TrapKind { overflow, division_by_zero, invalid_shift };
class DurTrap final : public std::exception {
public:
    explicit DurTrap(TrapKind kind) noexcept : kind_(kind) {}
    TrapKind kind() const noexcept { return kind_; }
    const char* category() const noexcept {
        switch (kind_) {
            case TrapKind::overflow: return "overflow";
            case TrapKind::division_by_zero: return "division_by_zero";
            case TrapKind::invalid_shift: return "invalid_shift";
        }
        return "invalid_trap_kind";
    }
    const char* what() const noexcept override { return "DUR: arithmetic trap"; }
private:
    TrapKind kind_;
};
[[noreturn]] inline void durOverflow() { throw DurTrap(TrapKind::overflow); }
inline I64 dur_add(I64 a,I64 b) {
    if ((b>0 && a>durMax-b) || (b<0 && a<durMin-b)) durOverflow();
    return a+b;
}
inline I64 dur_sub(I64 a,I64 b) {
    if ((b>0 && a<durMin+b) || (b<0 && a>durMax+b)) durOverflow();
    return a-b;
}
inline I64 dur_mul(I64 a,I64 b) {
    if ((a>0 && b>0 && a>durMax/b) ||
        (a>0 && b<0 && b<durMin/a) ||
        (a<0 && b>0 && a<durMin/b) ||
        (a<0 && b<0 && a<durMax/b)) durOverflow();
    return a*b;
}
inline I64 dur_neg(I64 a) {
    if (a==durMin) durOverflow();
    return -a;
}
inline void dur_divcheck(I64 a,I64 b) {
    if (b==0) throw DurTrap(TrapKind::division_by_zero);
    if (a==durMin && b==-1) durOverflow();
}
inline I64 dur_div(I64 a,I64 b) { dur_divcheck(a,b); return a/b; }
inline I64 dur_rem(I64 a,I64 b) { dur_divcheck(a,b); return a%b; }
inline I64 dur_from_bits(U64 bits) {
    if (bits <= static_cast<U64>(durMax)) return static_cast<I64>(bits);
    return -I64{1}-static_cast<I64>(std::numeric_limits<U64>::max()-bits);
}
inline unsigned dur_shiftcount(I64 b) {
    if (b<0 || b>63) throw DurTrap(TrapKind::invalid_shift);
    return static_cast<unsigned>(b);
}
inline I64 dur_shl(I64 a,I64 b) {
    const unsigned n=dur_shiftcount(b);
    const U64 raw=static_cast<U64>(a);
    const U64 magnitude=a<0 ? U64{0}-raw:raw;
    const U64 limit=a<0 ? U64{1}<<63:static_cast<U64>(durMax);
    if (magnitude>(limit>>n)) durOverflow();
    return dur_from_bits(raw<<n);
}
inline I64 dur_shr(I64 a,I64 b) {
    const unsigned n=dur_shiftcount(b);
    U64 raw=static_cast<U64>(a)>>n;
    if (a<0 && n!=0) raw|=std::numeric_limits<U64>::max()<<(64-n);
    return dur_from_bits(raw);
}
"#;
const CPP_ENTRY: &str = r#"
} // namespace dur_genesis
#ifndef DUR_GENESIS_NO_MAIN
int main() {
    try {
        std::cout << dur_genesis::dur_fn_main() << '\n';
        return 0;
    } catch (const dur_genesis::DurTrap& trap) {
        std::cerr << trap.what() << '\n';
        return 1;
    }
}
#endif
"#;

fn cpp_strict_overloads(f: &super::genesis_typed::Function) -> String {
    let name = ident("dur_fn_", &f.name);
    let params = f
        .params
        .iter()
        .map(|(_, ty)| Target::Cpp.ty(*ty))
        .collect::<Vec<_>>()
        .join(", ");
    let ret = Target::Cpp.ty(f.ret);
    // Only deduced exact scalar wrappers are public. There is deliberately
    // no ordinary public typed overload for a braced list or conversion
    // to select when argument deduction fails. The implementation is
    // named in a separate detail namespace and not a public ABI.
    format!("template<class... Args, std::enable_if_t<std::is_same_v<std::tuple<std::decay_t<Args>...>, std::tuple<{params}>>, int> = 0> inline {ret} {name}(Args&&... args) {{ return detail::{name}(static_cast<Args&&>(args)...); }}\ntemplate<class... Args, std::enable_if_t<!std::is_same_v<std::tuple<std::decay_t<Args>...>, std::tuple<{params}>>, int> = 0> {ret} {name}(Args&&...) = delete;")
}

// Java primitive implementation keeps i64 and Bool exact. Public boxed
// Long/Boolean wrappers permit exact primitive boxing but no widening int
// to long or coercion from Number, and reject null at their boundary.
const JAVA_HELPERS: &str = r#"// DUR Genesis typed Java export: checked long i64 and boolean.
public final class DurProgram {
    private DurProgram() {}
    public enum TrapKind { overflow, division_by_zero, invalid_shift }
    public static final class DurTrap extends ArithmeticException {
        private static final long serialVersionUID = 1L;
        public final TrapKind kind;
        public DurTrap(TrapKind kind) {
            super("DUR: arithmetic trap");
            this.kind = kind;
        }
    }
    private static DurTrap durOverflow() { return new DurTrap(TrapKind.overflow); }
    private static long dur_add(long a,long b) {
        try { return Math.addExact(a,b); }
        catch (ArithmeticException e) { throw durOverflow(); }
    }
    private static long dur_sub(long a,long b) {
        try { return Math.subtractExact(a,b); }
        catch (ArithmeticException e) { throw durOverflow(); }
    }
    private static long dur_mul(long a,long b) {
        try { return Math.multiplyExact(a,b); }
        catch (ArithmeticException e) { throw durOverflow(); }
    }
    private static long dur_neg(long a) {
        try { return Math.negateExact(a); }
        catch (ArithmeticException e) { throw durOverflow(); }
    }
    private static void dur_divcheck(long a,long b) {
        if (b==0L) throw new DurTrap(TrapKind.division_by_zero);
        if (a==Long.MIN_VALUE && b==-1L) throw durOverflow();
    }
    private static long dur_div(long a,long b) { dur_divcheck(a,b); return a/b; }
    private static long dur_rem(long a,long b) { dur_divcheck(a,b); return a%b; }
    private static int dur_shiftcount(long b) {
        if (b<0L || b>63L) throw new DurTrap(TrapKind.invalid_shift);
        return (int)b;
    }
    private static long dur_shl(long a,long b) {
        final int n=dur_shiftcount(b);
        final long shifted=a<<n;
        if ((shifted>>n)!=a) throw durOverflow();
        return shifted;
    }
    private static long dur_shr(long a,long b) { return a>>dur_shiftcount(b); }
"#;
const JAVA_ENTRY: &str = r#"
    public static void main(String[] args) {
        try {
            System.out.println(dur_fn_main());
        } catch (DurTrap trap) {
            System.err.println("DUR: arithmetic trap");
            System.exit(1);
        }
    }
}
"#;
fn java_wrapper(f: &super::genesis_typed::Function) -> String {
    let name = ident("dur_fn_", &f.name);
    let imp = ident("dur_impl_", &f.name);
    let ret = Target::Java.ty(f.ret);
    let mut args = Vec::new();
    let mut checked = Vec::new();
    for (p, ty) in &f.params {
        let p = ident("dur_arg_", p);
        let (boxed, accessor) = match ty {
            ScalarType::Int => ("Long", "longValue"),
            ScalarType::Bool => ("Boolean", "booleanValue"),
        };
        args.push(format!("{boxed} {p}"));
        checked.push(format!(
            "java.util.Objects.requireNonNull({p}, \"DUR: null scalar argument\").{accessor}()"
        ));
    }
    format!(
        "    public static {ret} {name}({}) {{ return {imp}({}); }}",
        args.join(", "),
        checked.join(", ")
    )
}

// Zig 0.14 checked operations and exact generic-wrapper call boundary.
// All private scalar helpers and generated functions use explicit error unions.
const ZIG_HELPERS: &str = r#"// DUR Genesis typed Zig export: checked i64 and bool.
const std = @import("std");
pub const DurError = error{ Overflow, DivisionByZero, InvalidShift };
fn dur_add(a:i64,b:i64) DurError!i64 {
    const r=@addWithOverflow(a,b); if(r[1]!=0) return error.Overflow; return r[0];
}
fn dur_sub(a:i64,b:i64) DurError!i64 {
    const r=@subWithOverflow(a,b); if(r[1]!=0) return error.Overflow; return r[0];
}
fn dur_mul(a:i64,b:i64) DurError!i64 {
    const r=@mulWithOverflow(a,b); if(r[1]!=0) return error.Overflow; return r[0];
}
fn dur_neg(a:i64) DurError!i64 { return dur_sub(0,a); }
fn dur_divcheck(a:i64,b:i64) DurError!void {
    if(b==0) return error.DivisionByZero;
    if(a==std.math.minInt(i64) and b==-1) return error.Overflow;
}
fn dur_div(a:i64,b:i64) DurError!i64 { try dur_divcheck(a,b); return @divTrunc(a,b); }
fn dur_rem(a:i64,b:i64) DurError!i64 { try dur_divcheck(a,b); return @rem(a,b); }
fn dur_shiftcount(b:i64) DurError!u6 {
    if(b<0 or b>63) return error.InvalidShift;
    return @intCast(b);
}
fn dur_shl(a:i64,b:i64) DurError!i64 {
    const n=try dur_shiftcount(b);
    const wide=@as(i128,a)<<n;
    if(wide<std.math.minInt(i64) or wide>std.math.maxInt(i64)) return error.Overflow;
    return @intCast(wide);
}
fn dur_shr(a:i64,b:i64) DurError!i64 { return a>>(try dur_shiftcount(b)); }
"#;
const ZIG_ENTRY: &str = r#"
pub fn main() void {
    const result = dur_fn_main() catch {
        std.io.getStdErr().writer().writeAll("DUR: arithmetic trap\n") catch {};
        std.process.exit(1);
    };
    std.io.getStdOut().writer().print("{d}\n", .{result}) catch {
        std.process.exit(2);
    };
}
"#;
fn zig_wrapper(f: &super::genesis_typed::Function) -> String {
    let name = ident("dur_fn_", &f.name);
    let imp = ident("dur_impl_", &f.name);
    let ret = Target::Zig.ty(f.ret);
    let mut args = Vec::new();
    let mut values = Vec::new();
    let mut checks = String::new();
    for (p, ty) in &f.params {
        let p = ident("dur_arg_", p);
        let t = Target::Zig.ty(*ty);
        args.push(format!("{p}: anytype"));
        writeln!(checks,"    comptime {{ if (@TypeOf({p}) != {t}) @compileError(\"DUR: exact {t} required\"); }}").unwrap();
        values.push(p);
    }
    format!(
        "pub fn {name}({}) DurError!{ret} {{\n{checks}    return {imp}({});\n}}",
        args.join(", "),
        values.join(", ")
    )
}

// Kotlin/JVM scalar API uses exact typed Long and Boolean. Contextually
// typed integer literals are admitted by Kotlin itself, never narrowing.
const KOTLIN_HELPERS: &str = r#"// DUR Genesis typed Kotlin/JVM export: checked Long and Boolean.
@file:Suppress("UNUSED_PARAMETER", "UNUSED_VARIABLE")

object DurProgram {
    enum class TrapKind { overflow, division_by_zero, invalid_shift }
    class DurTrap(val kind: TrapKind) : ArithmeticException("DUR: arithmetic trap")
    private fun durOverflow(): Nothing = throw DurTrap(TrapKind.overflow)
    private fun dur_add(a:Long,b:Long):Long {
        return try { Math.addExact(a,b) } catch (_:ArithmeticException) { durOverflow() }
    }
    private fun dur_sub(a:Long,b:Long):Long {
        return try { Math.subtractExact(a,b) } catch (_:ArithmeticException) { durOverflow() }
    }
    private fun dur_mul(a:Long,b:Long):Long {
        return try { Math.multiplyExact(a,b) } catch (_:ArithmeticException) { durOverflow() }
    }
    private fun dur_neg(a:Long):Long {
        return try { Math.negateExact(a) } catch (_:ArithmeticException) { durOverflow() }
    }
    private fun dur_divcheck(a:Long,b:Long) {
        if(b==0L) throw DurTrap(TrapKind.division_by_zero)
        if(a==Long.MIN_VALUE && b==-1L) durOverflow()
    }
    private fun dur_div(a:Long,b:Long):Long { dur_divcheck(a,b); return a/b }
    private fun dur_rem(a:Long,b:Long):Long { dur_divcheck(a,b); return a%b }
    private fun dur_shiftcount(b:Long):Int {
        if(b<0L || b>63L) throw DurTrap(TrapKind.invalid_shift)
        return b.toInt()
    }
    private fun dur_shl(a:Long,b:Long):Long {
        val n=dur_shiftcount(b)
        val shifted=a shl n
        if((shifted shr n)!=a) durOverflow()
        return shifted
    }
    private fun dur_shr(a:Long,b:Long):Long = a shr dur_shiftcount(b)
"#;
const KOTLIN_ENTRY: &str = r#"
    @JvmStatic fun main(args:Array<String>) {
        try {
            println(dur_fn_main())
        } catch (_:DurTrap) {
            System.err.println("DUR: arithmetic trap")
            kotlin.system.exitProcess(1)
        }
    }
}
"#;

// C# .NET checked export. Public object arguments are validated exactly, never coerced.
const CSHARP_HELPERS: &str = r#"// DUR Genesis typed C# export: checked long and bool.
#nullable enable
using System;
using System.Globalization;
public static class DurProgram {
    public enum DurError { Overflow, DivisionByZero, InvalidShift }
    public sealed class DurTrap : Exception {
        public DurError Kind { get; }
        public DurTrap(DurError kind) : base(kind.ToString()) { Kind = kind; }
    }
    private static long dur_add(long a,long b) { try { return checked(a+b); } catch(OverflowException) { throw new DurTrap(DurError.Overflow); } }
    private static long dur_sub(long a,long b) { try { return checked(a-b); } catch(OverflowException) { throw new DurTrap(DurError.Overflow); } }
    private static long dur_mul(long a,long b) { try { return checked(a*b); } catch(OverflowException) { throw new DurTrap(DurError.Overflow); } }
    private static long dur_neg(long a) { return dur_sub(0,a); }
    private static void dur_divcheck(long a,long b) {
        if(b==0) throw new DurTrap(DurError.DivisionByZero);
        if(a==long.MinValue && b==-1) throw new DurTrap(DurError.Overflow);
    }
    private static long dur_div(long a,long b) { dur_divcheck(a,b); return a/b; }
    private static long dur_rem(long a,long b) { dur_divcheck(a,b); return a%b; }
    private static int dur_shiftcount(long b) { if(b<0 || b>63) throw new DurTrap(DurError.InvalidShift); return (int)b; }
    private static long dur_shl(long a,long b) {
        int n=dur_shiftcount(b); long v=unchecked(a<<n);
        if((v>>n)!=a) throw new DurTrap(DurError.Overflow); return v;
    }
    private static long dur_shr(long a,long b) { return a>>dur_shiftcount(b); }
    private static long dur_i64(object? v) { return v is long n ? n : throw new ArgumentException("DUR: exact long required"); }
    private static bool dur_bool(object? v) { return v is bool n ? n : throw new ArgumentException("DUR: exact bool required"); }
"#;
const CSHARP_ENTRY: &str = r#"
    public static int Main(string[] args) {
        try { Console.WriteLine(dur_fn_main().ToString(CultureInfo.InvariantCulture)); return 0; }
        catch(DurTrap) { Console.Error.WriteLine("DUR: arithmetic trap"); return 1; }
    }
}
"#;
fn csharp_wrapper(f: &super::genesis_typed::Function) -> String {
    let name=ident("dur_fn_", &f.name);
    let imp=ident("dur_impl_", &f.name);
    let ret=Target::Csharp.ty(f.ret);
    let mut args=Vec::new(); let mut checked=Vec::new();
    for (p,ty) in &f.params {
        let p=ident("dur_arg_",p);
        args.push(format!("object? {p}"));
        let check=match ty { ScalarType::Int=>"dur_i64",ScalarType::Bool=>"dur_bool" };
        checked.push(format!("{check}({p})"));
    }
    format!("    public static {ret} {name}({}) {{ return {imp}({}); }}",args.join(", "),checked.join(", "))
}

// Swift typed boundary and explicit checked signed scalar operations.
const SWIFT_HELPERS: &str = r#"// DUR Genesis typed Swift export: checked Int64 and Bool.
#if canImport(Glibc)
import Glibc
#elseif canImport(Darwin)
import Darwin
#else
#error("DUR Swift standalone requires Glibc or Darwin")
#endif
public enum DurTrap: String, Error {
    case overflow, division_by_zero, invalid_shift
}
private func dur_add(_ a:Int64,_ b:Int64) throws -> Int64 {
    let (v,overflow)=a.addingReportingOverflow(b); if overflow { throw DurTrap.overflow }; return v
}
private func dur_sub(_ a:Int64,_ b:Int64) throws -> Int64 {
    let (v,overflow)=a.subtractingReportingOverflow(b); if overflow { throw DurTrap.overflow }; return v
}
private func dur_mul(_ a:Int64,_ b:Int64) throws -> Int64 {
    let (v,overflow)=a.multipliedReportingOverflow(by:b); if overflow { throw DurTrap.overflow }; return v
}
private func dur_neg(_ a:Int64) throws -> Int64 { return try dur_sub(0,a) }
private func dur_divcheck(_ a:Int64,_ b:Int64) throws {
    if b == 0 { throw DurTrap.division_by_zero }
    if a == Int64.min && b == -1 { throw DurTrap.overflow }
}
private func dur_div(_ a:Int64,_ b:Int64) throws -> Int64 { try dur_divcheck(a,b); return a/b }
private func dur_rem(_ a:Int64,_ b:Int64) throws -> Int64 { try dur_divcheck(a,b); return a%b }
private func dur_shiftcount(_ b:Int64) throws -> Int {
    if b < 0 || b > 63 { throw DurTrap.invalid_shift }; return Int(b)
}
private func dur_shl(_ a:Int64,_ b:Int64) throws -> Int64 {
    let n=try dur_shiftcount(b), v=a<<n
    if (v>>n) != a { throw DurTrap.overflow }; return v
}
private func dur_shr(_ a:Int64,_ b:Int64) throws -> Int64 { return a >> (try dur_shiftcount(b)) }
"#;
const SWIFT_ENTRY: &str = r#"
#if !DUR_LIBRARY
@main struct DurEntry {
    static func main() {
        do { print(try dur_fn_main()) }
        catch is DurTrap {
            let message=Array("DUR: arithmetic trap\n".utf8)
            _=message.withUnsafeBytes { write(2,$0.baseAddress,$0.count) }
            exit(1)
        } catch {
            let message=Array("DUR: unexpected error\n".utf8)
            _=message.withUnsafeBytes { write(2,$0.baseAddress,$0.count) }
            exit(2)
        }
    }
}
#endif
"#;

pub fn emit(module: &Module, target: &str) -> Result<String, String> {
    if matches!(target, "wat" | "webassembly") {
        return super::genesis_typed_wat::emit(module);
    }
    Ok(render(module,target,false)?.text)
}
struct Rendered {
    text: String,
    prelude_end: usize,
    entry_start: usize,
    functions: Vec<(String, std::ops::Range<usize>)>,
}
/// Exact segments from the same validated scalar emitter, not a parser for
/// foreign source. Project layout adds its own header/module glue only.
pub(super) struct ProjectParts {
    pub prelude: String,
    pub functions: Vec<(String,String)>,
    pub entry: String,
}
pub(super) fn project_parts(module:&Module,target:&str)->Result<ProjectParts,String>{
    if !matches!(target,"c"|"rust"|"go"|"python"|"javascript"|"typescript"|"cpp"|"kotlin"){return Err("Typed Morph project: only C11, Rust, Go, Python, JavaScript, TypeScript C++17 and Kotlin supported".into());}
    let rendered=render(module,target,target=="python")?;
    if target == "cpp" {
        // Keep runtime helpers inline, but detail implementations are now
        // real separate translation-unit definitions with external linkage.
        let mut prelude = CPP_HELPERS.to_owned();
        prelude.push_str("namespace detail {\n");
        for f in &module.functions {
            let declaration = Target::Cpp.signature(f);
            let signature = declaration.strip_prefix("inline ")
                .ok_or("Typed Morph project: invalid C++ declaration boundary")?;
            writeln!(prelude, "{signature};").unwrap();
        }
        prelude.push_str("} // namespace detail\n");
        for f in &module.functions {
            writeln!(prelude, "{}", cpp_strict_overloads(f)).unwrap();
        }
        prelude.push_str("} // namespace dur_genesis\n");
        let entry = CPP_ENTRY.strip_prefix("\n} // namespace dur_genesis\n")
            .ok_or("Typed Morph project: invalid C++ entry boundary")?.to_owned();
        let mut functions = Vec::new();
        for (name, range) in rendered.functions {
            let body = rendered.text[range].strip_prefix("\ninline ")
                .ok_or("Typed Morph project: invalid C++ implementation boundary")?;
            functions.push((name, format!("\n{body}")));
        }
        return Ok(ProjectParts { prelude, functions, entry });
    }
    Ok(ProjectParts {
        prelude:rendered.text[..rendered.prelude_end].to_owned(),
        entry:rendered.text[rendered.entry_start..].to_owned(),
        functions:rendered.functions.into_iter().map(|(name,range)|(name,rendered.text[range].to_owned())).collect(),
    })
}
pub(super) fn python_project_symbol(name:&str)->String { ident("dur_fn_",name) }
/// Preserve the public Kotlin scalar API while implementations live in their
/// separately editable declaration-unit objects.
pub(super) fn kotlin_project_wrapper(f: &super::genesis_typed::Function, unit: &str) -> String {
    let signature = Target::Kotlin.signature(f);
    let name = ident("dur_fn_", &f.name);
    let args = f.params.iter().map(|(p,_)| ident("dur_arg_", p)).collect::<Vec<_>>().join(", ");
    format!("    {signature} = {unit}.{name}({args})\n")
}

fn render(module:&Module,target:&str,project_python:bool)->Result<Rendered,String>{
    module.validate()?;
    let t = match target {
        "c" => Target::C,
        "rust" => Target::Rust,
        "python" => Target::Python,
        "go" => Target::Go,
        "javascript" | "js" => Target::Javascript,
        "cpp" | "c++" => Target::Cpp,
        "typescript" | "ts" => Target::Typescript,
        "java" => Target::Java,
        "zig" => Target::Zig,
        "kotlin" => Target::Kotlin,
        "csharp" | "cs" => Target::Csharp,
        "swift" => Target::Swift,
        _ => return Err(format!("Typed Morph: unsupported target {target:?}")),
    };
    let mut out = match t {
        Target::C => C_HELPERS.to_owned(),
        Target::Rust => RUST_HELPERS.to_owned(),
        Target::Python => PY_HELPERS.to_owned(),
        Target::Go => format!("{GO_HELPERS}{GO_TAKE}"),
        Target::Javascript => JS_HELPERS.to_owned(),
        Target::Cpp => CPP_HELPERS.to_owned(),
        Target::Typescript => TS_HELPERS.to_owned(),
        Target::Java => JAVA_HELPERS.to_owned(),
        Target::Zig => ZIG_HELPERS.to_owned(),
        Target::Kotlin => KOTLIN_HELPERS.to_owned(),
        Target::Csharp => CSHARP_HELPERS.to_owned(),
        Target::Swift => SWIFT_HELPERS.to_owned(),
    };
    if t == Target::Cpp {
        out.push_str("namespace detail {\n");
    }
    if matches!(t, Target::C | Target::Cpp) {
        for f in &module.functions {
            writeln!(out, "{};", t.signature(f)).unwrap();
        }
    }
    let prelude_end=out.len();
    let mut function_ranges=Vec::new();
    for f in &module.functions {
        let function_start=out.len();
        let signature = t.signature(f);
        writeln!(
            out,
            "\n{}{signature}{}",
            if matches!(t, Target::Java | Target::Kotlin | Target::Csharp) {
                "    "
            } else {
                ""
            },
            if t == Target::Python { ":" } else { " {" }
        )
        .unwrap();
        // A function-local import avoids circular import initialization even
        // when a consumer imports a generated declaration unit directly.
        if project_python && f.ops.iter().any(|op| matches!(op,Op::Call(_))) {
            out.push_str("    import dur_project_link as dur_link\n");
        }
        let mut stack = Vec::<(String, ScalarType)>::new();
        let mut locals = std::collections::BTreeMap::<usize, ScalarType>::new();
        let mut layout = BranchLayout::default();
        if matches!(t, Target::Javascript | Target::Typescript) {
            writeln!(out,"    if (arguments.length !== {}) throw new TypeError('DUR: wrong argument count');",f.params.len()).unwrap();
        }
        for (arg_index, (p, ty)) in f.params.iter().enumerate() {
            let p = ident("dur_arg_", p);
            match t {
                Target::C | Target::Cpp => writeln!(out, "    (void){p};").unwrap(),
                Target::Python => writeln!(
                    out,
                    "    {}({p})",
                    if *ty == ScalarType::Int {
                        "dur_checked"
                    } else {
                        "dur_bool"
                    }
                )
                .unwrap(),
                Target::Javascript | Target::Typescript => writeln!(
                    out,
                    "    {}({p});",
                    if *ty == ScalarType::Int {
                        "durIntArg"
                    } else {
                        "durBoolArg"
                    }
                )
                .unwrap(),
                Target::Zig
                    if !f
                        .ops
                        .iter()
                        .any(|op| matches!(op,Op::Arg(i) if *i==arg_index)) =>
                {
                    writeln!(out, "    _ = {p};").unwrap()
                }
                _ => {}
            }
        }
        for (i, op) in f.ops.iter().enumerate() {
            layout.advance(i, |depth, is_else| {
                boundary(
                    t,
                    &mut out,
                    depth + usize::from(matches!(t, Target::Java | Target::Kotlin | Target::Csharp)),
                    is_else,
                )
            });
            let indent = "    ".repeat(
                1 + layout.depth() + usize::from(matches!(t, Target::Java | Target::Kotlin | Target::Csharp)),
            );
            let bad = || format!("Typed Morph: {} op {i}: invalid operand stack", f.name);
            let mut materialize = true;
            let (expr, ty) = match op {
                Op::Arg(idx) => {
                    let (p, ty) = f.params.get(*idx).ok_or_else(bad)?;
                    materialize = false;
                    (ident("dur_arg_", p), *ty)
                }
                Op::Const(n) => {
                    materialize = false;
                    (t.literal(*n), ScalarType::Int)
                }
                Op::Bool(b) => {
                    materialize = false;
                    (t.boolean(*b).into(), ScalarType::Bool)
                }
                Op::Local(idx) => {
                    materialize = false;
                    (
                        format!("dur_local_{idx}"),
                        *locals.get(idx).ok_or_else(bad)?,
                    )
                }
                Op::Bind(idx) => {
                    let (v, ty) = stack.pop().ok_or_else(bad)?;
                    locals.insert(*idx, ty);
                    if t == Target::Zig
                        && !f.ops.iter().any(|op| matches!(op,Op::Local(i) if i==idx))
                    {
                        writeln!(out, "{indent}_ = {v};").unwrap();
                    } else {
                        writeln!(
                            out,
                            "{indent}{}",
                            t.decl(&format!("dur_local_{idx}"), ty, &v)
                        )
                        .unwrap();
                    }
                    continue;
                }
                Op::Call(idx) => {
                    let callee = module.functions.get(*idx).ok_or_else(bad)?;
                    let base = stack
                        .len()
                        .checked_sub(callee.params.len())
                        .ok_or_else(bad)?;
                    let args = stack
                        .split_off(base)
                        .into_iter()
                        .map(|(v, _)| v)
                        .collect::<Vec<_>>()
                        .join(", ");
                    (
                        format!(
                            "{}{}{}({args})",
                            if matches!(t,Target::Zig|Target::Swift) { "try " } else { "" },
                            if project_python { "dur_link." } else { "" },
                            ident(
                                if matches!(t, Target::Java | Target::Zig | Target::Csharp) {
                                    "dur_impl_"
                                } else {
                                    "dur_fn_"
                                },
                                &callee.name
                            )
                        ),
                        callee.ret,
                    )
                }
                Op::BranchFalse(idx) => {
                    let (v, _) = stack.pop().ok_or_else(bad)?;
                    writeln!(
                        out,
                        "{indent}{}",
                        match t {
                            Target::C
                            | Target::Javascript
                            | Target::Cpp
                            | Target::Typescript
                            | Target::Java
                            | Target::Zig
                            | Target::Kotlin
                            | Target::Csharp => format!("if ({v}) {{"),
                            Target::Python => format!("if {v}:"),
                            _ => format!("if {v} {{"),
                        }
                    )
                    .unwrap();
                    layout.enter(*idx, f.ops.len());
                    continue;
                }
                Op::Ret => {
                    let (v, _) = stack.pop().ok_or_else(bad)?;
                    writeln!(
                        out,
                        "{indent}return {v}{}",
                        if matches!(
                            t,
                            Target::C
                                | Target::Rust
                                | Target::Javascript
                                | Target::Cpp
                                | Target::Typescript
                                | Target::Java
                                | Target::Zig
                                | Target::Csharp
                        ) {
                            ";"
                        } else {
                            ""
                        }
                    )
                    .unwrap();
                    continue;
                }
                Op::Not => {
                    let (v, _) = stack.pop().ok_or_else(bad)?;
                    (
                        format!("{}({v})", if t == Target::Python { "not " } else { "!" }),
                        ScalarType::Bool,
                    )
                }
                Op::BitNot => {
                    let (v, _) = stack.pop().ok_or_else(bad)?;
                    (
                        match t {
                            Target::Kotlin => format!("({v}).inv()"),
                            Target::C => format!("dur_from_bits(~(uint64_t)({v}))"),
                            Target::Cpp => format!("dur_from_bits(~static_cast<U64>({v}))"),
                            Target::Rust => format!("!({v})"),
                            Target::Go => format!("^({v})"),
                            Target::Python
                            | Target::Javascript
                            | Target::Typescript
                            | Target::Java
                            | Target::Zig
                            | Target::Csharp
                            | Target::Swift => {
                                format!("~({v})")
                            }
                        },
                        ScalarType::Int,
                    )
                }
                Op::Neg => {
                    let (v, _) = stack.pop().ok_or_else(bad)?;
                    (arith(t, "neg", &v, None), ScalarType::Int)
                }
                Op::Add | Op::Sub | Op::Mul | Op::Div | Op::Rem | Op::Shl | Op::Shr => {
                    let (b, _) = stack.pop().ok_or_else(bad)?;
                    let (a, _) = stack.pop().ok_or_else(bad)?;
                    let name = match op {
                        Op::Add => "add",
                        Op::Sub => "sub",
                        Op::Mul => "mul",
                        Op::Div => "div",
                        Op::Rem => "rem",
                        Op::Shl => "shl",
                        Op::Shr => "shr",
                        _ => unreachable!(),
                    };
                    (arith(t, name, &a, Some(&b)), ScalarType::Int)
                }
                Op::BitAnd
                | Op::BitOr
                | Op::BitXor
                | Op::Eq
                | Op::Ne
                | Op::Lt
                | Op::Le
                | Op::Gt
                | Op::Ge => {
                    let (b, _) = stack.pop().ok_or_else(bad)?;
                    let (a, _) = stack.pop().ok_or_else(bad)?;
                    let sym = match op {
                        Op::BitAnd => "&",
                        Op::BitOr => "|",
                        Op::BitXor => "^",
                        Op::Eq if matches!(t, Target::Javascript | Target::Typescript) => "===",
                        Op::Ne if matches!(t, Target::Javascript | Target::Typescript) => "!==",
                        Op::Eq => "==",
                        Op::Ne => "!=",
                        Op::Lt => "<",
                        Op::Le => "<=",
                        Op::Gt => ">",
                        Op::Ge => ">=",
                        _ => unreachable!(),
                    };
                    let bit = matches!(op, Op::BitAnd | Op::BitOr | Op::BitXor);
                    (
                        if bit && t == Target::C {
                            format!("dur_from_bits((uint64_t)({a}) {sym} (uint64_t)({b}))")
                        } else if bit && t == Target::Cpp {
                            format!(
                                "dur_from_bits(static_cast<U64>({a}) {sym} static_cast<U64>({b}))"
                            )
                        } else if bit && t == Target::Kotlin {
                            let method = match op {
                                Op::BitAnd => "and",
                                Op::BitOr => "or",
                                Op::BitXor => "xor",
                                _ => unreachable!(),
                            };
                            format!("({a}).{method}({b})")
                        } else {
                            format!("({a}) {sym} ({b})")
                        },
                        if bit {
                            ScalarType::Int
                        } else {
                            ScalarType::Bool
                        },
                    )
                }
            };
            if materialize {
                let n = format!("t{i}");
                writeln!(out, "{indent}{}", t.decl(&n, ty, &expr)).unwrap();
                stack.push((n, ty));
            } else {
                stack.push((expr, ty));
            }
        }
        layout.advance(f.ops.len(), |depth, is_else| {
            boundary(
                t,
                &mut out,
                depth + usize::from(matches!(t, Target::Java | Target::Kotlin | Target::Csharp)),
                is_else,
            )
        });
        if t != Target::Python {
            out.push_str(if matches!(t, Target::Java | Target::Kotlin | Target::Csharp) {
                "    }\n"
            } else {
                "}\n"
            });
        }
        function_ranges.push((f.name.clone(),function_start..out.len()));
    }
    let entry_start=out.len();
    if t == Target::Cpp {
        out.push_str("} // namespace detail\n");
        for f in &module.functions {
            writeln!(out, "{}", cpp_strict_overloads(f)).unwrap();
        }
    }
    if t == Target::Java {
        for f in &module.functions {
            writeln!(out, "{}", java_wrapper(f)).unwrap();
        }
    }
    if t == Target::Csharp {
        for f in &module.functions { writeln!(out,"{}",csharp_wrapper(f)).unwrap(); }
    }
    if t == Target::Zig {
        for f in &module.functions {
            writeln!(out, "{}", zig_wrapper(f)).unwrap();
        }
    }
    out.push_str(match t {
        Target::C=>"\nint main(void) { int64_t v=dur_fn_main(); printf(\"%\" PRId64 \"\\n\",v); return 0; }\n",
        Target::Rust=>"\nfn main() { println!(\"{}\", dur_fn_main()); }\n",
        Target::Go=>"\nfunc main() { fmt.Println(dur_fn_main()) }\n",
        Target::Python=>"\nif __name__ == '__main__':\n    import sys\n    try:\n        print(dur_fn_main())\n    except DurTrap:\n        print('DUR: arithmetic trap', file=sys.stderr)\n        sys.exit(1)\n",
        Target::Javascript=>JS_ENTRY,
        Target::Cpp=>CPP_ENTRY,
        Target::Typescript=>"",
        Target::Java=>JAVA_ENTRY,
        Target::Zig=>ZIG_ENTRY,
        Target::Kotlin=>KOTLIN_ENTRY,
        Target::Csharp=>CSHARP_ENTRY,
        Target::Swift=>SWIFT_ENTRY,
    });
    Ok(Rendered{text:out,prelude_end,entry_start,functions:function_ranges})
}
fn boundary(t: Target, out: &mut String, depth: usize, is_else: bool) {
    let pad = "    ".repeat(1 + depth);
    if t == Target::Python {
        if is_else {
            writeln!(out, "{pad}else:").unwrap();
        }
    } else {
        writeln!(out, "{pad}{}", if is_else { "} else {" } else { "}" }).unwrap();
    }
}
fn arith(t: Target, name: &str, a: &str, b: Option<&str>) -> String {
    let args = b.map_or_else(|| a.to_owned(), |b| format!("{a}, {b}"));
    match t {
        Target::C => format!("dur_take(dur_{name}({args}))"),
        Target::Cpp | Target::Java | Target::Kotlin | Target::Csharp => format!("dur_{name}({args})"),
        Target::Zig | Target::Swift => format!("try dur_{name}({args})"),
        Target::Go => {
            let mut chars = name.chars();
            let cap = chars.next().unwrap().to_ascii_uppercase();
            format!("durTake(dur{cap}{}({args}))", chars.as_str())
        }
        Target::Rust => {
            if matches!(name, "shl" | "shr") {
                format!("dur_take(dur_{name}({args}))")
            } else {
                format!("dur_take(({a}).checked_{name}({}))", b.unwrap_or(""))
            }
        }
        Target::Javascript | Target::Typescript => match name {
            "neg" => format!("durChecked(-({a}))"),
            "add" | "sub" | "mul" => {
                let sym = match name {
                    "add" => "+",
                    "sub" => "-",
                    _ => "*",
                };
                format!("durChecked(({a}) {sym} ({}))", b.unwrap())
            }
            "div" => format!("durDiv({args})"),
            "rem" => format!("durRem({args})"),
            "shl" => format!("durShl({args})"),
            "shr" => format!("durShr({args})"),
            _ => unreachable!("typed arithmetic name"),
        },
        Target::Python => match name {
            "neg" => format!("dur_checked(-({a}))"),
            "add" | "sub" | "mul" => {
                let sym = match name {
                    "add" => "+",
                    "sub" => "-",
                    _ => "*",
                };
                format!("dur_checked(({a}) {sym} ({}))", b.unwrap())
            }
            _ => format!("dur_{name}({args})"),
        },
    }
}
