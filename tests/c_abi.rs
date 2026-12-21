#![cfg(any(
    all(target_os = "linux", target_arch = "x86_64", target_env = "gnu"),
    all(target_os = "windows", target_arch = "x86_64", target_env = "msvc"),
    all(
        target_os = "macos",
        any(target_arch = "aarch64", target_arch = "x86_64")
    )
))]

use std::{
    env, fs,
    path::{Path, PathBuf},
    process::{self, Command, Output},
    sync::atomic::{AtomicU64, Ordering},
};

struct Fixture(PathBuf);
impl Fixture {
    fn new() -> Self {
        static NEXT: AtomicU64 = AtomicU64::new(0);
        loop {
            let path = env::temp_dir().join(format!(
                "dur-c-abi-{}-{}",
                process::id(),
                NEXT.fetch_add(1, Ordering::Relaxed)
            ));
            match fs::create_dir(&path) {
                Ok(()) => return Self(path),
                Err(e) if e.kind() == std::io::ErrorKind::AlreadyExists => (),
                Err(e) => panic!("cannot create test directory: {e}"),
            }
        }
    }

    fn put(&self, name: &str, data: &str) -> PathBuf {
        let path = self.0.join(name);
        fs::write(&path, data).unwrap();
        path
    }
}

impl Drop for Fixture {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

fn dur() -> Command {
    Command::new(env!("CARGO_BIN_EXE_dur-next"))
}

fn success(out: Output) -> String {
    assert!(
        out.status.success(),
        "status: {}; stdout: {}; stderr: {}",
        out.status,
        String::from_utf8_lossy(&out.stdout),
        String::from_utf8_lossy(&out.stderr)
    );
    String::from_utf8(out.stdout).unwrap()
}

#[cfg(target_os = "macos")]
fn darwin_arch() -> &'static str {
    if cfg!(target_arch = "aarch64") {
        "arm64"
    } else {
        "x86_64"
    }
}

#[cfg(not(target_os = "windows"))]
fn c_compiler(archive: &Path) -> Command {
    #[cfg(target_os = "macos")]
    {
        let actual = success(
            Command::new("xcrun")
                .args(["lipo", "-archs"])
                .arg(archive)
                .output()
                .expect("Xcode Command Line Tools lipo is required for the ABI integration test"),
        );
        assert_eq!(
            actual.trim(),
            darwin_arch(),
            "archive must be native Mach-O"
        );
        let mut cc = Command::new("xcrun");
        cc.args(["--sdk", "macosx", "clang", "-arch", darwin_arch()]);
        cc
    }
    #[cfg(target_os = "linux")]
    {
        assert!(archive.is_file(), "missing native archive");
        Command::new("cc")
    }
}

fn with_path(prefix: &str, path: &Path) -> std::ffi::OsString {
    let mut option = std::ffi::OsString::from(prefix);
    option.push(path);
    option
}

#[cfg(not(target_os = "windows"))]
fn link_c_caller(lib: &Path, harness: &Path, exe: &Path, stem: &str) {
    let archive = lib.join(format!("lib{stem}.a"));
    let response = lib.join(format!("{stem}.link.rsp"));
    assert!(response.is_file(), "missing native linker response file");
    success(
        c_compiler(&archive)
            .args(["-std=c11", "-Wall", "-Wextra", "-Werror", "-I"])
            .arg(lib)
            .arg(harness)
            .arg(archive)
            .arg(with_path("@", &response))
            .arg("-o")
            .arg(exe)
            .output()
            .expect("C compiler is required for the ABI integration test"),
    );
}

#[cfg(target_os = "windows")]
fn link_c_caller(lib: &Path, harness: &Path, exe: &Path, stem: &str) {
    let archive = lib.join(format!("{stem}.lib"));
    let response = lib.join(format!("{stem}.link.rsp"));
    assert!(
        archive.is_file() && response.is_file(),
        "missing native linker artifacts"
    );
    assert!(!lib.join(format!("lib{stem}.a")).exists());
    let object = lib.join("harness native.obj");
    success(
        Command::new("cl.exe")
            .args([
                "/nologo", "/TC", "/std:c11", "/MD", "/W4", "/WX", "/c", "/I",
            ])
            .arg(lib)
            .arg(harness)
            .arg(with_path("/Fo", &object))
            .output()
            .expect("run the integration test in the x64 MSVC developer prompt"),
    );
    success(
        Command::new("link.exe")
            .current_dir(lib)
            .args(["/NOLOGO", "/MACHINE:X64", "/WX", "/SUBSYSTEM:CONSOLE"])
            .arg(with_path("/OUT:", exe))
            .arg(object)
            .arg(archive)
            .arg(format!("@{stem}.link.rsp"))
            .output()
            .expect("MSVC link.exe is required for the ABI integration test"),
    );
}

