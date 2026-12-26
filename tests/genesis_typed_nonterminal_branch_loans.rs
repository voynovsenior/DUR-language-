#![forbid(unsafe_code)]
use durc::next::{genesis_typed as ir, genesis_typed_vm as vm};
const SOURCE:&str="int choose(int n,int y,bool b){mut int x=n;if(b){mut ref int p=mut ref x;*p=*p+y;}else{mut ref int p=mut ref x;*p=*p-y;}return x+1;}bool flag(bool x,bool c){mut bool q=x;if(c){mut ref bool p=mut ref q;*p=!*p;}else{ref bool p=ref q;bool old=*p;}return q;}int main(){if(flag(false,true)){return choose(20,21,true);}else{return 0;}}";
#[test]
fn branch_local_loan_ends_before_common_tail() {
    assert!(durc::next::check(SOURCE).is_ok());
    let m=ir::lower(SOURCE).unwrap();
    assert_eq!(ir::decode(&m.encode()).unwrap(),m);
    assert_eq!(ir::lower(SOURCE).unwrap().encode(),m.encode());
    assert_eq!(vm::execute(&m,"main",&[],65536,0).unwrap().outcome,vm::Outcome::Value(vm::Value::Int(42)));
    assert!(matches!(vm::execute(&m,"choose",&[vm::Value::Int(i64::MAX),vm::Value::Int(0),vm::Value::Bool(true)],65536,0).unwrap().outcome,vm::Outcome::Trap(_)));
}
#[test]
fn branch_bindings_do_not_leak_into_tail() {
    let source="int main(){mut int x=20;if(true){mut ref int p=mut ref x;*p=*p+22;int a=1;}else{x=0;}int a=x;return a;}";
    assert!(durc::next::check(source).is_ok());
    let m=ir::lower(source).unwrap();
    assert_eq!(vm::execute(&m,"main",&[],65536,0).unwrap().outcome,vm::Outcome::Value(vm::Value::Int(42)));
}
#[test]
fn ordinary_ownership_conflicts_and_unsupported_tails_are_refused() {
    for s in [
        "int main(){mut int x=1;if(false){mut ref int p=mut ref x;x=2;int a=*p;}else{x=3;}return x;}",
        "int main(){mut int x=1;if(true){mut ref int p=mut ref x;*p=2;}else{x=3;}return *p;}",
        "int main(){mut int x=1;if(true){mut ref int p=mut ref x;*p=2;}else{x=3;}mut ref int q=mut ref x;return *q;}",
        "int main(){mut int x=1;if(true){mut ref int p=mut ref x;*p=2;}else{x=3;}if(true){mut ref int q=mut ref x;*q=42;}else{x=0;}return x;}",
    ] {assert!(ir::lower(s).is_err(),"{s}");}
}
