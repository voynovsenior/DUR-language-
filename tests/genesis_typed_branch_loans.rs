#![forbid(unsafe_code)]
use durc::next::{genesis_typed as ir, genesis_typed_vm as vm};
#[test]
fn actual_branch_local_loans() {
    for s in [
        "int main(){mut int x=20;if(true){mut ref int p=mut ref x;*p=*p+22;return *p;}else{ref int p=ref x;return 1/(*p-20);}}",
        "int main(){mut int x=20;mut ref int p=mut ref x;if(false){ref int q=ref p;return 1/(*q-20);}else{ref int q=ref p;int old=*q;*p=old+22;return x;}}",
        "int main(){int x=20;if(true){{mut int y=22;mut ref int p=mut ref y;*p=*p+x;return *p;}}else{return 0;}}",
        "int main(){mut bool x=false;if(true){mut ref bool p=mut ref x;*p=!*p;if(*p){return 42;}else{return 0;}}else{return 0;}}",
    ] {
        assert!(durc::next::check(s).is_ok(),"{s}");
        let m=ir::lower(s).unwrap_or_else(|e|panic!("{s}: {e}"));
        assert_eq!(vm::execute(&m,"main",&[],128,0).unwrap().outcome,vm::Outcome::Value(vm::Value::Int(42)));
    }
}
#[test]
fn original_conflict_even_in_unselected_branch() {
    for s in [
        "int main(){mut int x=20;if(false){mut ref int p=mut ref x;x=42;return *p;}else{return 42;}}",
        "int main(){mut int x=20;mut ref int p=mut ref x;if(false){ref int q=ref p;*p=42;return *q;}else{return 42;}}",
    ] {assert!(ir::lower(s).unwrap_err().contains("DUR-O002"),"{s}");}
}
