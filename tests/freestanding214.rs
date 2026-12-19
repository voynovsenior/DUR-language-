#![forbid(unsafe_code)]
use std::{
    env, fs,
    path::{Path, PathBuf},
    process::{Command, Output},
    sync::atomic::{AtomicU64, Ordering},
};

const TARGET: &str = "x86_64-unknown-none";
const STEM: &str = "dur_freestanding_v1_probe";
const SOURCE: &str = include_str!("../examples/freestanding214/math.dur");
static NEXT: AtomicU64 = AtomicU64::new(0);

struct Fixture(PathBuf);
impl Fixture {
    fn new() -> Self {
        loop {
            let path = env::temp_dir().join(format!(
                "dur-freestanding-test-{}-{}",
                std::process::id(),
                NEXT.fetch_add(1, Ordering::Relaxed)
            ));
            match fs::create_dir(&path) {
                Ok(()) => return Self(path),
                Err(e) if e.kind() == std::io::ErrorKind::AlreadyExists => (),
                Err(e) => panic!("test directory: {e}"),
            }
        }
    }

    fn put(&self, file: &str, data: &str) -> PathBuf {
        let path = self.0.join(file);
        fs::write(&path, data).unwrap();
        path
    }
}
impl Drop for Fixture {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

fn durability_required() -> bool {
    env::var("DUR_REQUIRE_FREESTANDING").as_deref() == Ok("1")
}

fn has_target() -> bool {
    let output = Command::new("rustc")
        .args(["--target", TARGET, "--print", "target-libdir"])
        .output()
        .unwrap();
    let found = output.status.success()
        && fs::read_dir(String::from_utf8_lossy(&output.stdout).trim()).is_ok_and(|mut dir| {
            dir.any(|entry| {
                entry.is_ok_and(|entry| entry.file_name().to_string_lossy().starts_with("libcore-"))
            })
        });
    if !found {
        assert!(
            !durability_required(),
            "run `rustup target add {TARGET}` before required freestanding tests"
        );
        eprintln!("optional target test skipped: install with `rustup target add {TARGET}`");
    }
    found
}

fn build(target: &str, source: &Path, directory: &Path) -> Output {
    Command::new(env!("CARGO_BIN_EXE_dur-next"))
        .args(["build-freestanding", "--target", target])
        .arg(source)
        .arg("probe")
        .arg(directory)
        .output()
        .unwrap()
}

#[test]
fn cli_fails_closed_before_writing_an_unavailable_artifact() {
    let f = Fixture::new();
    let destination = f.0.join("out");
    for (target, program, reason) in [
        ("other", SOURCE, "requires --target x86_64-unknown-none"),
        (
            TARGET,
            "float64 f(){return 1.0;}",
            "other than int/int64 and bool",
        ),
        (
            TARGET,
            "int f(){return print_text(\"never execute\");}",
            "runtime or unexported calls",
        ),
        (TARGET, "int f(){return f();}", "recursive call graphs"),
        (
            TARGET,
            "module app scoped; int f(){return 42;}",
            "build-freestanding does not support scoped modules",
        ),
    ] {
        let source = f.put("scalar.dur", program);
        let rejected = build(target, &source, &destination);
        assert_eq!(rejected.status.code(), Some(1), "{rejected:?}");
        assert!(
            String::from_utf8_lossy(&rejected.stderr).contains(reason),
            "{rejected:?} lacked {reason}"
        );
        assert!(!destination.exists());
    }
    fs::create_dir(&destination).unwrap();
    let sentinel = destination.join("keep.txt");
    fs::write(&sentinel, b"keep").unwrap();
    let rejected = build(TARGET, &f.put("scalar.dur", SOURCE), &destination);
    assert_eq!(rejected.status.code(), Some(1));
    assert_eq!(fs::read(&sentinel).unwrap(), b"keep");
    assert_eq!(fs::read_dir(&destination).unwrap().count(), 1);
}

#[test]
fn cli_builds_real_x86_64_none_object_with_versioned_abi() {
    if !has_target() {
        return;
    }
    let f = Fixture::new();
    let output = f.0.join("out");
    let result = build(TARGET, &f.put("scalar.dur", SOURCE), &output);
    assert!(result.status.success(), "{result:?}");
    let object = fs::read(output.join(format!("{STEM}.o"))).unwrap();
    assert!(object.starts_with(b"\x7fELF\x02\x01\x01"));
    assert_eq!(&object[16..20], &[1, 0, 62, 0]);
    let header = fs::read_to_string(output.join(format!("{STEM}.h"))).unwrap();
    assert!(header.contains(&format!(
        "dur_freestanding_v1_result {STEM}_sum(int64_t arg0, int64_t arg1)"
    )));
    assert!(header.contains("DUR_FREESTANDING_V1_FUEL 2"));
    assert_eq!(fs::read_dir(output).unwrap().count(), 2);
}

#[cfg(all(target_os = "linux", target_arch = "x86_64"))]
#[test]
fn linux_links_and_executes_the_bare_metal_object_without_libc_or_crt() {
    if !has_target() {
        return;
    }
    if Command::new("cc").arg("--version").output().is_err() {
        assert!(!durability_required(), "required linker probe needs cc");
        eprintln!("optional ABI link test skipped: install cc");
        return;
    }
    let f = Fixture::new();
    let output = f.0.join("out");
    let compiled = build(TARGET, &f.put("scalar.dur", SOURCE), &output);
    assert!(compiled.status.success(), "{compiled:?}");
    let start = f.put(
        "start.S",
        include_str!("../examples/freestanding214/linux_start.S"),
    );
    let probe = f.put(
        "probe.c",
        include_str!("../examples/freestanding214/linux_probe.c"),
    );
    let linked = f.0.join("probe");
    let result = Command::new("cc")
        .args([
            "-std=c11",
            "-O2",
            "-ffreestanding",
            "-fno-stack-protector",
            "-mno-red-zone",
            "-nostdlib",
            "-static",
            "-no-pie",
            "-I",
        ])
        .arg(&output)
        .arg(start)
        .arg(probe)
        .arg(output.join(format!("{STEM}.o")))
        .arg("-o")
        .arg(&linked)
        .output()
        .unwrap();
    assert!(result.status.success(), "{result:?}");
    assert_eq!(Command::new(linked).status().unwrap().code(), Some(0));
}
