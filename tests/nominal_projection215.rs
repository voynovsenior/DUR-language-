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
            "dur215-nominal-projection-{}-{}",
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
fn scoped_record_payloads_match_the_same_explicit_nominal_identity() {
    let dir = Project::new();
    dir.put(
        "model.dur",
        "module model;
         pub struct Pair<A,B>{A left;B right;}
         pub int read(Pair<int64,bool> p){if(p.right){return p.left;}return 0;}",
    );
    dir.put(
        "codec.dur",
        "module codec;
         pub trait Scalar{type Out;pure static Self::Out get(Self x);}
         impl Scalar for int64{type Out=int64;static int get(int x){return x;}}
         impl Scalar for bool{type Out=bool;static bool get(bool x){return x;}}",
    );
    dir.put(
        "main.dur",
        "module app scoped;import model;import codec;
         pure model.Pair<<T as codec.Scalar>::Out,<U as codec.Scalar>::Out>
         pack<T:codec.Scalar<Out=int>,U:codec.Scalar<Out=bool>>(T x,U y,
            model.Pair<<T as codec.Scalar>::Out,bool> prior) {
             model.Pair<int64,<U as codec.Scalar>::Out> result =
                 model.Pair<<T as codec.Scalar>::Out,<U as codec.Scalar>::Out>{
                    left: codec.Scalar::auto::get(x)+prior.left,
                    right: codec.Scalar::auto::get(y)
                 };
             int limit=43;
             if(result.left<limit && 40<result.left){return result;}
             return prior;
         }
         int main(){return model.read(pack(41,true,model.Pair<int,bool>{left:1,right:false}));}",
    );
    dir.run_42();
}

#[test]
fn mixed_nominal_enum_constructor_pattern_and_float_projection_compile_natively() {
    let dir = Project::new();
    dir.put(
        "main.dur",
        "trait Scale{type Out;pure static Self::Out get(Self x);}
         impl Scale for int{type Out=float64;static float64 get(int x){if(x==1){return 1.0;}return 0.0;}}
         enum Reading<A,B>{Empty,Value(A,B)}
         int read<T:Scale<Out=float64>>(T owner){
             Reading<<T as Scale>::Out,int64> x=Reading<float64,int>::Value(Scale::auto::get(owner),42);
             match(x){
                 Reading<float64,int64>::Empty=>{return 0;},
                 Reading<<T as Scale>::Out,int>::Value(f,n)=>{if(f==1.0){return n;}return 0;}
             }
         }
         Reading<int, <T as Scale>::Out> produce<T:Scale<Out=float64>>(T x) {
             return Reading<int64,<T as Scale>::Out>::Value(read(x),0.0);
         }
         int main(){
             match(produce(1)){
                 Reading<int,float64>::Empty=>{return 0;},
                 Reading<int64,float64>::Value(n,f)=>{return n;}
             }
         }",
    );
    dir.run_42();
}

#[test]
fn nominal_projection_proofs_and_concrete_identity_fail_closed_without_rust() {
    let dir = Project::new();
    for (program, expected) in [
        ("trait A{type O;} struct B<T>{T v;} B<<T as A>::O> wrap<T:A>(T x){return B<int>{v:1};} int main(){return 0;}", "requires an explicit equality bound"),
        ("trait A{type O;} struct B<T>{T v;} int f<T:A<O=bool>>(T x){B<<T as A>::O> b=B<int>{v:1};return 0;}int main(){return 0;}", "type mismatch"),
        ("trait A{type O;} struct B<T>{T v;} int f<T:A<O=int>>(B<<T as A>::O> b){return b.v;}int main(){return 0;}", "cannot infer type parameter T"),
        ("trait A{type O;} struct B<T,U>{T v;U b;} int f<T:A<O=int>>(T x){B<<T as A>::O,int,bool> b=B<int,int>{v:1,b:2};return 0;}int main(){return 0;}", "maximum two generic type arguments"),
        ("trait A{type O;} struct B<T>{T v;} int f<T:A<O=int,O=int64>>(T x){B<<T as A>::O> b=B<int>{v:1};return 0;}int main(){return 0;}", "duplicate associated equality"),
        ("trait A{type O;} enum E<T>{None,Some(T)} int f<T:A<O=bool>>(T x){E<int> e=E<int>::Some(1);match(e){E<<T as A>::O>::Some(v)=>{return 1;},E<int>::None=>{return 0;}}}int main(){return 0;}", "wrong enum in match pattern"),
        ("trait A{type O;} struct B<T>{T v;} struct Outer{B<<T as A>::O> inner;}int main(){return 0;}", "requires an explicit equality bound"),
    ] {
        dir.put("main.dur", program);
        dir.check(expected);
    }
    dir.put(
        "main.dur",
        "module root scoped; trait Hidden{type O;} pub struct Box<T>{T value;}
         pub Box<<T as Hidden>::O> make<T:Hidden<O=int>>(T x){return Box<int>{value:42};}
         int main(){return 0;}",
    );
    dir.check("public declaration exposes private trait");
}