const EXAMPLE: &str = r#"
int combine(int a, int b) {
    mut int sum = 0;
    mut int i = a;
    while (i > b) {
        i -= 1;
        if (i == 9) { continue; }
        sum += i;
        if (sum > 600) { break; }
    }
    return sum + quotient(-12, b);
}

int quotient(int a, int b) { return a / b; }
int checked_neg(int a) { return -a; }
int checked_add(int a) { return a + 1; }
int checked_shl(int a, int n) { return a << n; }
int checked_shr(int a, int n) { return a >> n; }
int bit_mix(int a, int b) { return (a & ~b) | (a ^ b); }
int compound_bits(int a, int n) {
    mut int value=a;
    value <<= n;
    value >>= 1;
    value |= 2;
    value ^= 1;
    value &= 42;
    return value;
}
int wrap_mix(int a,int b){
    return wrapping_add(wrapping_mul(a, b), wrapping_sub(-9223372036854775808, -9223372036854775808));
}
int loop_value(int x) {loop {return x;}}
int loop_fuel(){loop {}}
int with_calls(int x) { return quotient(checked_add(x), checked_neg(-1)); }
int ordered8(int a, bool b, int c, int d, int e, int f, int g, int h) {
    mut int value = a*10000000 + c*100000 + d*10000 + e*1000 + f*100 + g*10 + h;
    if (b) { value += 1000000; }
    return value;
}
int bool_mask(bool a, bool b, bool c, bool d, bool e, bool f, bool g, bool h) {
    mut int mask = 0;
    if (a) { mask += 1; }
    if (b) { mask += 2; }
    if (c) { mask += 4; }
    if (d) { mask += 8; }
    if (e) { mask += 16; }
    if (f) { mask += 32; }
    if (g) { mask += 64; }
    if (h) { mask += 128; }
    return mask;
}
bool or_guard(bool valid, int x) { return valid && (quotient(2, x) > 0); }

int busy(int x) {
    mut int i = 0;
    while (i < x) { i += 1; }
    return i;
}

int main() { return combine(14, 3); }
"#;

