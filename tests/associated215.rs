#![forbid(unsafe_code)]

use std::{
    fs,
    path::PathBuf,
    process::{Command, Output},
    sync::atomic::{AtomicUsize, Ordering},
};

static NEXT: AtomicUsize = AtomicUsize::new(0);

struct Fixture(PathBuf);
impl Fixture {
    fn new() -> Self {
        let path = std::env::temp_dir().join(format!(
            "dur215-associated-{}-{}",
            std::process::id(),
            NEXT.fetch_add(1, Ordering::Relaxed)
        ));
        fs::create_dir(&path).unwrap();
        Self(path)
    }

    fn put(&self, file: &str, body: &str) {
        fs::write(self.0.join(file), body).unwrap();
    }

    fn cli(&self, operation: &str, host_tools: bool) -> Output {
        let mut command = Command::new(env!("CARGO_BIN_EXE_dur-next"));
        command.arg(operation).arg(self.0.join("main.dur"));
        if !host_tools {
            command.env("PATH", self.0.join("no-tools"));
        }
        command.output().unwrap()
    }
}
impl Drop for Fixture {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

#[test]
fn scoped_impls_specialize_defaults_and_keep_same_named_members_independent() {
    let dir = Fixture::new();
    dir.put(
        "api.dur",
        r#"
          module api;
          pub trait Convert {
              static Self::Output forward(Self x, Self::Input arg) {
                  return Convert::Self::convert(x, arg);
              }
              type Input;
              type Output;
              static Self::Output convert(Self x, Self::Input arg);
          }
          pub trait Other {
              type Output;
              static Self::Output convert(Self x);
          }
        "#,
    );
    dir.put(
        "adapters.dur",
        r#"
          module adapters; import api;
          impl api.Convert for int64 {
              static bool convert(int x, int arg) { return x == arg; }
              type Input = int;
              type Output = bool;
          }
          impl api.Convert for bool {
              type Input = float64;
              type Output = int64;
              static int convert(bool x, float64 arg) {
                  if (x && arg > 0.0) { return 40; }
                  return 0;
              }
          }
          impl api.Other for int {
              type Output = int;
              static int convert(int x) { return x + 1; }
          }
        "#,
    );
    dir.put(
        "main.dur",
        r#"
          module app scoped; import api; import adapters;
          int main() {
              bool same = api.Convert::int::forward(7, 7);
              return api.Convert::bool::forward(same, 0.5) + api.Other::int::convert(1);
          }
        "#,
    );
    let check = dir.cli("check", false);
    assert!(check.status.success(), "{check:?}");
    assert_eq!(check.stdout, b"OK\n");

    let out = dir.cli("run", true);
    assert!(out.status.success(), "{out:?}");
    assert_eq!(out.stdout, b"42\n");

    let rust = dir.cli("emit-rust", false);
    assert!(rust.status.success(), "{rust:?}");
    assert!(!String::from_utf8_lossy(&rust.stdout).contains("Self::Output"));

    let deterministic = dir.cli("check-deterministic", false);
    assert!(!deterministic.status.success());
    assert!(String::from_utf8_lossy(&deterministic.stderr).contains("deterministic profile:"));
}

#[test]
fn rejects_incoherent_or_unresolved_bindings_even_for_unused_impls() {
    let def = "trait R { type Item; static Self::Item get(Self x, Self::Item y); }";
    for (definition, implementation, why) in [
        (def, "impl R for int {}", "missing associated type binding"),
        (
            def,
            "impl R for Bytes { type Item = int; }",
            "requires a scalar target",
        ),
        (
            def,
            "impl R for int { type Item = int; type Item = int64; }",
            "duplicate associated type binding",
        ),
        (
            def,
            "impl R for int { type Item = text; }",
            "associated type binding requires an ordinary scalar",
        ),
        (
            def,
            "impl R for int { type Item = Self::Item; }",
            "associated type binding requires an ordinary scalar",
        ),
        (
            def,
            "impl R for int { type Item = int; type Extra = bool; }",
            "undeclared associated type binding",
        ),
        (
            def,
            "impl R for int { type Item = bool; static int get(int x, bool y) { return x; } }",
            "signature mismatch",
        ),
        (
            def,
            "impl R for int { type Item = bool; static bool get(int x, int y) { return false; } }",
            "signature mismatch",
        ),
        (
            "trait R { type Item; type Item; }",
            "",
            "duplicate associated type",
        ),
        (
            "trait R { type Self; }",
            "",
            "associated type name cannot be Self",
        ),
        (
            "trait R { static Self::Missing get(Self x); }",
            "",
            "undeclared associated type",
        ),
        (
            "trait R { type Item; static int get(Self::Item x); }",
            "",
            "first static trait parameter must be Self",
        ),
        (
            "trait R { type Item; }",
            "impl R for int { type Item = int; } impl R for int64 { type Item = bool; }",
            "duplicate marker impl",
        ),
        (
            "trait R { type Item; static Self::Item get(Self x) { return x; } }",
            "impl R for int { type Item = bool; }",
            "type mismatch",
        ),
        (
            "trait R {}",
            "impl R for int {type Extra = int;}",
            "undeclared associated type binding",
        ),
    ] {
        let source = format!("{definition} {implementation} int main(){{return 0;}}");
        let err = durc::next::check(&source).unwrap_err();
        assert!(err.contains(why), "{source}: expected {why:?}, got {err:?}");
    }
    let override_ignores_template = r#"
        trait R { type Item; static Self::Item get(Self x) { return x; } }
        impl R for int { type Item = bool; static bool get(int x) { return x != 0; } }
        int main() { if (R::int::get(42)) { return 42; } return 0; }
    "#;
    durc::next::check(override_ignores_template).unwrap();
}

#[test]
fn scoped_coherence_and_privacy_fail_before_native_build() {
    let dir = Fixture::new();
    dir.put("api.dur", "module api; trait R { type Item; }");
    let adapter = "module left; import api; impl api.R for int { type Item = bool; }";
    dir.put("left.dur", adapter);
    dir.put(
        "main.dur",
        "module app scoped; import left; int main() { return 0; }",
    );
    let private = dir.cli("check", false);
    assert!(!private.status.success(), "{private:?}");
    assert!(String::from_utf8_lossy(&private.stderr).contains("private"));

    dir.put("api.dur", "module api; pub trait R { type Item; }");
    dir.put(
        "right.dur",
        "module right; import api; impl api.R for int64 { type Item = int; }",
    );
    dir.put(
        "main.dur",
        "module app scoped; import left; import right; int main() { return 0; }",
    );
    let dest = dir.0.join("not-produced.exe");
    let rejected = Command::new(env!("CARGO_BIN_EXE_dur-next"))
        .env("PATH", dir.0.join("no-tools"))
        .arg("build")
        .arg(dir.0.join("main.dur"))
        .arg(&dest)
        .output()
        .unwrap();
    assert!(!rejected.status.success());
    assert!(!dest.exists());
    assert!(
        String::from_utf8_lossy(&rejected.stderr).contains("duplicate marker impl"),
        "{rejected:?}"
    );
}

#[test]
fn flat_imports_preserve_associated_types_and_exact_member_limits() {
    let dir = Fixture::new();
    dir.put(
        "api.dur",
        "module api; trait R { type Item; static Self::Item get(Self x); }",
    );
    dir.put(
        "main.dur",
        "import api; impl R for int { type Item = int; static int get(int x){return x + 1;} } int main(){return R::int::get(41);}",
    );
    let out = dir.cli("run", true);
    assert!(out.status.success(), "{out:?}");
    assert_eq!(out.stdout, b"42\n");

    let declared: String = (0..16).map(|i| format!("type M{i};")).collect();
    let bound: String = (0..16).map(|i| format!("type M{i} = int;")).collect();
    let check = |decl: &str, bindings: &str| {
        durc::next::check(&format!(
            "trait R {{{decl}}} impl R for bool {{{bindings}}} int main(){{return 0;}}"
        ))
    };
    check(&declared, &bound).unwrap();
    assert!(check(&format!("{declared} type Extra;"), &bound)
        .unwrap_err()
        .contains("maximum 16 associated types per trait"));
    assert!(check(&declared, &format!("{bound} type Extra = int;"))
        .unwrap_err()
        .contains("maximum 16 associated type bindings per impl"));
}
