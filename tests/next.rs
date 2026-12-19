use std::{
    fs,
    path::PathBuf,
    process::{self, Command, Output},
    sync::atomic::{AtomicUsize, Ordering},
};

static ID: AtomicUsize = AtomicUsize::new(0);

struct Fixture(PathBuf);
impl Fixture {
    fn new() -> Self {
        let path = std::env::temp_dir().join(format!(
            "dur-next-integration-{}-{}",
            process::id(),
            ID.fetch_add(1, Ordering::Relaxed)
        ));
        fs::create_dir(&path).unwrap();
        Self(path)
    }
    fn src(&self, source: &str) -> PathBuf {
        let path = self.0.join("file name.dur");
        fs::write(&path, source).unwrap();
        path
    }
    fn output(&self) -> PathBuf {
        self.0.join(if cfg!(windows) {
            "ledger test.exe"
        } else {
            "ledger test"
        })
    }
}
impl Drop for Fixture {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

fn cli() -> Command {
    Command::new(env!("CARGO_BIN_EXE_dur-next"))
}
fn expect_ok(out: Output, stdout: &str) {
    assert!(
        out.status.success(),
        "{}",
        String::from_utf8_lossy(&out.stderr)
    );
    assert_eq!(String::from_utf8_lossy(&out.stdout).trim(), stdout);
}

#[test]
fn cli_compiles_a_real_ledger_batch_and_does_not_overwrite() {
    let dir = Fixture::new();
    let src = dir.src(include_str!("../examples/ledger_batch.dur"));
    let out = dir.output();
    expect_ok(cli().arg("check").arg(&src).output().unwrap(), "OK");
    expect_ok(cli().arg("build").arg(&src).arg(&out).output().unwrap(), "");
    expect_ok(Command::new(&out).output().unwrap(), "910");
    let original = fs::read(&out).unwrap();
    let second = cli().arg("build").arg(&src).arg(&out).output().unwrap();
    assert!(!second.status.success());
    assert_eq!(original, fs::read(&out).unwrap());
}

#[test]
fn run_tracks_scopes_recursion_and_short_circuit() {
    let dir = Fixture::new();
    let src = dir.src(
        "int fact(int n) { if (n <= 1) { return 1; } return n * fact(n - 1); }
         int main() { mut int n = 0; mut int a = 0;
            while (n < 10) { n += 1; if (n == 3) { continue; }
                if (n > 5) { break; } { int v = n; a += v; } }
            if (false && 1 / 0 == 0) { return 0; }
            return fact(5) + a; }",
    );
    expect_ok(cli().arg("run").arg(&src).output().unwrap(), "132");
}

#[test]
fn arrays_are_checked_and_indexed_assignments_are_ordered() {
    let dir = Fixture::new();
    let src = dir.src(
        "int at(int[3] xs, int i) { return xs[i]; }
         int main() { mut int[3] a = [3, 5, 8]; a[a[0]-2] += a[2];
         return at(a, 1); }",
    );
    expect_ok(cli().arg("run").arg(&src).output().unwrap(), "13");
    let invalid = dir.src("int main() { mut int[1] a = [5]; a[-1] += 1 / 0; return a[0]; }");
    let out = cli().arg("run").arg(&invalid).output().unwrap();
    assert!(!out.status.success());
    let stderr = String::from_utf8_lossy(&out.stderr);
    assert!(stderr.contains("index out of bounds"), "{stderr}");
    assert!(!stderr.contains("arithmetic trap"), "{stderr}");
}

#[test]
fn type_errors_are_rejected_before_codegen() {
    for s in [
        "bool main() { return true; }",
        "int main() { if (1) { return 42; } return 3; }",
        "int main() { int x = 1; x += 2; return x; }",
        "int main() { break; return 3; }",
        "int main() { if (false) { return 42; } }",
        "int f(int x) { return x; } int main() { return f(true); }",
        "struct A { int x; bool y; } int main() { A a = A {x: 1}; return a.x; }",
        "struct A { int x; } int main() { A a = A {x: 1, x: 2}; return a.x; }",
        "int main() { int[2] x = [1]; return x[0]; }",
        "int main() { int[2] x = [1, true]; return x[0]; }",
        "int main() { int[2] x = [1, 2]; x[0] = 3; return x[0]; }",
        "int main() { mut bool[2] x = [true, false]; x[0] += 1; return 0; }",
        "int main() { int[2] x = [1, 2]; return x[true]; }",
    ] {
        assert!(durc::next::check(s).is_err(), "{s}");
        assert!(durc::next::emit_rust(s).is_err(), "{s}");
    }
}

#[test]
fn executable_traps_instead_of_wrapping_or_spinning() {
    let dir = Fixture::new();
    for (s, diagnostic) in [
        (
            "int main() { return 9223372036854775807 + 1; }",
            "arithmetic trap",
        ),
        (
            "int main() { while (true) {} return 0; }",
            "execution limit",
        ),
        (
            "int r() { return r(); } int main() { return r(); }",
            "execution limit",
        ),
    ] {
        let src = dir.src(s);
        let out = cli().arg("run").arg(&src).output().unwrap();
        assert!(!out.status.success());
        let stderr = String::from_utf8_lossy(&out.stderr);
        assert!(stderr.contains(diagnostic), "{stderr}");
    }
}

#[test]
fn bounded_mutations_are_handled_without_panics() {
    // Deterministic parser/type-checker stress, not an audit or an execution sandbox.
    let seed = include_str!("../examples/ledger_batch.dur");
    let boundaries: Vec<_> = seed
        .char_indices()
        .map(|(i, _)| i)
        .chain([seed.len()])
        .collect();
    let replacements = [
        "",
        "?",
        "(",
        "]",
        "/*",
        "9223372036854775808",
        "false",
        "{}",
        "x",
    ];
    for n in 0..768 {
        let i = (n * 257) % (boundaries.len() - 1);
        let mut candidate = seed.to_owned();
        candidate.replace_range(
            boundaries[i]..boundaries[i + 1],
            replacements[n % replacements.len()],
        );
        let _ = durc::next::check(&candidate);
    }
}

#[test]
fn runtime_types_and_calls_check_and_project_export_does_not_replace() {
    let dir = Fixture::new();
    let src = dir.src(
        r#"int main() { string s = "Привет\"мир"; Bytes raw = bytes_from_utf8(s);
           Json v = json_set_text(json_object(), "name", bytes_to_utf8(raw));
           return text_len(json_get_text(v, "name")); }"#,
    );
    expect_ok(cli().arg("check").arg(&src).output().unwrap(), "OK");
    let project = dir.0.join("new project");
    expect_ok(
        cli()
            .arg("export-rust")
            .arg(&src)
            .arg(&project)
            .output()
            .unwrap(),
        "",
    );
    assert!(project.join("src/main.rs").is_file());
    assert!(project.join("Cargo.lock").is_file());
    let first = fs::read(project.join("src/main.rs")).unwrap();
    let result = cli()
        .arg("export-rust")
        .arg(&src)
        .arg(&project)
        .output()
        .unwrap();
    assert!(!result.status.success());
    assert_eq!(first, fs::read(project.join("src/main.rs")).unwrap());
    for bad in [
        "int main() { return bytes_len(7); }",
        "int main() { Bytes b = bytes_from_hex(\"00\"); return json_get_int(b, \"x\"); }",
        "int sha256(int n) { return n; } int main() { return 3; }",
        r#"int main() { string text = "unrecognized\z"; return 0; }"#,
    ] {
        assert!(durc::next::check(bad).is_err(), "{bad}");
    }
}

