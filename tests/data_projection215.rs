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
            "dur215-data-projection-{}-{}",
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
fn ordinary_records_arrays_wrappers_enum_payloads_and_nominal_fields_normalize() {
    let dir = Project::new();
    dir.put(
        "main.dur",
        "struct Box<T>{T value;}
         struct Row {
             <int as Codec>::Value ready;
             Box<<bool as Codec>::Value> source;
             <bool as Codec>::Value[2] values;
         }
         enum Signal { Empty, Value(Option<<int64 as Codec>::Value>, <bool as Codec>::Value) }
         trait Codec{type Value;}
         impl Codec for int64{type Value=bool;}
         impl Codec for bool{type Value=int64;}
         int main(){
             Row r=Row {ready:true,source:Box<int>{value:40},values:[1,1]};
             Signal s=Signal::Value(Option<bool>::Some(r.ready),r.source.value);
             match(s){
                 Signal::Empty=>{return 0;},
                 Signal::Value(flag,v)=>{
                     match(flag){
                         Option::None=>{return 0;},
                         Option::Some(ok)=>{if(ok){return v+r.values[0]+r.values[1];}return 0;}
                     }
                 }
             }
         }",
    );
    dir.run_42();
}

#[test]
fn scoped_templates_instantiate_fixed_member_without_mixing_trait_identities() {
    let dir = Project::new();
    dir.put("flags.dur", "module flags; pub trait Codec{type Value;}");
    dir.put("counts.dur", "module counts; pub trait Codec{type Value;}");
    dir.put(
        "impls.dur",
        "module impls; import flags; import counts;
         impl flags.Codec for int64{type Value=bool;}
         impl counts.Codec for int{type Value=int64;}",
    );
    dir.put(
        "model.dur",
        "module model; import flags; import counts;
         pub struct Entry<T>{ T payload; <int as flags.Codec>::Value ready; }
         pub enum Event<T>{ Empty, Data(T,Option<<int64 as counts.Codec>::Value>) }
         pub Entry<int> open(){return Entry<int64>{payload:40,ready:true};}
         pub Event<int> signal(Entry<int> x){
             if(x.ready){return Event<int64>::Data(x.payload,Option<int>::Some(2));}
             return Event<int>::Empty;
         }",
    );
    dir.put(
        "main.dur",
        "module root scoped; import model; import impls;
         int main(){
             match(model.signal(model.open())){
                 model.Event<int>::Empty=>{return 0;},
                 model.Event<int64>::Data(v,offset)=>{
                     match(offset){
                         Option::None=>{return 0;},
                         Option::Some(n)=>{return v+n;}
                     }
                 }
             }
         }",
    );
    dir.run_42();
}

#[test]
fn even_unused_data_declarations_require_unique_real_implementations() {
    let dir = Project::new();
    for (program, expected) in [
        ("trait A{type O;} struct B{<int as A>::O f;} int main(){return 0;}", "no linked impl of A for int"),
        ("trait A{type O;} enum E<T>{None,Some(T,<int as A>::O)} int main(){return 0;}", "no linked impl of A for int"),
        ("trait A{type O;} impl A for int{type O=bool;} impl A for int64{type O=bool;} struct B<T>{T x;<int as A>::O f;} int main(){return 0;}", "conflicting impls of A for int"),
        ("trait A{type O;} impl A for int{type O=int;} enum E{V(<int as A>::Z)} int main(){return 0;}", "undeclared associated type A::Z"),
        ("trait A{type O;} impl A for int{type O=int;} struct B<T>{<int as A>::O f;} int main(){return 0;}", "unused generic record type parameter"),
        ("trait A{type O;} impl A for int{type O=bool;} enum E{V(<int as A>::O)} int main(){E e=E::V(42);return 0;}", "type mismatch"),
        ("trait A{type O;static int f(Self x);} impl A for int{type O=bool;} enum E{V(<int as A>::O)} int main(){return 0;}", "missing static method"),
    ] {
        dir.put("main.dur", program);
        dir.check(expected);
    }
}

#[test]
fn projection_checks_visibility_at_the_data_definition_before_expansion() {
    let dir = Project::new();
    for declaration in [
        "pub struct HiddenField{<int as Hidden>::O field;}",
        "pub enum HiddenPayload{V(<int as Hidden>::O)}",
        "pub struct HiddenField<T>{T payload;Option<<int as Hidden>::O> field;}",
        "pub enum HiddenPayload<T>{V(T,Option<<int as Hidden>::O>)}",
    ] {
        dir.put(
            "main.dur",
            &format!(
                "module root scoped; trait Hidden{{type O;}} impl Hidden for int{{type O=bool;}}
             {declaration} int main(){{return 0;}}"
            ),
        );
        dir.check("public declaration exposes private trait");
    }
    dir.put(
        "main.dur",
        "module root scoped; struct Box<T>{T value;}
         pub trait Known{type O;} impl Known for int{type O=bool;}
         pub struct Wrapper{Box<<int as Known>::O> data;}
         int main(){return 0;}",
    );
    dir.check("public declaration exposes private struct/enum");

    dir.put(
        "key.dur",
        "module key; pub trait Trait{type Out;} impl Trait for int{type Out=bool;}",
    );
    dir.put("relay.dur", "module relay; import key;");
    dir.put(
        "main.dur",
        "module root scoped; import relay;
         struct Entry<T>{T payload; <int as key.Trait>::Out ready;}
         int main(){return 0;}",
    );
    dir.check("not directly imported");
}
