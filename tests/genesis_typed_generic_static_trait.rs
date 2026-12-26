#![forbid(unsafe_code)]
use durc::next::{genesis_typed as ir, genesis_typed_vm as vm};
const SOURCE:&str="trait A{pure static int calc(Self x,int y);}trait B{pure static int calc(Self x,int y);}impl A for int{static int calc(int x,int y){return x+y;}}impl A for bool{static int calc(bool x,int y){if(x){return y+1;}else{return y;}}}impl B for int{static int calc(int x,int y){return x-y;}}impl B for bool{static int calc(bool x,int y){if(x){return y;}else{return y-1;}}}int both<T:A+B>(T a,int y){return A::auto::calc(a,y)+B::auto::calc(a,y);}int main(){return both::<int>(20,3)+both::<bool>(true,0)+1;}";
#[test]
fn multiple_bounds_and_two_receiver_specializations() {
    assert!(durc::next::check(SOURCE).is_ok());
    let m=ir::lower(SOURCE).unwrap();
    assert_eq!(ir::decode(&m.encode()).unwrap(),m);
    assert_eq!(ir::lower(SOURCE).unwrap().encode(),m.encode());
    assert_eq!(vm::execute(&m,"main",&[],65536,0).unwrap().outcome,vm::Outcome::Value(vm::Value::Int(42)));
    assert_eq!(vm::execute(&m,"both__genesis_bool",&[vm::Value::Bool(false),vm::Value::Int(21)],65536,0).unwrap().outcome,vm::Outcome::Value(vm::Value::Int(41)));
}
#[test]
fn invalid_or_indirect_receivers_still_refused() {
    for s in [
        "trait A{pure static int f(Self x);}impl A for int{static int f(int x){return x;}}int f<T>(T a){return A::auto::f(a);}int main(){return f::<int>(42);}",
        "trait A{pure static int f(Self x);}impl A for int{static int f(int x){return x;}}int f<T:A>(T a){return A::auto::f(A::auto::f(a));}int main(){return f::<int>(42);}",
        "trait A{pure static int f(Self x);}impl A for int{static int f(int x){return x;}}int f<T:A>(T a){return A::auto::f(a);}int main(){return f::<bool>(true);}",
    ] {assert!(ir::lower(s).is_err(),"{s}");}
}
#[test]
fn separate_parameters_include_inherited_default() {
    let source="trait A{pure static Self f(Self x){return x;}}trait B{pure static int f(Self x);}impl A for int{}impl B for bool{static int f(bool x){if(x){return 42;}else{return 0;}}}int both<T:A,U:B>(T x,U y){T tmp=A::auto::f(x);return B::auto::f(y);}int main(){return both::<int,bool>(0,true);}";
    assert!(durc::next::check(source).is_ok());
    let m=ir::lower(source).unwrap();
    assert_eq!(vm::execute(&m,"main",&[],65536,0).unwrap().outcome,vm::Outcome::Value(vm::Value::Int(42)));
}
