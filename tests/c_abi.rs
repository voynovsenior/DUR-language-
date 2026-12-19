#![cfg(any(
    all(target_os = "linux", target_arch = "x86_64", target_env = "gnu"),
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
fn c_harness_links_and_matches_native_with_scoped_traps() {
    let dir = Fixture::new();
    let src = dir.put("library input.dur", EXAMPLE);
    let harness = dir.put("harness.c", HARNESS);
    let native = success(dur().arg("run").arg(&src).output().unwrap());
    assert_eq!(native.trim(), "75");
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
        let exe = dir.0.join(format!("linked-{profile}"));
        let archive = lib.join("libdur_abi_v1_demo.a");
        let response = lib.join("dur_abi_v1_demo.link.rsp");
        // Preserve the path as an OS string (paths may include spaces).
        let mut response_arg = std::ffi::OsString::from("@");
        response_arg.push(&response);
        assert!(response.is_file(), "missing native linker response file");
        success(
            c_compiler(&archive)
                .args(["-std=c11", "-Wall", "-Wextra", "-Werror", "-I"])
                .arg(&lib)
                .arg(&harness)
                .arg(&archive)
                .arg(response_arg)
                .arg("-o")
                .arg(&exe)
                .output()
                .expect("C compiler is required for the ABI integration test"),
        );
        assert_eq!(success(Command::new(exe).output().unwrap()), native);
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
