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
        ("enum E<T>{Some(Result<Option<T>,ref Bytes>)}", "return 0;", "requires up to 8 bounded Copy payloads with declared type parameters"),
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

#[test]
fn nested_copy_results_and_generic_record_fields_match_through_native_execution() {
    let dir = Fixture::new();
    dir.put(
        "wire.dur",
        r#"
          module wire;
          pub enum Envelope<T> { Empty, Value(Result<Bytes,Option<T>>) }
          pub struct Pair<T> { Result<Bytes,Option<T>> value; string label; }
          pub Pair<int> data() {
              return Pair<int>{value:Result<Bytes,Option<int>>::Ok(bytes_from_hex("2a")), label:"ready"};
          }
          pub Envelope<int> prepare(Pair<int> p) {
              return Envelope<int>::Value(p.value);
          }
        "#,
    );
    dir.put(
        "main.dur",
        r#"
          module app scoped; import wire;
          int decode(wire.Envelope<int> e) {
              match(e) {
                  wire.Envelope<int>::Empty => { return 0; },
                  wire.Envelope<int>::Value(v) => {
                      match(v) {
                          Result::Ok(bytes) => {return bytes_get(bytes,0);},
                          Result::Err(fallback) => {
                              match(fallback) {
                                  Option::None => { return 0; },
                                  Option::Some(n) => { return n; }
                              }
                          }
                      }
                  }
              }
          }
          int main(){
              wire.Pair<int> p=wire.data();
              wire.Pair<int> q=p;
              wire.Envelope<int> e=wire.prepare(q);
              wire.Envelope<int> again=e;
              if (decode(again) != 42) {return 1;}
              return decode(wire.Envelope<int>::Value(Result<Bytes,Option<int>>::Err(Option<int>::Some(42))));
          }
        "#,
    );
    let check = dir.cli("check", false);
    assert_eq!(check.stdout, b"OK\n", "{check:?}");
    let out = dir.cli("run", true);
    assert!(out.status.success(), "{out:?}");
    assert_eq!(out.stdout, b"42\n");
    assert!(!dir.cli("check-deterministic", false).status.success());
}

#[test]
fn wrapped_payloads_reject_wrong_atoms_and_nominal_cycle_paths() {
    for (head, main, reason) in [
        (
            "enum E<T>{V(Option<own Bytes>,T)}",
            "return 0;",
            "bounded Copy payloads",
        ),
        (
            "struct E<T>{Result<T,ref Bytes> a;}",
            "return 0;",
            "bounded Copy shape",
        ),
        ("enum E{V(Option<E>)}", "return 0;", "unsupported payload"),
        (
            "enum E{V(Option<F>)} enum F{V(Result<int,E>)}",
            "return 0;",
            "unsupported payload",
        ),
        ("struct E{Option<E> a;}", "return 0;", "must be scalar"),
        (
            "enum E<T>{V(Option<T>)}",
            "E<int> x=E<int>::V(Option<bool>::Some(false)); return 0;",
            "type mismatch",
        ),
        (
            "struct E<T>{Result<bool,Option<T>> a;}",
            "E<int> x=E<int>{a:Result<bool,Option<bool>>::Err(Option<bool>::None)}; return 0;",
            "initializer",
        ),
    ] {
        let source = format!("{head} int main(){{{main}}}");
        let got = durc::next::check(&source).unwrap_err();
        assert!(
            got.contains(reason),
            "expected {reason:?}, got {got:?}: {source}"
        );
    }
}

#[test]
fn frame_accounting_uses_largest_wrapped_variant_instead_of_slot_arity() {
    let item = |n: usize| format!("{}bool{}", "Option<".repeat(n), ">".repeat(n));
    let payloads = (0..8)
        .map(|j| item(if j == 0 { 14 } else { 15 }))
        .collect::<Vec<_>>()
        .join(",");
    // 1 discriminant + 15 + 7 * 16 payload cells = 128 cells per W.
    // Four locals fit exactly; a fifth exceeds the 512-cell frame cap.
    for n in [4usize, 5] {
        let locals = (0..n)
            .map(|i| format!("W v{i}=W::Empty;"))
            .collect::<String>();
        let src = format!("enum W{{Empty, Value({payloads})}} int main(){{{locals} return 42;}}");
        let out = durc::next::check(&src);
        assert_eq!(out.is_ok(), n == 4, "{out:?}");
        if let Err(why) = out {
            assert!(why.contains("512"), "{why}");
        }
    }
}
