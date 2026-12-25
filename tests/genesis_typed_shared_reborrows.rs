#![forbid(unsafe_code)]
use durc::next::{genesis_typed as ir, genesis_typed_vm as vm};
#[test]
fn shared_chains_and_parent_write_after_last_child_use() {
    for (s,want) in [
        ("int main(){int x=21;ref int p=ref x;ref int q=ref p;return *p+*q;}",42),
        ("int main(){mut int x=20;mut ref int p=mut ref x;ref int q=ref p;ref int r=ref q;int old=*r;*p=*p+2;return old+x;}",42),
        ("int main(){mut int x=21;mut ref int p=mut ref x;ref int q=ref p;ref int r=ref p;return *q+*r;}",42),
        ("int main(){mut int x=21;mut ref int p=mut ref x;ref int q=ref p;return *p+*q;}",42),
        ("int main(){mut bool x=false;mut ref bool p=mut ref x;ref bool q=ref p;bool old=*q;*p=!old;if(x){return 42;}else{return 0;}}",42),
    ] {
        assert!(durc::next::check(s).is_ok(),"{s}");let m=ir::lower(s).unwrap();assert_eq!(vm::execute(&m,"main",&[],128,0).unwrap().outcome,vm::Outcome::Value(vm::Value::Int(want)));
    }
}
#[test]
fn descendant_conflicts_retain_original_byte_ranges() {
    for (body, access, loan) in [
        (
            "mut ref int p=mut ref x;ref int q=ref p;*p=42;return *q;",
            "*p",
            "ref p",
        ),
        (
            "mut ref int p=mut ref x;ref int q=ref p;int y=x;return *q+y;",
            "x",
            "ref p",
        ),
        (
            "ref int p=ref x;ref int q=ref p;x=42;return *q;",
            "x",
            "ref p",
        ),
        (
            "mut ref int p=mut ref x;ref int q=ref p;ref int r=ref x;return *q+*r;",
            "ref x",
            "ref p",
        ),
        (
            "mut ref int p=mut ref x;ref int q=ref p;ref int r=ref q;*p=42;return *r;",
            "*p",
            "ref q",
        ),
    ] {
        let source = format!("int main(){{mut int x=20;{body}}}");
        let e = ir::lower(&source).unwrap_err();
        assert!(e.contains("DUR-O002"), "{e}");
        let extract = |label: &str| {
            let line = e
                .lines()
                .find(|line| line.ends_with(label))
                .expect("original range");
            let range = line
                .strip_prefix("<source>:")
                .unwrap()
                .split(':')
                .next()
                .unwrap();
            let (a, b) = range.split_once("..").unwrap();
            &source[a.parse::<usize>().unwrap()..b.parse::<usize>().unwrap()]
        };
        assert_eq!(extract("conflicting access"), access);
        assert_eq!(extract("live loan"), loan);
    }
}
#[test]
fn depth_limit_and_still_unsupported_reference_forms() {
    let good="int main(){int x=42;ref int a=ref x;ref int b=ref a;ref int c=ref b;ref int d=ref c;ref int e=ref d;return *e;}";
    assert!(ir::lower(good).is_ok());
    let bad="int main(){int x=42;ref int a=ref x;ref int b=ref a;ref int c=ref b;ref int d=ref c;ref int e=ref d;ref int f=ref e;return *f;}";
    assert!(durc::next::check(bad).is_ok());
    assert!(ir::lower(bad).unwrap_err().contains("depth exceeds 4"));
    for s in [
        "int main(){mut int x=21;mut ref int p=mut ref x;mut ref int q=mut ref p;*q=42;return x;}",
        "int main(){mut int x=21;ref int p=ref x;ref int q=p;return *q;}",
        "int main(){mut int x=21;ref int p=ref x;mut ref int q=mut ref p;return *q;}",
    ] {
        assert!(ir::lower(s).is_err(), "{s}");
    }
}
