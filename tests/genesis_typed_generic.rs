#![forbid(unsafe_code)]
use durc::next::{genesis_typed as ir, genesis_typed_vm as vm};
#[test]
fn explicit_per_template_scalar_specialization() {
    let source="T keep<T>(T a){T b=a;return b;} T num<T>(T a){return a;} int main(){if(keep::<bool>(true)){return num::<int>(42);}else{return 0;}}";
    let m = ir::lower(source).unwrap();
    let keep = m.functions.iter().find(|f| f.name == "keep").unwrap();
    assert_eq!(keep.ret, ir::ScalarType::Bool);
    assert_eq!(keep.params[0].1, ir::ScalarType::Bool);
    let num = m.functions.iter().find(|f| f.name == "num").unwrap();
    assert_eq!(num.ret, ir::ScalarType::Int);
    assert_eq!(
        vm::execute(&m, "main", &[], 65536, 0).unwrap().outcome,
        vm::Outcome::Value(vm::Value::Int(42))
    );
    assert_eq!(ir::decode(&m.encode()).unwrap(), m);
}
#[test]
fn refuses_implicit_conflicting_unused_and_invalid_generic() {
    for s in [
        "T id<T>(T a){return a;} int main(){return id(42);}",
        "T id<T>(T a){return a;} int main(){if(id::<bool>(true)){return id::<int>(42);}else{return 0;}}",
        "T id<T>(T a){return a;} int main(){return 0;}",
        "T id<T>(T a){return true;} int main(){if(id::<bool>(true)){return 1;}else{return 0;}}",
        "T id<T>(T a){return a;} int main(){return id::<int>(true);}",
    ] { assert!(ir::lower(s).is_err(),"{s}"); }
}

#[test]
fn same_specialization_across_calls_and_terminal_branches_matches_monomorph() {
    let source = "T choose<T>(bool flag,T a,T b){T x=a;if(flag){return x;}else{return b;}}
bool constant<T>(T unused){return true;}
bool neg(bool x){return !x;}
bool leaf(bool x){return choose::<bool>(constant::<bool>(x),x,neg(x));}
int main(){if(leaf(choose::<bool>(false,false,true))){return 42;}else{return 0;}}";
    let mono = "bool choose(bool flag,bool a,bool b){bool x=a;if(flag){return x;}else{return b;}}
bool constant(bool unused){return true;}
bool neg(bool x){return !x;}
bool leaf(bool x){return choose(constant(x),x,neg(x));}
int main(){if(leaf(choose(false,false,true))){return 42;}else{return 0;}}";
    assert!(durc::next::check(source).is_ok());
    let a = ir::lower(source).unwrap();
    let b = ir::lower(mono).unwrap();
    for (x, y) in a.functions.iter().zip(&b.functions) {
        assert_eq!(
            (&x.name, &x.params, x.ret, &x.ops),
            (&y.name, &y.params, y.ret, &y.ops)
        );
    }
    assert_eq!(a.functions.len(), b.functions.len());
    for x in [true, false] {
        for y in [true, false] {
            for flag in [true, false] {
                let args = [
                    vm::Value::Bool(flag),
                    vm::Value::Bool(x),
                    vm::Value::Bool(y),
                ];
                assert_eq!(
                    vm::execute(&a, "choose", &args, 65536, 0).unwrap().outcome,
                    vm::Outcome::Value(vm::Value::Bool(if flag { x } else { y }))
                );
            }
        }
    }
    let report = vm::execute(&a, "main", &[], 65536, 0).unwrap();
    assert_eq!(report.outcome, vm::Outcome::Value(vm::Value::Int(42)));
}

#[test]
fn generic_recheck_refuses_dead_conflicts_nested_generic_and_non_parametric_bodies() {
    for s in [
        "T id<T>(T a){return 1;} int main(){return id::<int>(42);}",
        "T id<T>(T a){return a+1;} int main(){return id::<int>(42);}",
        "T id<T>(T a){return a;} int dead(){return id::<int>(42);} int main(){if(id::<bool>(true)){return 1;}else{return 0;}}",
        "T id<T>(T a){return a;} int main(){if(true){return id::<int>(42);}else{if(id::<bool>(false)){return 0;}else{return 1;}}}",
        "T id<T>(T a){return a;} T wrap<T>(T a){return id(a);} int main(){return wrap::<int>(42);}",
        "T id<T>(T a){return a;} T wrap<T>(T a){int x=id::<int>(1);return a;} int main(){return wrap::<int>(42);}",
        "T rec<T>(T a){return rec(a);} int main(){return rec::<int>(42);}",
        "T id<T>(T a){mut T x=a;return x;} int main(){return id::<int>(42);}",
        "T id<T>(T a){if(true){T x=a;return x;}else{return a;}} int main(){return id::<int>(42);}",
        "T foo<T,U>(T a,U b){return a;} int main(){return foo::<int,bool>(42,true);}",
        "int f<T>(int a){return a;} int main(){return f::<int>(42);}",
        "T unused<T>(T a){return a;} T id<T>(T a){return a;} int main(){return id::<int>(42);}",
        "T id<T>(T a){return a;} int main(){return id::<int>(42)+id(1);}",
    ] { assert!(ir::lower(s).is_err(),"accepted {s}"); }
}