#[test]
fn cli_validates_complete_utf8_byte_values_without_trapping() {
    let dir = Fixture::new();
    let src = dir.src(
        r#"
        pure bool valid(string hex) { return bytes_is_utf8(bytes_from_hex(hex)); }
        pure int main() {
            if (!valid("") || !valid("007fc280dfbfe0a080ed9fbfee8080efbfbf")) { return -1; }
            if (!valid("efbbbff0908080f48fbfbf00")) { return -2; }
            if (valid("80") || valid("c080") || valid("e08080") || valid("f0808080")) { return -3; }
            if (valid("c2") || valid("e282") || valid("61f09f92") || valid("e228a1")) { return -4; }
            if (valid("eda080") || valid("edbfbf") || valid("f4908080") || valid("ff")) { return -5; }
            if (valid("610080") || valid("c2a280")) { return -6; }
            Bytes data = bytes_from_hex("6100c3a9");
            if (bytes_is_utf8(data)) { return 39 + text_scalar_count(bytes_to_utf8(data)); }
            return -7;
        }"#,
    );
    expect_ok(cli().arg("check").arg(&src).output().unwrap(), "OK");
    expect_ok(cli().arg("run").arg(&src).output().unwrap(), "42");
}

#[test]
fn cli_rejects_bad_utf8_predicate_calls() {
    let dir = Fixture::new();
    for (call, diagnostic) in [
        (
            "bytes_is_utf8()",
            "wrong number of arguments for bytes_is_utf8: expected 1, found 0",
        ),
        (
            "bytes_is_utf8(\"x\")",
            "type mismatch in bytes_is_utf8 argument 1: expected Bytes, found Text",
        ),
    ] {
        let src = dir.src(&format!(
            "int main() {{ if ({call}) {{ return 1; }} return 0; }}"
        ));
        let out = cli().arg("check-json").arg(src).output().unwrap();
        assert_eq!(out.status.code(), Some(1), "{out:?}");
        assert!(String::from_utf8(out.stdout).unwrap().contains(diagnostic));
    }
}
