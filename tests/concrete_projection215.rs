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
            "dur215-concrete-projection-{}-{}",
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
fn flat_projections_resolve_before_native_types_and_standard_constructors() {
    let dir = Project::new();
    dir.put(
        "main.dur",
        "trait Item{type V;pure static Self::V get(Self x);}
         impl Item for bool{type V=int; static int get(bool x){if(x){return 41;}return 0;}}
         impl Item for int64{type V=bool; static bool get(int x){return x==1;}}
         impl Item for float64{type V=int; static int get(float64 x){if(x>0.0){return 1;}return 0;}}
         Result<Option<<bool as Item>::V>,<int as Item>::V> make(<int64 as Item>::V accept){
             if(!accept){return Result<Option<<bool as Item>::V>,<int64 as Item>::V>::Err(false);}
             <bool as Item>::V[2] x=[Item::auto::get(accept),Item::auto::get(1.0)];
             return Result<Option<<bool as Item>::V>,<int as Item>::V>::Ok(
                 Option<<float64 as Item>::V>::Some(x[0]+x[1]));
         }
         int main(){
             match(make(Item::auto::get(1))){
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
fn scoped_projection_uses_distinct_trait_identity_and_impl_in_a_linked_module() {
    let dir = Project::new();
    dir.put("one.dur", "module one; pub trait Cell{type Out;}");
    dir.put("two.dur", "module two; pub trait Cell{type Out;}");
    dir.put(
        "providers.dur",
        "module providers; import one; import two;
         impl one.Cell for int64{type Out=bool;}
         impl two.Cell for int{type Out=int64;}",
    );
    dir.put(
        "api.dur",
        "module api; import one; import two;
         pub pure <int as two.Cell>::Out read(<int as one.Cell>::Out flag){
             if(flag){return 42;}return 0;
         }",
    );
    dir.put(
        "main.dur",
        "module root scoped; import api; import providers; int main(){return api.read(true);}",
    );
    dir.run_42();

    dir.put(
        "main.dur",
        "module root scoped; import api; int main(){return api.read(true);}",
    );
    dir.check("concrete projection has no linked impl");

    dir.put(
        "main.dur",
        "module root scoped; import api; import providers;
         int main(){<int as one.Cell>::Out flag=true;return api.read(flag);}",
    );
    dir.check("not directly imported");

    dir.put(
        "main.dur",
        "module root scoped; import api; import providers; import one;
         impl one.Cell for int{type Out=bool;}
         int main(){return api.read(true);}",
    );
    dir.check("concrete projection has conflicting impls");
}

#[test]
fn missing_ambiguous_malformed_or_wrong_exact_projections_fail_closed() {
    let dir = Project::new();
    for (program, expected) in [
        ("trait A{type O;} <int as A>::O f(){return 0;}int main(){return 0;}", "no linked impl of A for int"),
        ("trait A{type O;} impl A for bool{type O=int;} <int as A>::O f(){return 0;}int main(){return 0;}", "no linked impl of A for int"),
        ("trait A{type O;} impl A for int{} <int as A>::O f(){return 0;}int main(){return 0;}", "missing associated type binding A::O"),
        ("trait A{type O;} impl A for int{type O=int;} impl A for int64{type O=int;} <int as A>::O f(){return 0;}int main(){return 0;}", "conflicting impls of A for int"),
        ("trait A{type O;} impl A for int{type O=int;type O=int;} <int as A>::O f(){return 0;}int main(){return 0;}", "duplicate associated type binding"),
        ("trait A{type O;} impl A for int{type O=int;} <int as A>::Missing f(){return 0;}int main(){return 0;}", "undeclared associated type A::Missing"),
        ("trait A{type O; static int compute(Self x);} impl A for int{type O=int;} <int as A>::O f(){return 0;}int main(){return 0;}", "missing static method"),
        ("trait A{type O;} impl A for int{type O=bool;} <int as A>::O f(){return 0;}int main(){return 0;}", "type mismatch"),
        ("trait A{type O;static int compute(Self x){<int as A>::O item=0;return item;}} int main(){return 0;}", "concrete associated projections require an ordinary function or data declaration"),
        ("trait A{type O;} impl A for int{type O=<int as A>::O;} int main(){return 0;}", "concrete associated projections require an ordinary function or data declaration"),
    ] {
        dir.put("main.dur", program);
        dir.check(expected);
    }
    dir.put(
        "main.dur",
        "module root scoped; trait Hidden {type O;} impl Hidden for int{type O=int;}
         pub <int as Hidden>::O f(){return 42;} int main(){return 0;}",
    );
    dir.check("public declaration exposes private trait");
}

#[test]
fn recursive_copy_tuple_positions_normalize_exact_concrete_members() {
    let dir = Project::new();
    let definitions = "trait Value{type Out;}
        impl Value for int{type Out=bool;}
        impl Value for bool{type Out=int;}";
    let program = format!("{definitions}
        Tuple<<int as Value>::Out,Tuple<<bool as Value>::Out>> pair(){{
            return (true,(42,));
        }}
        int read(Tuple<bool,Tuple<<bool as Value>::Out>> arg){{
            Tuple<<bool as Value>::Out> inner = arg.1;
            if(arg.0){{return inner.0;}}return 0;
        }}
        int main(){{return read(pair());}}");
    dir.put("main.dur", &program);
    dir.run_42();
    dir.put("main.dur", &program.replace("return (true,(42,));", "return (true,(false,));"));
    dir.check("type mismatch");
    dir.put("main.dur", &program.replace("<bool as Value>::Out", "<float64 as Value>::Out"));
    dir.check("no linked impl of Value for float64");
}
