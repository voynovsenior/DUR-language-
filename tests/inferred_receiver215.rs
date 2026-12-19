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
            "dur215-inferred-receiver-{}-{}",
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
fn scoped_inference_chooses_exact_associated_types_and_concrete_defaults() {
    let dir = Project::new();
    dir.put(
        "api.dur",
        "module api; pub trait Count { type Out;
            pure static Self::Out get(Self x);
            pure static Self::Out wrapped(Self x){return Count::auto::get(x);}
         }",
    );
    dir.put(
        "worker.dur",
        "module worker; import api;
         impl api.Count for int64 { type Out = bool; static bool get(int x){return x == 41;} }
         impl api.Count for bool { type Out = float64; static float64 get(bool x){if(x){return 1.5;}return 0.0;} }
         impl api.Count for float64 { type Out = int; static int get(float64 x){if(x>0.0){return 41;}return 0;} }",
    );
    dir.put(
        "main.dur",
        "module root scoped; import api; import worker;
         pure int main(){return api.Count::auto::wrapped(api.Count::auto::wrapped(api.Count::auto::wrapped(41))) + 1;}",
    );
    dir.run_42();
}

#[test]
fn bounded_abstract_dispatch_resolves_self_and_supertrait_forwarding() {
    let dir = Project::new();
    dir.put(
        "main.dur",
        "trait Item { pure static Self op(Self x, Self backup, bool choose); }
         trait Derived: Item{}
         impl Item for int{ static int op(int x, int backup, bool choose){if(choose){return x+1;}return backup;} }
         impl Item for bool{ static bool op(bool x, bool backup, bool choose){if(choose){return x;}return backup;} }
         impl Derived for int64{} impl Derived for bool{}
         T invoke<T: Derived>(T x, T other){return Item::auto::op(x,other,true);}
         pure int main(){if(invoke(true,false)){return invoke(41,0);}return 0;}",
    );
    dir.run_42();
}

#[test]
fn receiver_and_arguments_are_evaluated_once_in_source_order() {
    let dir = Project::new();
    dir.put(
        "main.dur",
        "trait Pair{static int op(Self x,int y);}
         impl Pair for int{static int op(int x,int y){return x*2+y;}}
         int tick(mut ref int x){*x=*x+1;return *x;}
         int main(){
             mut int n=0;
             int result=Pair::auto::op(tick(mut ref n), tick(mut ref n));
             if(n==2){return result+38;}
             return 0;
         }",
    );
    dir.run_42();
}

#[test]
fn inferred_dispatch_protects_bounds_types_purity_and_recursion_without_tools() {
    let dir = Project::new();
    for (program, expected) in [
        ("trait A{pure static int m(Self x);} int main(){return A::auto::m(1);}", "no implementation for receiver Int"),
        ("trait A{pure static int m(Self x);} int main(){return A::auto::m(\"x\");}", "receiver requires int, bool, or float64"),
        ("trait A{pure static int m(Self x);} int main(){return A::auto::m();}", "wrong number of arguments"),
        ("trait A{pure static int m(Self x);} int main(){return A::auto::missing(1);}", "undeclared static method A::missing"),
        ("trait A{pure static int m(Self x,bool b);} impl A for int{static int m(int x,bool b){return x;}} int main(){return A::auto::m(1,2);}", "type mismatch"),
        ("trait A{pure static int m(Self x);} int g<T>(T x){return A::auto::m(x);} int main(){return 0;}", "does not satisfy marker trait A"),
        ("trait A{static int m(Self x);} int g<T:A>(T x){return A::auto::m(x);} int main(){return 0;}", "abstract receiver requires a pure static method"),
        ("trait A{type R;pure static Self::R m(Self x);} int g<T:A>(T x){return A::auto::m(x);} int main(){return 0;}", "associated type requires a concrete receiver"),
        ("trait A{pure static Self m(Self x,Self y);} T g<T:A>(T x){return A::auto::m(x,5);} int main(){return 0;}", "type mismatch"),
        ("trait A{static int m(Self x);} impl A for int{static int m(int x){return print_text(\"x\");}} pure int main(){return A::auto::m(1);}", "console output (print_text)"),
        ("trait A{pure static int m(Self x);} impl A for int{static int m(int x){return loop_it(x);}} int loop_it<T:A>(T x){return A::auto::m(x);} int main(){return 0;}", "recursive call cycle"),
    ] {
        dir.put("main.dur", program);
        dir.check(expected);
    }
}

#[test]
fn parent_and_child_same_named_members_do_not_alias_in_native_dispatch() {
    let dir = Project::new();
    dir.put(
        "main.dur",
        "trait Parent{type Out; pure static Self::Out get(Self x);}
         trait Child:Parent{type Out; pure static Self::Out get(Self x);}
         impl Parent for int{type Out=bool; static bool get(int x){return x==1;}}
         impl Child for int{type Out=int; static int get(int x){return x+1;}}
         int main(){if(Parent::auto::get(1)){return Child::auto::get(41);}return 0;}",
    );
    dir.run_42();
}
