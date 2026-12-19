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
            "dur215-borrowed-receiver-{}-{}",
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
fn scoped_defaults_overrides_and_associated_results_use_exact_borrow_kinds() {
    let dir = Project::new();
    dir.put(
        "api.dur",
        "module api;
         pub trait Scalar {
            type Output;
            pure static Self::Output get(ref Self cell);
            static Self bump(mut ref Self cell);
            pure static Self::Output forward(ref Self cell) {
                return Scalar::auto::get(cell);
            }
         }",
    );
    dir.put(
        "worker.dur",
        "module worker; import api;
         impl api.Scalar for int64 {
             type Output = int;
             static int get(ref int x){return *x;}
             static int bump(mut ref int x){*x=*x+1;return *x;}
         }
         impl api.Scalar for bool {
             type Output = int;
             static int get(ref bool x){if(*x){return 1;}return 0;}
             static bool bump(mut ref bool x){*x=!*x;return *x;}
         }",
    );
    dir.put(
        "main.dur",
        "module app scoped; import api; import worker;
         pure int read(ref int x){return api.Scalar::int::forward(x);}
         int bump_twice(mut ref int x){
             int first=api.Scalar::auto::bump(mut ref x);
             return api.Scalar::int::bump(x);
         }
         int main(){
             mut int n=39;
             mut bool b=false;
             int final=bump_twice(mut ref n);
             bool changed=api.Scalar::auto::bump(mut ref b);
             if(changed){return read(ref n)+api.Scalar::auto::forward(ref b);}
             return 0;
         }",
    );
    dir.run_42();
}

#[test]
fn disjoint_record_fields_and_inherited_exclusive_body_work_without_copying() {
    let dir = Project::new();
    dir.put(
        "main.dur",
        "struct Pair{int left;int right;}
         trait Counter{
             pure static int get(ref Self x){return *x;}
             static int bump(mut ref Self x){*x=*x+1;return *x;}
         }
         impl Counter for int{}
         int main(){
             mut Pair p=Pair{left:1,right:40};
             ref int l=ref p.left;
             int right=Counter::auto::bump(mut ref p.right);
             return Counter::auto::get(l)+right;
         }",
    );
    dir.run_42();
}

#[test]
fn later_argument_cannot_mutate_the_still_borrowed_receiver_place() {
    let dir = Project::new();
    for target in ["Counter::auto::get", "Counter::int::get"] {
        dir.put(
            "main.dur",
            &format!(
                "trait Counter{{pure static int get(ref Self x,int y){{return *x+y;}}}}
                 impl Counter for int{{}}
                 int mutate(mut ref int x){{*x=0;return *x;}}
                 int main(){{mut int n=42;return {target}(ref n,mutate(mut ref n));}}"
            ),
        );
        let out = dir.cli("check-json", false);
        assert!(!out.status.success(), "{out:?}");
        assert!(String::from_utf8_lossy(&out.stdout).contains("DUR-E-OWNERSHIP"));
    }
}

#[test]
fn inferred_and_explicit_dispatch_reject_missing_borrow_permission_wrong_type_and_effects() {
    let dir = Project::new();
    for (program, expected) in [
        ("trait A{pure static int take(ref Self x){return *x;}} impl A for int{} int main(){return A::auto::take(1);}", "type mismatch"),
        ("trait A{static int take(mut ref Self x){return *x;}} impl A for int{} int main(){int x=0;return A::auto::take(ref x);}", "type mismatch"),
        ("trait A{static int take(mut ref Self x){return *x;}} impl A for int{} int main(){int x=0;return A::auto::take(mut ref x);}", "requires a mutable scalar binding"),
        ("trait A{pure static int take(ref Self x){return *x;}} impl A for int{} int main(){mut int x=0;return A::int::take(mut ref x);}", "type mismatch"),
        ("trait A{static int take(Self x){return 0;}} impl A for int{} int main(){int x=0;return A::auto::take(ref x);}", "type mismatch"),
        ("trait A{pure static int take(mut ref Self x); } int main(){return 0;}", "pure static method cannot have an exclusive receiver"),
        ("trait A{static int take(mut ref Self x){return *x;}} impl A for int{} pure int main(){mut int x=0;return A::auto::take(mut ref x);}", "exclusive reference parameter"),
        ("trait A{static int take(ref Self x){return 0;}} impl A for float64{} int main(){return 0;}", "receiver requires int or bool target"),
        ("trait A{static int take(ref Self x);} impl A for int{static int take(mut ref int x){return *x;}} int main(){return 0;}", "signature mismatch"),
        ("trait A{pure static int take(ref Self x);} int f<T:A>(T x){return A::auto::take(x);} int main(){return 0;}", "borrowed static method requires ref int or ref bool"),
        ("trait A{static ref int take(ref Self x);} int main(){return 0;}", "unsupported static method result type"),
    ] {
        dir.put("main.dur", program);
        dir.check(expected);
    }
}