const HARNESS: &str = r#"
#include "dur_abi_v1_demo.h"
#include <assert.h>
#include <inttypes.h>
#include <stddef.h>
#include <stdio.h>
_Static_assert(sizeof(dur_abi_v1_result) == 16, "ABI result size");
_Static_assert(_Alignof(dur_abi_v1_result) == 8, "ABI result alignment");
_Static_assert(offsetof(dur_abi_v1_result, value) == 0, "ABI value offset");
_Static_assert(offsetof(dur_abi_v1_result, status) == 8, "ABI status offset");
int main(void) {
    dur_abi_v1_result normal = dur_abi_v1_demo_combine(14, 3);
    assert(normal.status == DUR_ABI_V1_OK);
    printf("%" PRId64 "\n", normal.value);
    dur_abi_v1_result r = dur_abi_v1_demo_quotient(42, 0);
    assert(r.status == DUR_ABI_V1_ARITHMETIC && r.value == 0);
    r = dur_abi_v1_demo_quotient(INT64_MIN, -1);
    assert(r.status == DUR_ABI_V1_ARITHMETIC && r.value == 0);
    r = dur_abi_v1_demo_checked_neg(INT64_MIN);
    assert(r.status == DUR_ABI_V1_ARITHMETIC && r.value == 0);
    r = dur_abi_v1_demo_checked_add(INT64_MAX);
    assert(r.status == DUR_ABI_V1_ARITHMETIC && r.value == 0);
    r = dur_abi_v1_demo_checked_shl(-1, 63);
    assert(r.status == DUR_ABI_V1_OK && r.value == INT64_MIN);
    r = dur_abi_v1_demo_checked_shl(1, 63);
    assert(r.status == DUR_ABI_V1_ARITHMETIC && r.value == 0);
    r = dur_abi_v1_demo_checked_shr(-3, 1);
    assert(r.status == DUR_ABI_V1_OK && r.value == -2);
    r = dur_abi_v1_demo_checked_shr(0, -1);
    assert(r.status == DUR_ABI_V1_ARITHMETIC && r.value == 0);
    r = dur_abi_v1_demo_bit_mix(42, 0);
    assert(r.status == DUR_ABI_V1_OK && r.value == 42);
    r = dur_abi_v1_demo_compound_bits(5, 4);
    assert(r.status == DUR_ABI_V1_OK && r.value == 42);
    r = dur_abi_v1_demo_compound_bits(1, 63);
    assert(r.status == DUR_ABI_V1_ARITHMETIC && r.value == 0);
    r = dur_abi_v1_demo_compound_bits(0, 64);
    assert(r.status == DUR_ABI_V1_ARITHMETIC && r.value == 0);
    r = dur_abi_v1_demo_wrap_mix(21, 2);
    assert(r.status == DUR_ABI_V1_OK && r.value == 42);
    r = dur_abi_v1_demo_wrap_mix(INT64_MAX, 2);
    assert(r.status == DUR_ABI_V1_OK && r.value == -2);
    r = dur_abi_v1_demo_loop_value(42);
    assert(r.status == DUR_ABI_V1_OK && r.value == 42);
    r = dur_abi_v1_demo_loop_fuel();
    assert(r.status == DUR_ABI_V1_FUEL && r.value == 0);
    r = dur_abi_v1_demo_with_calls(41);
    assert(r.status == DUR_ABI_V1_OK && r.value == 42);
    /* Windows x64 places the 16-byte result through a hidden pointer.
     * Ordering exercises arguments that spill past the register window. */
    r = dur_abi_v1_demo_ordered8(-2, 1, 3, 4, 5, 6, 7, 8);
    assert(r.status == DUR_ABI_V1_OK && r.value == -18654322);
    r = dur_abi_v1_demo_ordered8(-2, 255, 3, 4, 5, 6, 7, 8);
    assert(r.status == DUR_ABI_V1_INPUT && r.value == 0);
    /* Check every legal bit pattern and every forbidden byte at every
     * argument position, including positions passed on the stack. */
    uint8_t bits[8];
    for (unsigned mask = 0; mask < 256; ++mask) {
        for (unsigned i = 0; i < 8; ++i) bits[i] = (uint8_t)((mask >> i) & 1U);
        r = dur_abi_v1_demo_bool_mask(bits[0], bits[1], bits[2], bits[3],
                                     bits[4], bits[5], bits[6], bits[7]);
        assert(r.status == DUR_ABI_V1_OK && r.value == (int64_t)mask);
    }
    /* All other arguments remain valid (one) as each slot is probed. */
    for (unsigned i = 0; i < 8; ++i) {
        for (unsigned byte = 2; byte < 256; ++byte) {
            bits[i] = (uint8_t)byte;
            r = dur_abi_v1_demo_bool_mask(bits[0], bits[1], bits[2], bits[3],
                                         bits[4], bits[5], bits[6], bits[7]);
            assert(r.status == DUR_ABI_V1_INPUT && r.value == 0);
        }
        bits[i] = 1;
    }
    r = dur_abi_v1_demo_or_guard(0, 0);
    assert(r.status == DUR_ABI_V1_OK && r.value == 0);
    r = dur_abi_v1_demo_or_guard(1, 0);
    assert(r.status == DUR_ABI_V1_ARITHMETIC && r.value == 0);
    r = dur_abi_v1_demo_or_guard(2, 1);
    assert(r.status == DUR_ABI_V1_INPUT && r.value == 0);
    r = dur_abi_v1_demo_or_guard(1, 1);
    assert(r.status == DUR_ABI_V1_OK && r.value == 1);
    r = dur_abi_v1_demo_busy(2000000);
    assert(r.status == DUR_ABI_V1_FUEL && r.value == 0);
    r = dur_abi_v1_demo_busy(42);
    assert(r.status == DUR_ABI_V1_OK && r.value == 42);
    return 0;
}
"#;

#[test]
#[cfg_attr(
    target_os = "windows",
    ignore = "requires an x64 MSVC developer prompt; run with --include-ignored"
)]
fn c_harness_links_and_matches_native_with_scoped_traps() {
    let dir = Fixture::new();
    let src = dir.put("library input.dur", EXAMPLE);
    let harness = dir.put("harness.c", HARNESS);
    let native = success(dur().arg("run").arg(&src).output().unwrap());
    assert_eq!(native.trim(), "75");
    let mut previous_layout = None;
    for profile in ["debug", "speed", "size"] {
        let lib = dir.0.join(format!("native {profile}"));
        success(
            dur()
                .args(["build-c", "--profile", profile])
                .arg(&src)
                .arg("demo")
                .arg(&lib)
                .output()
                .unwrap(),
        );
        let manifest = fs::read_to_string(lib.join("dur_abi_v1_demo.abi.json")).unwrap();
        assert!(manifest.contains("\"format\":\"dur-c-abi-layout-v1\""));
        assert!(manifest.contains("\"size\":16,\"align\":8,\"value_offset\":0,\"status_offset\":8"));
        assert!(manifest.contains(
            "\"symbol\":\"dur_abi_v1_demo_ordered8\",\"parameters\":[\"int64_t\",\"uint8_t\""
        ));
        assert!(!manifest.contains("dur_abi_v1_demo_main"));
        if cfg!(target_os = "windows") {
            assert!(manifest.contains("\"target\":\"x86_64-pc-windows-msvc\""));
            assert!(manifest.contains("\"archive\":\"dur_abi_v1_demo.lib\""));
        }
        if let Some(previous) = &previous_layout {
            assert_eq!(previous, &manifest, "profiles must not alter declared ABI");
        }
        previous_layout = Some(manifest);
        let exe = dir
            .0
            .join(format!("linked-{profile}{}", env::consts::EXE_SUFFIX));
        link_c_caller(&lib, &harness, &exe, "dur_abi_v1_demo");
        let actual = success(Command::new(exe).output().unwrap());
        assert_eq!(
            actual.lines().collect::<Vec<_>>(),
            native.lines().collect::<Vec<_>>()
        );
    }
}

