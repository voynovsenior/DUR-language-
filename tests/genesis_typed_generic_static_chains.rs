#![forbid(unsafe_code)]
use durc::next::{genesis_typed as ir, genesis_typed_vm as vm};
const SOURCE:&str="trait Step{pure static Self bump(Self x);}trait Eval{pure static int calc(Self x,int y);}impl Step for int{static int bump(int x){return x+1;}}impl Step for bool{static bool bump(bool x){return !x;}}impl Eval for int{static int calc(int x,int y){return x+y;}}impl Eval for bool{static int calc(bool x,int y){if(x){return y+1;}else{return y-1;}}}int fold<T:Step+Eval>(T a,int y){T alias=Step::auto::bump(a);return Eval::auto::calc(Step::auto::bump(alias),y);}int main(){return fold::<int>(20,19)+fold::<bool>(true,0);}";
#[test]
fn abstract_alias_and_nested_self_results_preserve_type_and_order() {
    assert!(durc::next::check(SOURCE).is_ok());
    let m=ir::lower(SOURCE).unwrap();
    assert_eq!(ir::decode(&m.encode()).unwrap(),m);
    assert_eq!(ir::lower(SOURCE).unwrap().encode(),m.encode());
    assert_eq!(vm::execute(&m,"main",&[],65536,0).unwrap().outcome,vm::Outcome::Value(vm::Value::Int(42)));
    assert!(matches!(vm::execute(&m,"fold__genesis_i64",&[vm::Value::Int(i64::MAX-1),vm::Value::Int(-1)],65536,0).unwrap().outcome,vm::Outcome::Trap(_)));
}
#[test]
fn two_independent_generic_local_origins_remain_distinct() {
    let source="trait A{pure static Self f(Self x){return x;}}trait B{pure static int f(Self x);}impl A for int{}impl A for bool{}impl B for int{static int f(int x){return x;}}impl B for bool{static int f(bool x){if(x){return 1;}else{return 0;}}}int pair<T:A+B,U:A+B>(T a,U b){T x=A::auto::f(a);U y=A::auto::f(b);return B::auto::f(x)+B::auto::f(y);}int main(){return pair::<int,bool>(41,true);}";
    assert!(durc::next::check(source).is_ok());
    let m=ir::lower(source).unwrap();
    assert_eq!(vm::execute(&m,"main",&[],65536,0).unwrap().outcome,vm::Outcome::Value(vm::Value::Int(42)));
}
#[test]
fn other_receiver_shapes_are_refused() {
    for s in [
        "trait A{pure static int f(Self x);}impl A for int{static int f(int x){return x;}}int f<T:A>(T a){return A::auto::f(A::auto::f(a));}int main(){return f::<int>(42);}",
        "trait A{pure static int f(Self x);}impl A for int{static int f(int x){return x;}}int f<T:A>(T a){int b=42;return A::auto::f(b);}int main(){return f::<int>(42);}",
        "trait A{pure static Self f(Self x);}impl A for int{static int f(int x){return x;}}T f<T:A>(T a){mut T b=a;return A::auto::f(b);}int main(){return f::<int>(42);}",
    ] {assert!(ir::lower(s).is_err(),"{s}");}
}
