#![forbid(unsafe_code)]
use durc::next::{genesis_typed as ir, genesis_typed_vm as vm};
#[test]
fn lexical_identity_and_initializer() {
    for s in [
        "int main(){mut int x=20;ref int q=ref x;{mut int x=40;mut ref int p=mut ref x;*p=*p+2;return *p+*q-20;}}",
        "int main(){mut int x=20;mut ref int p=mut ref x;{mut int x=40;mut ref int p=mut ref x;*p=*p+2;}*p=*p+22;return x;}",
        "int main(){mut int x=20;{int x=x+22;ref int p=ref x;return *p;}}",
        "int main(){mut int x=42;if(true){mut int x=20;mut ref int p=mut ref x;*p=*p+1;}else{x=0;}return x;}",
        "int main(){int x=20;ref int p=ref x;{int p=*p+22;return p;}}",
        "int main(){int x=20;ref int p=ref x;{int x=42;ref int q=ref x;ref int p=ref q;return *p;}}",
        "int main(){int genesis_loan_shadow_0=20;{int genesis_loan_shadow_0=42;ref int p=ref genesis_loan_shadow_0;return *p;}}",
    ] {
        assert!(durc::next::check(s).is_ok(), "{s}");
        let m=ir::lower(s).unwrap_or_else(|e|panic!("{s}: {e}"));
        assert_eq!(vm::execute(&m,"main",&[],128,0).unwrap().outcome,vm::Outcome::Value(vm::Value::Int(42)));
    }
}
#[test]
fn lexical_refusal_preserved() {
    for s in [
        "int main(){mut int x=20;{mut int x=42;mut ref int p=mut ref x;x=0;return *p;}}",
        "int main(){int x=20;{int x=42;ref int p=ref x;}return *p;}",
        "int main(){int x=20;{int x=21;int x=42;ref int p=ref x;return *p;}}",
    ] {
        let e=ir::lower(s).unwrap_err();
        if s.contains("x=0;return *p") {assert!(e.contains("DUR-O002"),"{e}");}
    }
}
