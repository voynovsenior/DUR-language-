#![forbid(unsafe_code)]

use std::{
    fs,
    path::PathBuf,
    process::{Command, Output},
    sync::atomic::{AtomicUsize, Ordering},
};

static NEXT: AtomicUsize = AtomicUsize::new(0);

struct Project(PathBuf);
impl Project {
    fn new() -> Self {
        let path = std::env::temp_dir().join(format!(
            "dur215-static-pure-{}-{}",
            std::process::id(),
            NEXT.fetch_add(1, Ordering::Relaxed)
        ));
        fs::create_dir(&path).unwrap();
        Self(path)
    }
    fn put(&self, name: &str, source: &str) {
        fs::write(self.0.join(name), source).unwrap();
    }
    fn cli(&self, operation: &str, tools: bool) -> Output {
        let mut cmd = Command::new(env!("CARGO_BIN_EXE_dur-next"));
        cmd.arg(operation).arg(self.0.join("main.dur"));
        if !tools {
            cmd.env("PATH", self.0.join("no-tools"));
        }
        cmd.output().unwrap()
    }
    fn fail(&self, operation: &str, expected: &str) {
        let out = self.cli(operation, false);
        assert!(!out.status.success(), "{out:?}");
        let mut diagnostic = String::from_utf8_lossy(&out.stderr).into_owned();
        diagnostic.push_str(&String::from_utf8_lossy(&out.stdout));
        assert!(diagnostic.contains(expected), "{expected}: {diagnostic}");
    }
}
impl Drop for Project {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

#[test]
fn scoped_pure_static_uses_selected_implementation_and_runs() {
    let dir = Project::new();
    dir.put(
        "api.dur",
        "module api; pure int increment(int x){return x + 1;}
         pub trait Count { type Value;
            pure static Self::Value total(Self x) { return Count::Self::some(x); }
            pure static Self::Value some(Self x);
         }",
    );
    dir.put(
        "worker.dur",
        "module worker; import api;
         int helper(int v) { return v + 1; }
         impl api.Count for int64 {
             type Value = int;
             static int some(int x) { return helper(x); }
         }",
    );
    dir.put(
        "main.dur",
        "module app scoped; import api; import worker;
         pure int main(){return api.Count::int::total(41);}",
    );
    let check = dir.cli("check", false);
    assert!(check.status.success(), "{check:?}");
    assert_eq!(check.stdout, b"OK\n");
    let run = dir.cli("run", true);
    assert!(run.status.success(), "{run:?}");
    assert_eq!(run.stdout, b"42\n");

    dir.put(
        "worker.dur",
        "module worker; import api;
         int helper(int v) { if(false){return print_text(\"x\");} return v; }
         impl api.Count for int64 {
             type Value = int;
             static int some(int x) { return helper(x); }
         }",
    );
    // The effectful override is invalid even when the caller uses neither method.
    dir.put(
        "main.dur",
        "module app scoped; import api; import worker; int main(){return 0;}",
    );
    dir.fail("check", "console output (print_text)");
    dir.fail("emit-rust", "console output (print_text)");
    dir.fail("check-json", "DUR-E-TYPE");
}

#[test]
fn a_pure_inherited_default_checks_transitive_effects_of_unannotated_override() {
    let dir = Project::new();
    dir.put(
        "main.dur",
        "trait Count { pure static int total(Self x){return Count::Self::read(x);}
           static int read(Self x); }
         impl Count for int { static int read(int x){
            if(store_exists(\"k\")){return x;} return 0;
         } }
         int main(){return 0;}",
    );
    dir.fail(
        "check",
        "pure function @Count::int::total has external effect",
    );
    dir.fail(
        "check",
        "@Count::int::read -> storage inspection (store_exists)",
    );

    dir.put(
        "main.dur",
        "trait Count { static int total(Self x){return Count::Self::read(x);}
           static int read(Self x); }
         impl Count for int { static int read(int x){
            if(store_exists(\"k\")){return x;} return 0;
         } }
         int main(){return 0;}",
    );
    assert!(dir.cli("check", false).status.success());
}

#[test]
fn dormant_defaults_cannot_hide_undeclared_calls_wrong_arity_or_direct_effects() {
    let dir = Project::new();
    for (definition, expected) in [
        ("trait R{static int use(Self x){if(false){return R::Self::bad(x);}return 0;}}", "undeclared static method R::bad"),
        ("trait R{static int use(Self x){return R::Self::go();} static int go(Self x);}", "wrong number of arguments for R::go: expected 1, found 0"),
        ("trait R{static int use(Self x){return R::int::go();} static int go(Self x);}", "wrong number of arguments for R::go: expected 1, found 0"),
        ("trait R{pure static int use(Self x){if(false){return print_text(\"x\");}return 0;}}", "pure R::use default has external effect: console output"),
        ("trait Parent{static int go(Self x);} trait R:Parent {static int use(Self x){return R::Self::go(x);}}", "undeclared static method R::go"),
        ("trait R{static int use(Self x){return R::Self::bad(x);}} impl R for int{static int use(int x){return x;}}", "undeclared static method R::bad"),
    ] {
        dir.put("main.dur", &format!("{definition} int main(){{return 0;}}"));
        dir.fail("check", expected);
    }
    // Type-check the template only for each inherited scalar implementation.
    dir.put(
        "main.dur",
        "trait R{pure static Self ok(Self x){return 1;}} int main(){return 0;}",
    );
    assert!(dir.cli("check", false).status.success());
    dir.put(
        "main.dur",
        "trait R{pure static Self ok(Self x){return 1;}} impl R for bool{} int main(){return 0;}",
    );
    dir.fail("check", "type mismatch");
}

#[test]
fn dormant_pure_defaults_check_declared_exclusive_receiver_edges() {
    let dir = Project::new();
    let reader = "trait Reader{static int take(mut ref Self x);}
                  impl Reader for int{static int take(mut ref int x){return *x;}}";
    // The effect is determined solely by Reader::take's signature, not by whether
    // Route has an implementation, or whether the selected Reader body mutates x.
    for extra in ["", "impl Route for int{static int calc(int n){return n;}}"] {
        dir.put("main.dur", &format!(
            "trait Route{{pure static int calc(Self n){{mut int x=42;
             if(false){{return Reader::int::take(mut ref x);}}return x;}}}}
             {reader} {extra} int main(){{return 42;}}"
        ));
        dir.fail("check", "Reader::take -> exclusive reference parameter");
        dir.fail("check-json", "DUR-E-TYPE");
        dir.fail("emit-rust", "Reader::take -> exclusive reference parameter");
    }
    for (contract, borrow, mutability) in [("pure ", "ref", ""), ("", "mut ref", "mut ")] {
        dir.put("main.dur", &format!(
            "trait Reader{{static int take({borrow} Self x);}}
             impl Reader for int{{static int take({borrow} int x){{return *x;}}}}
             trait Route{{{contract}static int calc(Self n){{{mutability}int x=42;
             return Reader::int::take({borrow} x);}}}}
             impl Route for int{{}} int main(){{return Route::int::calc(0);}}"
        ));
        let out = dir.cli("check", false);
        assert!(out.status.success(), "{out:?}");
        let out = dir.cli("run", true);
        assert!(out.status.success(), "{out:?}");
        assert_eq!(out.stdout, b"42\n");
    }
}
