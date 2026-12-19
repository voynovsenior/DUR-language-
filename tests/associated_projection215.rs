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
            "dur215-assoc-projection-{}-{}",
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
fn flat_projection_normalizes_results_inputs_locals_and_array_leaves() {
    let dir = Project::new();
    dir.put(
        "main.dur",
        "trait Rank {type Out; pure static Self::Out get(Self x);}
         impl Rank for bool {type Out=int64; static int get(bool x){if(x){return 41;}return 0;}}
         <T as Rank>::Out compute<T: Rank<Out=int>>(T x, <T as Rank>::Out offset) {
            <T as Rank>::Out[2] items=[Rank::auto::get(x),offset];
            <T as Rank>::Out combined=items[0]+items[1];
            return combined;
         }
         int main(){return compute(true,1);}",
    );
    dir.run_42();
}

#[test]
fn scoped_nested_standard_types_keep_distinct_same_named_members() {
    let dir = Project::new();
    dir.put(
        "api.dur",
        "module api;
         pub trait Base{type Out;pure static Self::Out read(Self x);}
         pub trait Derived:Base{type Out;pure static Self::Out read(Self x);}",
    );
    dir.put(
        "worker.dur",
        "module worker; import api;
         impl api.Base for int64{type Out=int64;static int read(int x){return x;}}
         impl api.Derived for int{type Out=bool;static bool read(int x){return x==42;}}",
    );
    dir.put(
        "main.dur",
        "module program scoped; import api; import worker;
         pure Result<Option<<T as api.Base>::Out>,<T as api.Derived>::Out>
         pack<T:api.Derived<Out=bool> + api.Base<Out=int>>(T x){
             if(!api.Derived::auto::read(x)){
                 return Result<Option<<T as api.Base>::Out>,<T as api.Derived>::Out>::Err(false);
             }
             Option<<T as api.Base>::Out> value=Option<<T as api.Base>::Out>::Some(api.Base::auto::read(x));
             return Result<Option<<T as api.Base>::Out>,<T as api.Derived>::Out>::Ok(value);
         }
         int main(){
             match(pack(42)){
                 Result::Ok(value)=>{
                     match(value){
                         Option::Some(n)=>{return n;},
                         Option::None=>{return 0;}
                     }
                 },
                 Result::Err(e)=>{return 0;}
             }
         }",
    );
    dir.run_42();
}

#[test]
fn projections_require_the_exact_proof_and_do_not_create_type_argument_inference() {
    let dir = Project::new();
    for (program, expected) in [
        ("trait A{type O;} <T as A>::O f<T:A>(T x){return 0;} int main(){return 0;}", "requires an explicit equality bound"),
        ("trait A{type O;} trait B{type O;} <T as A>::O f<T:A+B<O=int>>(T x){return 0;} int main(){return 0;}", "requires an explicit equality bound"),
        ("trait A{type O;} <Q as A>::O f<T:A<O=int>,Q>(T x,Q y){return 0;} int main(){return 0;}", "requires an explicit equality bound"),
        ("trait A{type O;} <T as A>::O f<T:A<O=int,O=int64>>(T x){return 0;} int main(){return 0;}", "duplicate associated equality"),
        ("trait A{type O;} <T as A>::Z f<T:A<Z=int>>(T x){return 0;} int main(){return 0;}", "undeclared associated type A::Z"),
        ("trait A{type O;} int f<T:A<O=int>>(<T as A>::O x){return x;} int main(){return 0;}", "cannot infer type parameter T"),
        ("trait A{type O;} int f<T:A<O=int>>(T x){return 0;} int main(){<T as A>::O y=0;return y;}", "requires an explicit equality bound"),
        ("trait A{type O;} struct Outside{<T as A>::O v;} int main(){return 0;}", "requires an explicit equality bound"),
        ("trait A{type O;} <T as A>::O f<T:A<O=bool>>(T x){return 0;} int main(){return 0;}", "type mismatch"),
        ("trait A{type O;} impl A for bool{type O=int;} <T as A>::O f<T:A<O=bool>>(T x){return true;} int main(){if(f(true)){return 1;}return 0;}", "does not prove associated equality A::O"),
    ] {
        dir.put("main.dur", program);
        dir.check(expected);
    }
}

#[test]
fn projected_scalars_do_not_bypass_the_visibility_or_direct_import_of_the_proof() {
    let dir = Project::new();
    dir.put(
        "main.dur",
        "module program scoped; trait Hidden{type O;}
         pub <T as Hidden>::O reveal<T:Hidden<O=int>>(T value){return 42;}
         int main(){return 0;}",
    );
    dir.check("public declaration exposes private trait 'Hidden'");

    dir.put("api.dur", "module api; pub trait A{type O;}");
    dir.put("relay.dur", "module relay; import api;");
    dir.put(
        "main.dur",
        "module program scoped; import relay;
         <T as api.A>::O reveal<T:api.A<O=int>>(T value){return 42;}
         int main(){return 0;}",
    );
    dir.check("not directly imported");
}
