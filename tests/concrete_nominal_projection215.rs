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
            "dur215-concrete-nominal-{}-{}",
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
fn scoped_mixed_projections_and_literal_types_share_one_nominal_instance() {
    let dir = Project::new();
    dir.put(
        "model.dur",
        "module model;
         pub struct Pair<A,B>{A first;B second;}
         pub int read(Pair<bool,int64> p){if(p.first){return p.second;}return 0;}",
    );
    dir.put("keys.dur", "module keys; pub trait Codec{type Out;}");
    dir.put(
        "proofs.dur",
        "module proofs; import keys;
         impl keys.Codec for int64{type Out=bool;}
         impl keys.Codec for bool{type Out=int64;}",
    );
    dir.put(
        "main.dur",
        "module root scoped;import model;import keys;import proofs;
         pure model.Pair<<int as keys.Codec>::Out,<T as keys.Codec>::Out>
         pack<T:keys.Codec<Out=int>>(T input){
             model.Pair<bool,<bool as keys.Codec>::Out> value=
                 model.Pair<<int64 as keys.Codec>::Out,<T as keys.Codec>::Out>{first:true,second:42};
             return value;
         }
         int main(){return model.read(pack(true));}",
    );
    dir.run_42();
}

#[test]
fn flat_enum_and_standard_wrappers_share_canonical_ctors_and_patterns() {
    let dir = Project::new();
    dir.put(
        "main.dur",
        "trait Dial{type Out;}
         impl Dial for int64{type Out=float64;}
         impl Dial for bool{type Out=int;}
         enum Reading<A,B>{Empty,Data(A,B)}
         Option<Reading<<int as Dial>::Out,<bool as Dial>::Out>> record(){
             return Option<Reading<float64,<bool as Dial>::Out>>::Some(
                 Reading<<int64 as Dial>::Out,int64>::Data(1.0,42));
         }
         int main(){
             match(record()){
                 Option::Some(r)=>{
                     match(r){
                         Reading<float64,int>::Empty=>{return 0;},
                         Reading<<int as Dial>::Out,<bool as Dial>::Out>::Data(f,n)=>{
                             if(f<2.0){return n;}return 0;
                         }
                     }
                 },
                 Option::None=>{return 0;}
             }
         }",
    );
    dir.run_42();
}

#[test]
fn nominal_projection_proofs_cannot_select_other_or_ambiguous_instances() {
    let dir = Project::new();
    for (program, expected) in [
        ("trait A{type O;} struct B<T>{T x;} B<<int as A>::O> f(){return B<int>{x:0};} int main(){return 0;}", "no linked impl of A for int"),
        ("trait A{type O;} impl A for int{type O=bool;} impl A for int64{type O=bool;} struct B<T>{T x;} B<<int as A>::O> f(){return B<bool>{x:true};}int main(){return 0;}", "conflicting impls of A for int"),
        ("trait A{type O;} impl A for int{type O=bool;} struct B<T>{T x;} B<<int as A>::O> f(){return B<int>{x:0};}int main(){return 0;}", "type mismatch"),
        ("trait A{type O;} impl A for int{type O=int;} struct B<T>{T x;} B<<int as A>::Other> f(){return B<int>{x:0};}int main(){return 0;}", "undeclared associated type A::Other"),
        ("trait A{type O;} impl A for int{type O=bool;} enum E<T>{None,Some(T)} int main(){E<int> x=E<int>::Some(1);match(x){E<<int as A>::O>::Some(v)=>{return 1;},E<int>::None=>{return 0;}}}", "wrong enum in match pattern"),
        ("trait A{type O;} impl A for int{type O=bool;} struct B<T,U>{T x;U y;} int main(){B<<int as A>::O,int,bool> x=B<int,bool>{x:0,y:true};return 0;}", "maximum two generic type arguments"),
        ("int main(){@pending-projected-nominal:int:Box x=0;return 0;}", "unsupported character"),
    ] {
        dir.put("main.dur", program);
        dir.check(expected);
    }
}

#[test]
fn projected_nominal_argument_checks_visibility_in_its_own_scope() {
    let dir = Project::new();
    dir.put(
        "main.dur",
        "module root scoped; pub struct Box<T>{T x;}
         trait Hidden{type O;} impl Hidden for int{type O=bool;}
         pub Box<<int as Hidden>::O> create(){return Box<bool>{x:true};}
         int main(){return 0;}",
    );
    dir.check("public declaration exposes private trait");
    dir.put(
        "main.dur",
        "module root scoped; struct Box<T>{T x;}
         pub trait Known{type O;} impl Known for int{type O=bool;}
         pub Box<<int as Known>::O> create(){return Box<bool>{x:true};}
         int main(){return 0;}",
    );
    dir.check("public declaration exposes private struct/enum");

    dir.put(
        "keys.dur",
        "module keys; pub trait Codec{type Out;} impl Codec for int{type Out=int;}",
    );
    dir.put("relay.dur", "module relay; import keys;");
    dir.put(
        "main.dur",
        "module root scoped; import relay; struct Box<T>{T x;}
         int main(){Box<int> x=Box<<int as keys.Codec>::Out>{x:42};return x.x;}",
    );
    dir.check("not directly imported");
}
