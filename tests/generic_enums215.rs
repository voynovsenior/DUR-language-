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
            "dur215-generic-enum-{}-{}",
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
fn cli_compiles_cross_module_generic_tags_and_exhaustive_matches() {
    let dir = Fixture::new();
    dir.put(
        "api.dur",
        r#"
          module api;
          pub enum Reply<T,U> { Empty, Value(T), Both(T,U), }
          pub Reply<int64,bool> produce() { return Reply<int,bool>::Both(40,true); }
        "#,
    );
    dir.put(
        "main.dur",
        r#"
          module app scoped; import api;
          int decode(api.Reply<int,bool> r) {
              match (r) {
                  api.Reply<int,bool>::Empty => { return 0; },
                  api.Reply<int,bool>::Value(n) => { return n; },
                  api.Reply<int,bool>::Both(n, ok) => {
                      if (ok) { return n; }
                      return 0;
                  }
              }
          }
          int main() {
              api.Reply<float64,int> other = api.Reply<float64,int64>::Value(1.0);
              match (other) {
                  api.Reply<float64,int>::Empty => { return 0; },
                  api.Reply<float64,int>::Value(f) => {
                      if (f == 1.0) { return decode(api.produce()) + decode(api.Reply<int,bool>::Value(2)); }
                      return 0;
                  },
                  api.Reply<float64,int>::Both(f,n) => { return n; },
              }
          }
        "#,
    );
    let check = dir.cli("check", false);
    assert!(check.status.success(), "{check:?}");
    assert_eq!(check.stdout, b"OK\n");

    let out = dir.cli("run", true);
    assert!(out.status.success(), "{out:?}");
    assert_eq!(out.stdout, b"42\n");

    let emitted = dir.cli("emit-rust", false);
    assert!(emitted.status.success(), "{emitted:?}");
    assert_eq!(emitted.stdout, dir.cli("emit-rust", false).stdout);
    assert!(!dir.cli("check-deterministic", false).status.success());
}

#[test]
fn wrong_shape_payload_or_instance_cannot_be_used() {
    let e = "enum E<T> { Empty, Some(T) }";
    for (definition, main, reason) in [
        ("enum E<T>{None}", "return 0;", "unused generic enum type parameter"),
        ("enum E<T>{Some(Option<T>)}", "return 0;", "requires up to 8 scalar or declared type parameters"),
        ("enum E<T>{Some(T),Some(T)}", "return 0;", "duplicate enum variant"),
        ("enum E<T,U,V>{Some(T,U,V)}", "return 0;", "one or two"),
        (e, "E<int> x = E<int>::Some(false); return 0;", "type mismatch"),
        (e, "E<int> x = E<bool>::Empty; return 0;", "type mismatch"),
        (e, "E<int> x = E<int>::Some(1, 2); return 0;", "arity"),
        (e, "E<int> x = E<int>::Absent; return 0;", "unknown variant"),
        (e, "E<bool> x = E<bool>::Empty; match(x){ E<int>::Empty=>{return 0;}, E<bool>::Some(v)=>{return 1;} }", "wrong enum"),
        (e, "E<int> x = E<int>::Empty; match(x){ E<int>::Empty=>{return 0;} }", "non-exhaustive"),
        (e, "E<int> x = E<int>::Empty; match(x){ E<int>::Empty=>{return 0;}, E<int>::Some(v)=>{return 1;}, E<int>::Some(w)=>{return 2;} }", "duplicate match arm"),
        (e, "int E = 1; return E;", "binding shadows type name"),
        ("enum E<T>{Some(T)} struct E<U>{ U x; }", "return 0;", "duplicate generic enum declaration"),
    ] {
        let source = format!("{definition} int main(){{{main}}}");
        let got = durc::next::check(&source).unwrap_err();
        assert!(got.contains(reason), "expected {reason:?}, got {got:?}: {source}");
    }
}

#[test]
fn scoped_visibility_and_nominal_identity_apply_to_patterns_and_values() {
    let dir = Fixture::new();
    dir.put(
        "left.dur",
        "module left; enum Cell<T>{Some(T)} pub Cell<int> get(){return Cell<int>::Some(42);}",
    );
    dir.put(
        "main.dur",
        "module app scoped; import left; int main(){return 0;}",
    );
    let out = dir.cli("check", false);
    assert!(!out.status.success());
    assert!(String::from_utf8_lossy(&out.stderr).contains("exposes private"));

    dir.put("left.dur", "module left; pub enum Cell<T>{Some(T)}");
    dir.put("right.dur", "module right; pub enum Cell<T>{Some(T)}");
    dir.put("main.dur", "module app scoped; import left; import right; int main(){ left.Cell<int> c = right.Cell<int>::Some(42); return 0; }");
    let out = dir.cli("check", false);
    assert!(!out.status.success());
    assert!(String::from_utf8_lossy(&out.stderr).contains("type mismatch"));

    dir.put("main.dur", "module app scoped; import left; import right; int main(){ left.Cell<int> c = left.Cell<int>::Some(42); match(c) {right.Cell<int>::Some(n)=>{return n;} } }");
    let out = dir.cli("check", false);
    assert!(!out.status.success());
    assert!(String::from_utf8_lossy(&out.stderr).contains("wrong enum"));
}