#[test]
#[cfg_attr(
    target_os = "windows",
    ignore = "requires an x64 MSVC developer prompt; run with --include-ignored"
)]
fn flat_import_exports_and_traps_work_from_a_standalone_c_caller() {
    let dir = Fixture::new();
    fs::create_dir(dir.0.join("lib")).unwrap();
    let imported = dir.put(
        "lib/math.dur",
        "module lib.math; int quotient(int a, int b) { return a / b; }",
    );
    let entry = dir.put(
        "entry.dur",
        "import lib.math; int answer(int n) { return quotient(n, 2); } int main() { return 7; }",
    );
    let lib = dir.0.join("published library");
    success(
        dur()
            .arg("build-c")
            .arg(&entry)
            .arg("project")
            .arg(&lib)
            .output()
            .unwrap(),
    );
    // Moving the published outputs and removing the sources must not break C linkage.
    let moved = dir.0.join("standalone client inputs");
    fs::rename(&lib, &moved).unwrap();
    fs::remove_file(imported).unwrap();
    let missing = dur()
        .arg("build-c")
        .arg(&entry)
        .arg("project")
        .arg(&lib)
        .output()
        .unwrap();
    assert_eq!(missing.status.code(), Some(1), "{missing:?}");
    assert!(missing.stdout.is_empty(), "{missing:?}");
    let missing_path = Path::new("lib").join("math.dur");
    assert!(
        String::from_utf8_lossy(&missing.stderr).contains(missing_path.to_str().unwrap()),
        "{missing:?}"
    );
    assert!(!lib.exists(), "failed build published a partial library");
    fs::remove_file(entry).unwrap();
    let harness = dir.put(
        "caller.c",
        r#"#include "dur_abi_v1_project.h"
#include <stdio.h>
int main(void) {
    dur_abi_v1_result direct = dur_abi_v1_project_quotient(-43, 2);
    dur_abi_v1_result trap = dur_abi_v1_project_quotient(84, 0);
    dur_abi_v1_result via_entry = dur_abi_v1_project_answer(84);
    if (direct.status != DUR_ABI_V1_OK || direct.value != -21 ||
        trap.status != DUR_ABI_V1_ARITHMETIC || trap.value != 0 ||
        via_entry.status != DUR_ABI_V1_OK || via_entry.value != 42) return 1;
    puts("flat imports: OK");
    return 0;
}
"#,
    );
    let exe = dir.0.join(format!("client{}", env::consts::EXE_SUFFIX));
    link_c_caller(&moved, &harness, &exe, "dur_abi_v1_project");
    assert_eq!(
        success(Command::new(exe).output().unwrap()).trim(),
        "flat imports: OK"
    );
}

#[test]
fn a_library_does_not_need_a_cli_entry_and_never_overwrites() {
    let dir = Fixture::new();
    let src = dir.put("lib.dur", "bool positive(int a){return a > 0;}");
    let out = dir.0.join("published c library");
    success(
        dur()
            .arg("build-c")
            .arg(&src)
            .arg("other2")
            .arg(&out)
            .output()
            .unwrap(),
    );
    let header = fs::read_to_string(out.join("dur_abi_v1_other2.h")).unwrap();
    assert!(header.contains("dur_abi_v1_result dur_abi_v1_other2_positive(int64_t arg0);"));
    assert!(!header.contains("other2_main"));
    assert!(!dur()
        .arg("build-c")
        .arg(&src)
        .arg("new")
        .arg(&out)
        .status()
        .unwrap()
        .success());
    assert!(!out.join("dur_abi_v1_new.h").exists());
    assert!(!out.join("dur_abi_v1_new.link.rsp").exists());
    assert!(!out.join("dur_abi_v1_new.abi.json").exists());
    assert_eq!(
        fs::read_to_string(out.join("dur_abi_v1_other2.h")).unwrap(),
        header
    );
}

#[test]
fn closes_unsupported_types_effects_and_call_graphs_before_publication() {
    let dir = Fixture::new();
    let out = dir.0.join("must-not-exist");
    for (program, hint) in [
        ("int f(int a){return a;}", "namespace"),
        ("float64 f(float64 a){return a;}", "other than int"),
        (
            "int f(ref Bytes b){return bytes_len(borrow_bytes(b));}",
            "other than int",
        ),
        (
            "int f(){return bytes_len(bytes_from_hex(\"2a\"));}",
            "runtime",
        ),
        ("int f(int x){return f(x);}", "recursive"),
        (
            "int f(int x){return g(x);} int g(int x){return f(x);}",
            "recursive",
        ),
        ("int f(){int[2] a = [1,2]; return a[0];}", "non-scalar"),
        ("int f(){return true;}", "return"),
    ] {
        let src = dir.put("reject.dur", program);
        let ns = if hint == "namespace" {
            "unsafe;name"
        } else {
            "demo"
        };
        let res = dur()
            .arg("build-c")
            .arg(src)
            .arg(ns)
            .arg(&out)
            .output()
            .unwrap();
        assert_eq!(res.status.code(), Some(1), "{program}: {res:?}");
        let err = String::from_utf8(res.stderr).unwrap();
        assert!(err.contains(hint), "{program}: {err}");
        assert!(!out.exists());
    }
}

