#![forbid(unsafe_code)]
use durc::next::{genesis_typed as ir, genesis_typed_aux as aux, genesis_typed_vm as vm};
fn run(s: &str) -> vm::Outcome {
    let m = ir::lower(s).unwrap_or_else(|e| panic!("{s}: {e}"));
    let restored = ir::lower(&aux::recover(&m).unwrap()).unwrap();
    let a = vm::execute(&m, "main", &[], 10000, 0).unwrap().outcome;
    let b = vm::execute(&restored, "main", &[], 10000, 0)
        .unwrap()
        .outcome;
    match (&a, &b) {
        (vm::Outcome::Trap(x), vm::Outcome::Trap(y)) => {
            assert_eq!((&x.kind, &x.function, x.pc), (&y.kind, &y.function, y.pc))
        }
        _ => assert_eq!(a, b),
    }
    assert_eq!(m, ir::decode(&m.encode()).unwrap());
    a
}
#[test]
fn scalar_payloads_and_dead_arms() {
    for x in [-100, -1, 0, 1, 20, 42, 100] {
        for b in [true, false] {
            for swap in [true, false] {
                let selected = "E::Value(n,ok)=>{return n+n+1;}";
                let dead = "E::None=>{return 1/0;}";
                let arms = if swap {
                    format!("{selected},{dead}")
                } else {
                    format!("{dead},{selected}")
                };
                let src=format!("enum E{{Value(int,bool),None}} int id(int v){{return v;}} int main(){{E e=E::Value(id({x}),{b});match(e){{{arms}}}}}");
                assert_eq!(run(&src), vm::Outcome::Value(vm::Value::Int(x * 2 + 1)));
            }
        }
    }
    assert_eq!(run("enum E{Value(int,bool),None} bool f(bool b){E e=E::Value(42,b);match(e){E::Value(_,ok)=>{return !ok;},_=>{return true;}}} int main(){if(f(false)){return 42;}else{return 0;}}"),vm::Outcome::Value(vm::Value::Int(42)));
    assert_eq!(run("enum E{Value(int),Other(bool),None} int main(){E e=E::None;match(e){E::Other(b)=>{return 1/0;},E::Value(x)=>{return x;},_=>{return 42;}}}"),vm::Outcome::Value(vm::Value::Int(42)));
}
#[test]
fn ignored_payloads_are_eager_and_ordered() {
    for (args, want) in [
        ("1/0,9223372036854775807+1", vm::TrapKind::DivisionByZero),
        ("9223372036854775807+1,1/0", vm::TrapKind::Overflow),
    ] {
        let src=format!("enum E{{V(int,int),None}} int main(){{E e=E::V({args});match(e){{_=>{{return 42;}}}}}}");
        let vm::Outcome::Trap(t) = run(&src) else {
            panic!("lost first fault");
        };
        assert_eq!(t.kind, want);
    }
    let src="enum E{V(int,int),None} int twice(int x){return x+x;} int main(){E e=E::V(twice(21),twice(1));match(e){E::V(a,_)=>{return a;},_=>{return 0;}}}";
    let m = ir::lower(src).unwrap();
    let r = vm::execute(&m, "main", &[], 10000, 256).unwrap();
    assert_eq!(r.outcome, vm::Outcome::Value(vm::Value::Int(42)));
    assert_eq!(
        r.trace
            .iter()
            .filter(|e| e.function == "twice" && e.pc == 0 && e.phase == vm::Phase::Before)
            .count(),
        2
    );
}
#[test]
fn rejected_unsupported_and_invalid_paths() {
    for s in [
 "enum E{V(int,bool),None} int main(){E e=E::V(42,true);match(e){E::V(x,b)=>{return x;}}}",
 "enum E{V(int,bool),None} int main(){E e=E::V(42,true);match(e){E::V(x,b)=>{return x;},_=>{return false;}}}",
 "enum E{V(int),None} int main(){mut E e=E::V(42);match(e){E::V(x)=>{return x;},_=>{return 0;}}}",
 "enum E{V(int),None} int main(){E e=E::V(42);match(e){E::V(x)=>{return x;},_=>{int a=1;return a;}}}",
 "enum E{V(int),None} int main(){E e=E::V(42);match(e){E::V(x)=>{return x;},_=>{return 1;}} return 0;}",
 "enum E{V(string),None} int main(){E e=E::V(\"hi\");match(e){_=>{return 42;}}}",
 "enum E{V(int),None} int f(int genesis_enum_payload_0){E e=E::V(42);match(e){E::V(x)=>{return x;},_=>{return 0;}}}int main(){return f(1);}",
 "enum E{V(int,int,int,int,int),None} int main(){E e=E::V(1,2,3,4,5);match(e){_=>{return 0;}}}",
 ]{assert!(ir::lower(s).is_err(),"unexpected admission: {s}")}
}
