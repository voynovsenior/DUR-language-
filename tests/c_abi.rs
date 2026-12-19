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
fn link_c_caller(lib: &Path, harness: &Path, exe: &Path) {
    let archive = lib.join("libdur_abi_v1_demo.a");
    let response = lib.join("dur_abi_v1_demo.link.rsp");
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
fn link_c_caller(lib: &Path, harness: &Path, exe: &Path) {
    let archive = lib.join("dur_abi_v1_demo.lib");
    let response = lib.join("dur_abi_v1_demo.link.rsp");
    assert!(
        archive.is_file() && response.is_file(),
        "missing native linker artifacts"
    );
    assert!(!lib.join("libdur_abi_v1_demo.a").exists());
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
            .arg("@dur_abi_v1_demo.link.rsp")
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
int with_calls(int x) { return quotient(checked_add(x), checked_neg(-1)); }
int ordered8(int a, bool b, int c, int d, int e, int f, int g, int h) {
    mut int value = a*10000000 + c*100000 + d*10000 + e*1000 + f*100 + g*10 + h;
    if (b) { value += 1000000; }
    return value;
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
    r = dur_abi_v1_demo_with_calls(41);
    assert(r.status == DUR_ABI_V1_OK && r.value == 42);
    /* Windows x64 places the 16-byte result through a hidden pointer.
     * Ordering exercises arguments that spill past the register window. */
    r = dur_abi_v1_demo_ordered8(-2, 1, 3, 4, 5, 6, 7, 8);
    assert(r.status == DUR_ABI_V1_OK && r.value == -18654322);
    r = dur_abi_v1_demo_ordered8(-2, 255, 3, 4, 5, 6, 7, 8);
    assert(r.status == DUR_ABI_V1_INPUT && r.value == 0);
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
        link_c_caller(&lib, &harness, &exe);
        let actual = success(Command::new(exe).output().unwrap());
        assert_eq!(
            actual.lines().collect::<Vec<_>>(),
            native.lines().collect::<Vec<_>>()
        );
    }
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