#[test]
fn rejects_statically_deep_or_oversized_exports() {
    let dir = Fixture::new();
    let out = dir.0.join("rejected");
    let mut deep = String::new();
    for i in 0..16 {
        deep.push_str(&format!("int f{i}(){{return f{}();}}\n", i + 1));
    }
    deep.push_str("int f16(){return 0;}");
    let too_many = format!("int f(){{{}return 0;}}", "{int a = 0;}".repeat(100));
    for (src, hint) in [(deep.as_str(), "depth"), (too_many.as_str(), "AST nodes")] {
        let input = dir.put("reject.dur", src);
        let res = dur()
            .arg("build-c")
            .arg(input)
            .arg("demo")
            .arg(&out)
            .output()
            .unwrap();
        assert!(!res.status.success(), "{src}");
        assert!(
            String::from_utf8_lossy(&res.stderr).contains(hint),
            "{res:?}"
        );
        assert!(!out.exists());
    }
}

#[test]
#[cfg_attr(
    target_os = "windows",
    ignore = "requires an x64 MSVC developer prompt"
)]
fn native_integer_records_cross_the_abi_by_value() {
    let dir = Fixture::new();
    let source = dir.put(
        "records.dur",
        r#"
struct Single { int last; }
struct Triple { int first; int middle; int last; }
int odd_widths(Single start, Triple p, Single end) {
    return start.last - p.first + p.middle - p.last + end.last;
}
struct Pair { int left; int right; }
struct Wide { int a; int b; int c; int d; }
int combine(bool take, Pair p, int extra, Wide w, Pair q) {
    if (take) { return p.left - p.right + extra + w.a - w.b + w.c - w.d + q.right; }
    return q.left;
}
int forward(Wide w, Pair p) { return combine(true,p,11,w,p); }
int main() { return forward(Wide { a: 101, b: -3, c: 47, d: 60 }, Pair { left: -39, right: 12 }); }
"#,
    );
    let native = success(dur().arg("run").arg(&source).output().unwrap());
    assert_eq!(native.trim(), "63");
    let lib = dir.0.join("record outputs");
    let stem = "dur_record_abi_v1_demo";
    success(
        dur()
            .arg("build-c-records")
            .arg(&source)
            .arg("demo")
            .arg(&lib)
            .output()
            .unwrap(),
    );
    let json = fs::read_to_string(lib.join(format!("{stem}.abi.json"))).unwrap();
    assert!(json.contains("\"format\":\"dur-c-record-abi-layout-v1\""));
    assert!(json.contains(
        "\"name\":\"Wide\",\"tag\":\"dur_record_abi_v1_demo_record_Wide\",\"size\":32,\"align\":8"
    ));
    assert!(json.contains("\"name\":\"d\",\"member\":\"dur_d\",\"offset\":24"));
    assert!(json.contains("\"symbol\":\"dur_record_abi_v1_demo_forward\",\"parameters\":[\"struct dur_record_abi_v1_demo_record_Wide\",\"struct dur_record_abi_v1_demo_record_Pair\"]"));

    let caller = dir.put(
        "records.c",
        r#"
#include "dur_record_abi_v1_demo.h"
#include <assert.h>
#include <stddef.h>
#include <inttypes.h>
#include <stdio.h>
typedef struct dur_record_abi_v1_demo_record_Single Single;
typedef struct dur_record_abi_v1_demo_record_Triple Triple;
_Static_assert(sizeof(Single)==8 && _Alignof(Single)==8, "one-word record");
_Static_assert(sizeof(Triple)==24 && _Alignof(Triple)==8, "three-word record");
_Static_assert(offsetof(Triple,dur_middle)==8 && offsetof(Triple,dur_last)==16, "triple field order");
typedef struct dur_record_abi_v1_demo_record_Pair Pair;
typedef struct dur_record_abi_v1_demo_record_Wide Wide;
_Static_assert(sizeof(Pair)==16 && _Alignof(Pair)==8, "pair layout");
_Static_assert(offsetof(Pair,dur_right)==8, "pair member order");
_Static_assert(sizeof(Wide)==32 && _Alignof(Wide)==8, "wide layout");
_Static_assert(offsetof(Wide,dur_d)==24, "wide member order");
int main(void) {
    Single start={7}, end={-13};
    Triple t={19,-5,31};
    dur_record_abi_v1_result odd=dur_record_abi_v1_demo_odd_widths(start,t,end);
    assert(odd.status==DUR_RECORD_ABI_V1_OK && odd.value==-61);
    t.dur_first=INT64_MIN;
    odd=dur_record_abi_v1_demo_odd_widths(start,t,end);
    assert(odd.status==DUR_RECORD_ABI_V1_ARITHMETIC && odd.value==0);
    Pair p={-39,12}, q={17,-11};
    Wide w={101,-3,47,60};
    dur_record_abi_v1_result r = dur_record_abi_v1_demo_forward(w,p);
    assert(r.status==DUR_RECORD_ABI_V1_OK);
    printf("%" PRId64 "\n",r.value);
    r=dur_record_abi_v1_demo_combine(0,p,11,w,q);
    assert(r.status==DUR_RECORD_ABI_V1_OK && r.value==17);
    r=dur_record_abi_v1_demo_combine(1,p,11,w,q);
    assert(r.status==DUR_RECORD_ABI_V1_OK && r.value==40);
    r=dur_record_abi_v1_demo_combine(2,p,11,w,q);
    assert(r.status==DUR_RECORD_ABI_V1_INPUT && r.value==0);
    p.dur_left=INT64_MIN;
    r=dur_record_abi_v1_demo_combine(1,p,11,w,q);
    assert(r.status==DUR_RECORD_ABI_V1_ARITHMETIC && r.value==0);
    return 0;
}
"#,
    );
    let exe = dir.0.join(format!("foreign{}", env::consts::EXE_SUFFIX));
    link_c_caller(&lib, &caller, &exe, stem);
    assert_eq!(
        success(Command::new(exe).output().unwrap()).trim(),
        native.trim()
    );
    // A caller built under nondefault packing must fail at compile time, not
    // silently call the library with an incompatible aggregate convention.
    let packed = dir.put(
        "packed.c",
        "#pragma pack(push,1)\n#include \"dur_record_abi_v1_demo.h\"\n#pragma pack(pop)\n",
    );
    #[cfg(target_os = "windows")]
    let result = Command::new("cl.exe")
        .args(["/nologo", "/TC", "/std:c11", "/Zs", "/I"])
        .arg(&lib)
        .arg(&packed)
        .output()
        .unwrap();
    #[cfg(not(target_os = "windows"))]
    let result = c_compiler(&lib.join(format!("lib{stem}.a")))
        .args(["-std=c11", "-fsyntax-only", "-I"])
        .arg(&lib)
        .arg(&packed)
        .output()
        .unwrap();
    assert!(
        !result.status.success(),
        "packed translation unit unexpectedly compiled"
    );
    let diagnostics = format!(
        "{}{}",
        String::from_utf8_lossy(&result.stdout),
        String::from_utf8_lossy(&result.stderr)
    );
    assert!(diagnostics.contains("layout mismatch"), "{diagnostics}");

    let scalar = dir.0.join("scalar unchanged");
    let out = dur()
        .arg("build-c")
        .arg(&source)
        .arg("demo")
        .arg(&scalar)
        .output()
        .unwrap();
    assert!(!out.status.success());
    assert!(!scalar.exists());
}

