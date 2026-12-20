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
            "dur215-generic-record-{}-{}",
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
fn public_cli_runs_concrete_instances_and_scoped_record_literals() {
    let dir = Fixture::new();
    dir.put(
        "model.dur",
        r#"
          module model;
          pub struct Pair<T, U> { T left; U right; }
          pub Pair<int64, bool> open(int value) {
              return Pair<int, bool> { left: value, right: true };
          }
        "#,
    );
    dir.put(
        "audit.dur",
        r#"
          module audit;
          pub struct Pair<T> { T total; }
        "#,
    );
    dir.put(
        "main.dur",
        r#"
          module app scoped; import model; import audit;
          struct State { model.Pair<int, bool> item; }
          int get(State s) { return s.item.left; }
          int main() {
              State source = State { item: model.open(41) };
              model.Pair<float64, bool> flag = model.Pair<float64, bool> { left: 0.5, right: true };
              audit.Pair<int64> report = audit.Pair<int> { total: 1 };
              int base = get(source);
              if (flag.right && base < 42) { return base + report.total; }
              return 0;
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
    assert_eq!(rust.stdout, dir.cli("emit-rust", false).stdout);
    assert!(!dir.cli("check-deterministic", false).status.success());
}

#[test]
fn rejects_bad_templates_arguments_and_cross_instance_assignments() {
    for (source, error) in [
        (
            "struct X<T> { int a; } int main(){return 0;}",
            "unused generic record type parameter",
        ),
        (
            "struct X<T> { T a; T a; } int main(){return 0;}",
            "duplicate field",
        ),
        (
            "struct X<T> { U a; } int main(){return 0;}",
            "requires a bounded Copy shape or a declared type parameter",
        ),
        (
            "struct X<T> { T[2] a; } int main(){return 0;}",
            "requires a bounded Copy shape or a declared type parameter",
        ),
        (
            "struct X<T: Marker> { T a; } int main(){return 0;}",
            "unbounded type parameters",
        ),
        (
            "struct X<T,U,V> { T a; U b; V c; } int main(){return 0;}",
            "one or two",
        ),
        (
            "struct X<T>{T a;} int main(){ X<Bytes> p = X<int>{a:1}; return 0; }",
            "arguments must be ordinary scalars",
        ),
        (
            "struct X<T>{T a;} int main(){ X<int,bool> p = X<int>{a:1}; return 0; }",
            "unknown type",
        ),
        (
            "struct X<T>{T a;} int main(){ X p = X<int>{a:1}; return 0; }",
            "unknown type",
        ),
        (
            "struct X<T>{T a;} int main(){ X<int> p = X<bool>{a:true}; return 0; }",
            "type mismatch",
        ),
        (
            "struct X<T>{T a;} int main(){ X<int> p = X<int>{a:false}; return 0; }",
            "type mismatch",
        ),
        (
            "struct X<T>{T a;} int main(){ X<int> p = X<int>{}; return 0; }",
            "missing field",
        ),
        (
            "struct X<T>{T a;} struct X{int b;} int main(){return 0;}",
            "duplicate generic record declaration",
        ),
    ] {
        let got = durc::next::check(source).unwrap_err();
        assert!(
            got.contains(error),
            "wanted {error:?}; got {got:?}: {source}"
        );
    }
    let templates: String = (0..32).map(|i| format!("struct T{i}<A>{{A x;}}")).collect();
    durc::next::check(&format!("{templates} int main(){{return 0;}}")).unwrap();
    assert!(durc::next::check(&format!(
        "{templates} struct Extra<A>{{A x;}} int main(){{return 0;}}"
    ))
    .unwrap_err()
    .contains("generic record template limit (32)"));
}

#[test]
fn private_templates_cannot_escape_and_module_instances_are_nominal() {
    let dir = Fixture::new();
    dir.put(
        "left.dur",
        "module left; struct Cell<T>{T v;} pub Cell<int> get(){return Cell<int>{v:1};}",
    );
    dir.put(
        "main.dur",
        "module app scoped; import left; int main(){return 0;}",
    );
    let out = dir.cli("check", false);
    assert!(!out.status.success());
    assert!(String::from_utf8_lossy(&out.stderr).contains("exposes private struct"));

    dir.put("left.dur", "module left; pub struct Cell<T>{T v;}");
    dir.put("right.dur", "module right; pub struct Cell<T>{T v;}");
    dir.put("main.dur", "module app scoped; import left; import right; int main(){ left.Cell<int> c = right.Cell<int>{v:42}; return c.v; }");
    let out = dir.cli("check", false);
    assert!(!out.status.success());
    assert!(String::from_utf8_lossy(&out.stderr).contains("type mismatch"));
}

#[test]
fn template_identifiers_keep_ordinary_flat_record_namespace_rules() {
    for (rest, diagnostic) in [
        (
            "int main(){ int Cell = 1; return Cell; }",
            "binding shadows type name",
        ),
        (
            "int get(int Cell){ return Cell; } int main(){ return 0; }",
            "binding shadows type name",
        ),
        (
            "Cell id<Cell>(Cell x){ return x; } int main(){ return 0; }",
            "shadows a structure",
        ),
    ] {
        let s = format!("struct Cell<T>{{T value;}} {rest}");
        assert!(
            durc::next::check(&s).unwrap_err().contains(diagnostic),
            "{s}"
        );
    }
}
