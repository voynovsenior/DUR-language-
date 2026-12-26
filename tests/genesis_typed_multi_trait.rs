#![forbid(unsafe_code)]
use durc::next::{genesis_typed as ir, genesis_typed_vm as vm};
const SOURCE:&str="trait Math{pure static int calc(Self x,int y);}
trait Flag{pure static int calc(Self x,int y);}
impl Math for int{static int calc(int x,int y){return x+y;}}
impl Flag for bool{static int calc(bool x,int y){if(x){return Math::int::calc(y,1);}else{return Math::int::calc(y,0);}}}
int main(){return Flag::bool::calc(true,41);}";
#[test]
fn separate_names_same_method_and_cross_calls() {
    assert!(durc::next::check(SOURCE).is_ok());
    let m=ir::lower(SOURCE).unwrap();
    assert_eq!(ir::decode(&m.encode()).unwrap(),m);
    assert_eq!(ir::lower(SOURCE).unwrap().encode(),m.encode());
    for x in [false,true] {
        for y in [i64::MIN,-1,0,1,41,i64::MAX-1,i64::MAX] {
            let got=vm::execute(&m,"__genesis_trait_Flag_bool_calc",&[vm::Value::Bool(x),vm::Value::Int(y)],65536,0).unwrap().outcome;
            if let Some(v)=y.checked_add(i64::from(x)) { assert_eq!(got,vm::Outcome::Value(vm::Value::Int(v))); } else { assert!(matches!(got,vm::Outcome::Trap(_))); }
        }
    }
    assert_eq!(vm::execute(&m,"main",&[],65536,0).unwrap().outcome,vm::Outcome::Value(vm::Value::Int(42)));
}
#[test]
fn unsupported_combinations_remain_refused() {
    for s in [
        "trait A{pure static int f(Self x);}trait B{pure static int f(Self x);}impl A for int{static int f(int x){return x;}}int main(){return A::int::f(42);}",
        "trait A{pure static int f(Self x);}trait B{pure static int f(Self x);}impl A for int{static int f(int x){return B::int::f(x);}}impl B for int{static int f(int x){return A::int::f(x);}}int main(){return A::int::f(42);}",
        "trait A{pure static int f(Self x);}trait B{pure static int f(Self x);}impl A for int{static int f(int x){return x;}}impl B for int{static int f(int x){return x;}}int main(){return A::int::f(42);}",
    ] { assert!(ir::lower(s).is_err(),"{s}"); }
}
#[test]
fn maximum_four_traits_two_methods_both_receivers() {
    let mut source=String::new();
    let mut calls=Vec::new();
    for t in ["A","B","C","D"] {
        source.push_str(&format!("trait {t}{{pure static int f(Self x);pure static int g(Self x);}}"));
        source.push_str(&format!("impl {t} for int{{static int f(int x){{return x;}}static int g(int x){{return x;}}}}"));
        source.push_str(&format!("impl {t} for bool{{static int f(bool x){{if(x){{return 1;}}else{{return 0;}}}}static int g(bool x){{if(x){{return 1;}}else{{return 0;}}}}}}"));
        for method in ["f","g"] {
            calls.push(format!("{t}::int::{method}(1)"));
            calls.push(format!("{t}::bool::{method}(true)"));
        }
    }
    source.push_str("int main(){");
    for (i,c) in calls.iter().enumerate(){ source.push_str(&format!("int v{i}={c};")); }
    source.push_str("return ");
    source.push_str(&(0..calls.len()).map(|i|format!("v{i}")).collect::<Vec<_>>().join("+"));
    source.push_str(";}");
    assert!(durc::next::check(&source).is_ok());
    let m=ir::lower(&source).unwrap();
    assert_eq!(m.functions.len(),17);
    assert_eq!(vm::execute(&m,"main",&[],65536,0).unwrap().outcome,vm::Outcome::Value(vm::Value::Int(16)));
}
