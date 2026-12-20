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
            "dur215-explicit-generic-call-{}-{}",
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
    fn check(&self, expected: &str) {
        let out = self.cli("check", false);
        if expected == "OK" {
            assert!(out.status.success(), "{out:?}");
            assert_eq!(out.stdout, b"OK\n");
        } else {
            assert!(!out.status.success(), "{out:?}");
            let diagnostic = String::from_utf8_lossy(&out.stderr);
            assert!(diagnostic.contains(expected), "{expected}: {diagnostic}");
        }
    }
    fn run_42(&self) {
        self.check("OK");
        let run = self.cli("run", true);
        assert!(run.status.success(), "{run:?}");
        assert_eq!(run.stdout, b"42\n");
    }
}
impl Drop for Project {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

#[test]
fn scoped_explicit_calls_mix_linked_and_lexical_projection_proofs() {
    let dir = Project::new();
    dir.put(
        "codec.dur",
        "module codec;
         pub trait Scalar{type Out;pure static Self::Out get(Self x);}
         impl Scalar for bool{type Out=int64;static int get(bool b){if(b){return 42;}return 0;}}
         impl Scalar for int64{type Out=bool;static bool get(int x){return x==1;}}",
    );
    dir.put(
        "helpers.dur",
        "module helpers;
         pub pure T keep<T,U>(T x,Option<U> proof){return x;}",
    );
    dir.put(
        "main.dur",
        "module root scoped;import codec;import helpers;
         pure int read<T:codec.Scalar<Out=int>>(T x){
             return helpers.keep::<<T as codec.Scalar>::Out,<int64 as codec.Scalar>::Out>(
                 codec.Scalar::auto::get(x),Option<bool>::Some(true));
         }
         int main(){return read::<bool>(true);}",
    );
    dir.run_42();
}

#[test]
fn explicit_calls_preserve_scalar_return_borrow_origin_and_live_loan_conflicts() {
    let dir = Project::new();
    let head = "ref int keep<T>(ref int x,T tag) from x {return x;}";
    dir.put(
        "main.dur",
        &format!(
            "{head} int main(){{int x=42;ref int alias=keep::<bool>(ref x,true);return *alias;}}"
        ),
    );
    dir.run_42();
    dir.put(
        "main.dur",
        &format!("{head} int main(){{mut int x=42;ref int alias=keep::<int64>(ref x,0);x=0;return *alias;}}"),
    );
    let out = dir.cli("check-json", false);
    assert!(!out.status.success(), "{out:?}");
    assert!(String::from_utf8_lossy(&out.stdout).contains("DUR-E-OWNERSHIP"));
}

#[test]
fn explicit_arguments_do_not_bypass_types_proofs_effects_or_generic_budgets() {
    let dir = Project::new();
    for (program, expected) in [
        ("T id<T>(T x){return x;} int main(){return id::<bool>(42);}", "type mismatch"),
        ("T id<T>(T x){return x;} int main(){return id::<int,bool>(42);}", "wrong number of explicit type arguments"),
        ("T id<T,U>(T x,U y){return x;} int main(){return id::<int>(42,true);}", "wrong number of explicit type arguments"),
        ("int f(int x){return x;} int main(){return f::<int>(42);}", "explicit type arguments require a generic function"),
        ("int main(){return bytes_len::<int>(bytes_from_hex(\"\"));}", "explicit type arguments require a generic function"),
        ("int main(){return main::<int>();}", "entry point"),
        ("T id<T>(T x){return x;} int main(){int id=42;return id::<int>(42);}", "local binding is not callable"),
        ("trait Ready{} int f<T:Ready>(T x){return 0;}int main(){return f::<int>(42);}", "does not satisfy marker trait Ready"),
        ("trait A{type O;} impl A for int{type O=bool;} int f<T:A<O=int>>(T x){return 0;}int main(){return f::<int>(42);}", "does not prove associated equality A::O"),
        ("trait A{type O;} T id<T>(T x){return x;}int main(){return id::<<int as A>::O>(42);}", "no linked impl of A for int"),
        ("trait A{type O;} T id<T>(T x){return x;}int f<T:A>(T x){return id::<<T as A>::O>(42);}int main(){return 0;}", "requires an explicit equality bound"),
        ("int recur<T>(T x){return recur::<int>(42);}int main(){return 0;}", "recursive call cycle"),
        ("int f<T>(T x){return print_text(\"x\");} pure int main(){return f::<int>(42);}", "console output (print_text)"),
        ("T id<T>(T x){return x;} int main(){return id::<Bytes>(42);}", "generic type arguments must be ordinary scalars"),
        ("T id<T>(T x){return x;} int main(){return id::<int,int,int,int,int,int,int,int,int>(42);}", "maximum eight explicit generic type arguments"),
        ("T id<T>(T x){return x;} trait S{static int f(Self x){return id::<int>(42);}} int main(){return 0;}", "not supported in trait defaults"),
    ] {
        dir.put("main.dur", program);
        dir.check(expected);
    }
}

#[test]
fn scoped_call_and_associated_proof_require_their_own_direct_imports() {
    let dir = Project::new();
    dir.put(
        "codec.dur",
        "module codec; pub trait Codec{type Out;} impl Codec for int{type Out=int;}",
    );
    dir.put(
        "helper.dur",
        "module helper; pub T keep<T>(T x){return x;} T hidden<T>(T x){return x;}",
    );
    dir.put("relay.dur", "module relay; import codec; import helper;");
    for (program, expected) in [
        ("module root scoped; import relay; import helper; int main(){return helper.keep::<<int as codec.Codec>::Out>(42);}", "not directly imported"),
        ("module root scoped; import relay; import codec; int main(){return helper.keep::<<int as codec.Codec>::Out>(42);}", "not directly imported"),
        ("module root scoped; import codec; import helper; int main(){return helper.hidden::<<int as codec.Codec>::Out>(42);}", "function 'helper.hidden' is private"),
    ] {
        dir.put("main.dur", program);
        dir.check(expected);
    }
}

#[test]
fn shift_pairs_and_associated_nominal_angles_remain_distinct() {
    let dir = Project::new();
    dir.put(
        "main.dur",
        "trait A{type O;} impl A for int{type O=int;}
         struct Cell<T>{T item;}
         int main(){
             Cell<int> src=Cell<<int as A>::O>{item:21};
             int n=1;
             return src.item<<n;
         }",
    );
    dir.run_42();
    dir.put(
        "main.dur",
        "int main(){ int a=1; return a< /* split */ <2; }",
    );
    dir.check("expected expression");
}
