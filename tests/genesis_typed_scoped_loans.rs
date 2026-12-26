#![forbid(unsafe_code)]
use durc::next::{genesis_typed as ir, genesis_typed_vm as vm};
#[test]
fn scoped_loans_and_owner_updates() {
    for s in [
        "int main(){mut int x=20;{mut ref int p=mut ref x;*p=*p+22;}return x;}",
        "int main(){mut int x=20;mut ref int p=mut ref x;{ref int q=ref p;int old=*q;*p=old+22;}return *p;}",
        "int main(){mut int x=20;{mut ref int p=mut ref x;{ref int q=ref p;int old=*q;*p=old+22;}}return x;}",
        "int main(){mut int x=20;{mut int y=21;mut ref int p=mut ref y;*p=*p+1;x=x+*p;}return x;}",
        "int main(){mut int x=20;{mut ref int p=mut ref x;*p=*p+22;}{ref int p=ref x;return *p;}}",
    ] {
        assert!(durc::next::check(s).is_ok(),"{s}");
        let m=ir::lower(s).unwrap_or_else(|e|panic!("{s}: {e}"));
        assert_eq!(vm::execute(&m,"main",&[],128,0).unwrap().outcome,vm::Outcome::Value(vm::Value::Int(42)));
    }
}
#[test]
fn conflict_and_escape_are_refused() {
    for s in [
        "int main(){mut int x=20;{mut ref int p=mut ref x;x=42;return *p;}}",
        "int main(){mut int x=20;mut ref int p=mut ref x;{ref int q=ref p;*p=42;return *q;}}",
        "int main(){mut int x=20;{ref int p=ref x;}return *p;}",
        "int main(){int x=20;{ref int p=ref x;int q=*p;}return *p;}",
    ] {
        let e = ir::lower(s).unwrap_err();
        if s.contains("x=42;return *p") || s.contains("*p=42;return *q") {
            assert!(e.contains("DUR-O002"), "{e}");
        }
    }
}
