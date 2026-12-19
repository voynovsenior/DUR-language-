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
            "dur215-assoc-equality-{}-{}",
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
fn scoped_equalities_forward_and_resolve_generic_method_inputs_and_outputs() {
    let dir = Project::new();
    dir.put(
        "api.dur",
        "module api;
         pub trait Base{type Input;type Output;
           pure static Self::Output get(Self x, Self::Input arg);
         }
         pub trait Derived:Base{}",
    );
    dir.put(
        "worker.dur",
        "module worker; import api;
         impl api.Base for int64{
             type Output = bool;
             type Input = int64;
             static bool get(int x,int arg){return x==arg;}
         }
         impl api.Derived for int{}",
    );
    dir.put(
        "main.dur",
        "module app scoped; import api; import worker;
         pure bool read<T:api.Base<Input=int,Output=bool>>(T x){return api.Base::auto::get(x,42);}
         bool forward<T:api.Derived + api.Base<Output=bool,Input=int64>>(Option<T> x){
             match(x){
                 Option::Some(v)=>{return read(v);},
                 Option::None=>{return false;}
             }
         }
         int main(){if(forward(Option<int>::Some(42))){return 42;}return 0;}",
    );
    dir.run_42();
}

#[test]
fn equality_preserves_distinct_concrete_results_and_trait_identities() {
    let dir = Project::new();
    dir.put(
        "main.dur",
        "trait Rank {type Out; pure static Self::Out get(Self x);}
         trait Other {type Out; pure static Self::Out get(Self x);}
         impl Rank for int{type Out=bool; static bool get(int x){return x==42;}}
         impl Rank for bool{type Out=int; static int get(bool x){if(x){return 42;}return 0;}}
         impl Other for int{type Out=int; static int get(int x){return x;}}
         bool first<T:Rank<Out=bool> + Other<Out=int>>(T x){
             return Other::auto::get(x)==42 && Rank::auto::get(x);
         }
         int second<T:Rank<Out=int>>(T x){return Rank::auto::get(x);}
         int main(){return second(first(42));}",
    );
    dir.run_42();
}

#[test]
fn absent_false_conflicting_or_misplaced_equalities_are_rejected_without_tools() {
    let dir = Project::new();
    for (program, expected) in [
        ("trait A{type O;pure static Self::O get(Self x);} int f<T:A>(T x){return A::auto::get(x);} int main(){return 0;}", "requires a concrete receiver or proven equality"),
        ("trait A{type O;pure static Self::O get(Self x);} trait B{type O;} int f<T:A+B<O=int>>(T x){return A::auto::get(x);} int main(){return 0;}", "requires a concrete receiver or proven equality"),
        ("trait A{type O;} trait B:A{} int f<T:B<O=int>>(T x){return 0;} int main(){return 0;}", "undeclared associated type B::O"),
        ("trait A{type O;} int f<T:A<O=int,O=int64>>(T x){return 0;} int main(){return 0;}", "duplicate associated equality"),
        ("trait A{type O;} int f<T:A<O=int,O=bool>>(T x){return 0;} int main(){return 0;}", "duplicate associated equality"),
        ("trait A{type O;} int f<T:A<O=Bytes>>(T x){return 0;} int main(){return 0;}", "requires int, bool or float64"),
        ("trait A{type O;} impl A for int{type O=bool;} int f<T:A<O=int>>(T x){return 0;} int main(){return f(1);}", "does not prove associated equality A::O"),
        ("trait A{type O;} int f<T:A<O=int>>(T x){return 0;} int relay<T:A>(T x){return f(x);} int main(){return 0;}", "does not prove associated equality A::O"),
        ("trait A{type O;} int f<T:A<O=int>>(T x){return 0;} int relay<T:A<O=bool>>(T x){return f(x);} int main(){return 0;}", "does not prove associated equality A::O"),
        ("trait A{type O; static Self::O read(Self x);} int f<T:A<O=int>>(T x){return A::auto::read(x);} int main(){return 0;}", "abstract receiver requires a pure static method"),
        ("trait A{type O; pure static int read(Self x,Self::O other);} int f<T:A<O=bool>>(T x){return A::auto::read(x,1);} int main(){return 0;}", "type mismatch"),
        ("trait A{type O;} struct S<T:A<O=int>>{T x;} int main(){return 0;}", "unbounded type parameters"),
    ] {
        dir.put("main.dur", program);
        dir.check(expected);
    }
}

#[test]
fn associated_equality_limits_are_exact_and_binding_does_not_infer_the_argument_type() {
    let dir = Project::new();
    for count in [8, 9] {
        let mut body = String::new();
        let mut bound = Vec::new();
        for i in 0..count {
            body.push_str(&format!("type Item{i};"));
            bound.push(format!("Item{i}=int"));
        }
        dir.put(
            "main.dur",
            &format!(
                "trait A{{{body}}} int f<T:A<{}>>(T x){{return 0;}} int main(){{return 0;}}",
                bound.join(",")
            ),
        );
        dir.check(if count == 8 {
            "OK"
        } else {
            "maximum 8 associated equalities per bound"
        });
    }
    dir.put(
        "main.dur",
        "trait A{type O;} int f<T:A<O=int>>(int x){return 0;} int main(){return 0;}",
    );
    dir.check("cannot infer type parameter T");
}