#[test]
fn record_abi_rejects_unsupported_layouts_and_record_returns_without_output() {
    let dir = Fixture::new();
    let lib = dir.0.join("never published");
    for (code, hint) in [
        ("int f(int x){return x;}", "1..=16"),
        (
            "struct Bad { bool x; } int f(Bad b){return 1;}",
            "flat record",
        ),
        (
            "struct Big { int a;int b;int c;int d;int e; } int f(Big b){return b.a;}",
            "flat record",
        ),
        (
            "struct A { int x; } struct B { A a; } int f(B b){return b.a.x;}",
            "flat record",
        ),
        (
            "struct Triple { int a; int b; int c; } Triple f(Triple t){return t;}",
            "exports other than",
        ),
        (
            "struct A { int x; } A f(A a){return a;}",
            "exports other than",
        ),
    ] {
        let src = dir.put("bad.dur", code);
        let out = dur()
            .arg("build-c-records")
            .arg(&src)
            .arg("demo")
            .arg(&lib)
            .output()
            .unwrap();
        assert_eq!(out.status.code(), Some(1), "{code}");
        assert!(
            String::from_utf8_lossy(&out.stderr).contains(hint),
            "{code}: {out:?}"
        );
        assert!(!lib.exists());
    }
}

#[test]
#[cfg_attr(
    target_os = "windows",
    ignore = "requires an x64 MSVC developer prompt"
)]
fn native_word_abi_preserves_unsigned_range_signed_bits_and_failure_status() {
    let f = Fixture::new();
    let input = f.put(
        "word source.dur",
        r#"
        uint64 add_words(uint64 a, uint64 b) { return a+b; }
        uint64 wrap_add(uint64 a, uint64 b) { return u64_wrapping_add(a,b); }
        uint64 wrap_sub(uint64 a, uint64 b) { return u64_wrapping_sub(a,b); }
        uint64 wrap_mul(uint64 a, uint64 b) { return u64_wrapping_mul(a,b); }
        uint64 wrap_checked(uint64 a, uint64 b) {
            uint64 one=1;
            return u64_wrapping_add(a/b,b+one);
        }
        uint64 range_count(uint64 start, uint64 end) {
            mut uint64 count=0;
            const uint64 one=1;
            for(uint64 value in start..end){count+=one;}
            return count;
        }

        uint64 div_words(uint64 a, uint64 b) { return a/b; }
        uint64 mul_words(uint64 a, uint64 b) { return a*b; }
        bool less_than(uint64 a, uint64 b) { return a<b; }
        uint64 shift_left(uint64 a, uint64 b) { return a<<b; }
        uint64 shift_right(uint64 a, uint64 b) { return a>>b; }
        uint64 mixed(uint64 a, bool all) {
            if (all) { return ~a; }
            return a;
        }
        uint64 longest() {
            const uint64 result=18446744073709551615;
            return result;
        }
        int signed_bits(int value) { return value; }
        int signed_shift(int value, int shift) { return value>>shift; }
        bool boolean(bool arg) { return !arg; }
        "#,
    );
    let lib = f.0.join("word lib");
    success(
        dur()
            .args(["build-c-word", "--profile", "speed"])
            .arg(&input)
            .arg("mixed")
            .arg(&lib)
            .output()
            .unwrap(),
    );
    let stem = "dur_word_abi_v1_mixed";
    let header = fs::read_to_string(lib.join(format!("{stem}.h"))).unwrap();
    let manifest = fs::read_to_string(lib.join(format!("{stem}.abi.json"))).unwrap();
    assert!(header.contains("uint64_t value;"));
    assert!(manifest.contains("\"format\":\"dur-c-word-abi-layout-v1\""));
    assert!(manifest.contains("\"field_type\":\"uint64_t\",\"status_field_type\":\"int64_t\""));
    assert!(manifest.contains("\"success_value\":\"int64_twos_complement\""));
    assert!(manifest.contains("\"success_value\":\"uint64_t\""));
    assert!(manifest.contains("\"success_value\":\"bool01\""));
    let harness = f.put(
        "word harness.c",
        r#"
        #include <assert.h>
        #include <stddef.h>
        #include "dur_word_abi_v1_mixed.h"
        _Static_assert(sizeof(dur_word_abi_v1_result) == 16, "word ABI result size");
        _Static_assert(_Alignof(dur_word_abi_v1_result) == 8, "word ABI result alignment");
        _Static_assert(offsetof(dur_word_abi_v1_result, status) == 8, "status offset");
        int main(void) {
            dur_word_abi_v1_result r = dur_word_abi_v1_mixed_longest();
            assert(r.status == DUR_WORD_ABI_V1_OK && r.value == UINT64_MAX);
            r = dur_word_abi_v1_mixed_add_words(UINT64_MAX - 1, 1);
            assert(r.status == DUR_WORD_ABI_V1_OK && r.value == UINT64_MAX);
            r = dur_word_abi_v1_mixed_add_words(UINT64_MAX, 1);
            assert(r.status == DUR_WORD_ABI_V1_ARITHMETIC && r.value == 0);
            r = dur_word_abi_v1_mixed_range_count(UINT64_MAX - 2, UINT64_MAX);
            assert(r.status == DUR_WORD_ABI_V1_OK && r.value == 2);
            r = dur_word_abi_v1_mixed_range_count(0, UINT64_MAX);
            assert(r.status == DUR_WORD_ABI_V1_FUEL && r.value == 0);
            r = dur_word_abi_v1_mixed_div_words(UINT64_MAX, 0);
            assert(r.status == DUR_WORD_ABI_V1_ARITHMETIC && r.value == 0);
            r = dur_word_abi_v1_mixed_wrap_checked(UINT64_MAX, 0);
            assert(r.status == DUR_WORD_ABI_V1_ARITHMETIC && r.value == 0);
            r = dur_word_abi_v1_mixed_wrap_checked(UINT64_MAX, UINT64_MAX);
            assert(r.status == DUR_WORD_ABI_V1_ARITHMETIC && r.value == 0);
            r = dur_word_abi_v1_mixed_shift_left(1, 63);
            assert(r.status == DUR_WORD_ABI_V1_OK && r.value == (UINT64_C(1) << 63));
            r = dur_word_abi_v1_mixed_shift_left(2, 63);
            assert(r.status == DUR_WORD_ABI_V1_ARITHMETIC && r.value == 0);
            r = dur_word_abi_v1_mixed_shift_left(0, 64);
            assert(r.status == DUR_WORD_ABI_V1_ARITHMETIC && r.value == 0);
            r = dur_word_abi_v1_mixed_shift_right(UINT64_MAX, 63);
            assert(r.status == DUR_WORD_ABI_V1_OK && r.value == 1);
            r = dur_word_abi_v1_mixed_shift_right(UINT64_MAX, UINT64_MAX);
            assert(r.status == DUR_WORD_ABI_V1_ARITHMETIC && r.value == 0);
            r = dur_word_abi_v1_mixed_signed_bits(INT64_MIN);
            assert(r.status == DUR_WORD_ABI_V1_OK && dur_word_abi_v1_signed_value(r.value) == INT64_MIN);
            r = dur_word_abi_v1_mixed_signed_bits(INT64_MAX);
            assert(r.status == DUR_WORD_ABI_V1_OK && dur_word_abi_v1_signed_value(r.value) == INT64_MAX);
            r = dur_word_abi_v1_mixed_signed_shift(-INT64_C(7), 1);
            assert(r.status == DUR_WORD_ABI_V1_OK && dur_word_abi_v1_signed_value(r.value) == -INT64_C(4));
            r = dur_word_abi_v1_mixed_mixed(0, 1);
            assert(r.status == DUR_WORD_ABI_V1_OK && r.value == UINT64_MAX);
            r = dur_word_abi_v1_mixed_boolean(0);
            assert(r.status == DUR_WORD_ABI_V1_OK && r.value == 1);
            r = dur_word_abi_v1_mixed_boolean(2);
            assert(r.status == DUR_WORD_ABI_V1_INPUT && r.value == 0);

            /* A separate native C model compares values and status on edge pairs. */
            const uint64_t edge[] = {
                0, 1, 2, 63, 64, 65535, UINT64_C(1) << 32,
                (UINT64_C(1) << 63) - 1, UINT64_C(1) << 63, UINT64_MAX - 1, UINT64_MAX,
            };
            for (size_t i = 0; i < sizeof(edge) / sizeof(edge[0]); ++i) {
                for (size_t j = 0; j < sizeof(edge) / sizeof(edge[0]); ++j) {
                    const uint64_t x = edge[i], y = edge[j];
                    r = dur_word_abi_v1_mixed_wrap_add(x, y);
                    assert(r.status == 0 && r.value == x + y);
                    r = dur_word_abi_v1_mixed_wrap_sub(x, y);
                    assert(r.status == 0 && r.value == x - y);
                    r = dur_word_abi_v1_mixed_wrap_mul(x, y);
                    assert(r.status == 0 && r.value == x * y);
                    r = dur_word_abi_v1_mixed_add_words(x, y);
                    if (y <= UINT64_MAX - x) { assert(r.status == 0 && r.value == x + y); }
                    else { assert(r.status == 1 && r.value == 0); }
                    r = dur_word_abi_v1_mixed_mul_words(x, y);
                    if (y == 0 || x <= UINT64_MAX / y) { assert(r.status == 0 && r.value == x * y); }
                    else { assert(r.status == 1 && r.value == 0); }
                    r = dur_word_abi_v1_mixed_div_words(x, y);
                    if (y != 0) { assert(r.status == 0 && r.value == x / y); }
                    else { assert(r.status == 1 && r.value == 0); }
                    r = dur_word_abi_v1_mixed_shift_left(x, y);
                    if (y < 64 && x <= (UINT64_MAX >> y)) { assert(r.status == 0 && r.value == x << y); }
                    else { assert(r.status == 1 && r.value == 0); }
                    r = dur_word_abi_v1_mixed_shift_right(x, y);
                    if (y < 64) { assert(r.status == 0 && r.value == x >> y); }
                    else { assert(r.status == 1 && r.value == 0); }
                    r = dur_word_abi_v1_mixed_less_than(x, y);
                    assert(r.status == 0 && r.value == (x < y ? UINT64_C(1) : UINT64_C(0)));
                }
            }
            return 0;
        }
        "#,
    );
    let native = f.0.join(format!("word caller{}", env::consts::EXE_SUFFIX));
    link_c_caller(&lib, &harness, &native, stem);
    success(Command::new(native).output().unwrap());
}

#[test]
fn legacy_scalar_abi_does_not_inherit_the_word_profile() {
    let f = Fixture::new();
    let input = f.put(
        "word.dur",
        "uint64 boundary(uint64 value) { return value; }",
    );
    let out = f.0.join("old-lib");
    let rejected = dur()
        .arg("build-c")
        .arg(&input)
        .arg("oldabi")
        .arg(&out)
        .output()
        .unwrap();
    assert_eq!(rejected.status.code(), Some(1), "{rejected:?}");
    assert!(
        String::from_utf8_lossy(&rejected.stderr).contains("exports other than int/int64 and bool")
    );
    assert!(!out.exists());
}
