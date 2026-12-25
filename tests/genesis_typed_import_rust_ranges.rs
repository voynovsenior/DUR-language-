#![forbid(unsafe_code)]
use durc::next::{
    genesis_typed as ir, genesis_typed_aux as aux, genesis_typed_import_rust::import_rust,
    genesis_typed_vm as vm,
};
const SOURCE: &str = include_str!("../examples/genesis/import/typed_rust_ranges.rs");
fn wrap(body: &str) -> String {
    format!("fn main()->i64{{let mut x:i64=0i64; {body} x}}")
}
fn run(s: &str) -> i64 {
    let m = ir::lower(&import_rust(s).unwrap()).unwrap();
    let vm::Outcome::Value(vm::Value::Int(v)) =
        vm::execute(&m, "main", &[], 65536, 0).unwrap().outcome
    else {
        panic!("missing return")
    };
    v
}
#[test]
fn signed_endpoints_empty_body_and_sequential_scopes() {
    for (start, end, want) in [
        (
            "-9223372036854775808i64",
            "-9223372036854775806i64",
            i64::MIN + 1,
        ),
        (
            "9223372036854775806i64",
            "9223372036854775807i64",
            i64::MAX - 1,
        ),
        ("9223372036854775807i64", "-9223372036854775808i64", 0),
        ("0i64", "32i64", 31),
    ] {
        assert_eq!(
            run(&wrap(&format!("for i in {start}..{end}{{x=i;}}"))),
            want
        );
    }
    assert_eq!(
        run(&wrap(
            "for i in 2i64..1i64{x=9223372036854775807i64;} x+=1i64;"
        )),
        1
    );
    assert_eq!(
        run(&wrap(
            "for i in 0i64..2i64{x+=1i64;} for i in -1i64..2i64{x+=i;}"
        )),
        2
    );
    assert_eq!(
        run(&wrap("for i in 0i64..2i64{x+=i;} let i:i64=2i64;x+=i;")),
        3
    );
    assert_eq!(run(SOURCE), 42);
}
#[test]
fn valid_mixed_branches_exact_recovery() {
    let m = ir::lower(&import_rust(SOURCE).unwrap()).unwrap();
    let r = ir::lower(&aux::recover(&m).unwrap()).unwrap();
    for b in [true, false] {
        for x in [i64::MIN, i64::MAX, -42, 0, 42] {
            let mut want = x;
            for i in -2..3 {
                want ^= i;
            }
            if b {
                want ^= 20;
            }
            for j in 1..3 {
                want ^= j;
            }
            for module in [&m, &r] {
                assert_eq!(
                    vm::execute(
                        module,
                        "sample",
                        &[vm::Value::Int(x), vm::Value::Bool(b)],
                        65536,
                        0
                    )
                    .unwrap()
                    .outcome,
                    vm::Outcome::Value(vm::Value::Int(want))
                );
            }
        }
    }
}
#[test]
fn noncanonical_and_mismatched_paths_are_refused() {
    for body in [
        "for i in 0i64..33i64{x=i;}",
        "for i in 0i64..=3i64{x=i;}",
        "for i in 0..3{x=i;}",
        "for i in 0i64..9223372036854775808i64{x=i;}",
        "for i in -1i64..2i64{x/=i;}",
        "for i in 0i64..3i64{x=9223372036854775807i64;x+=i;}",
        "for i in 0i64..2i64{i=1i64;}",
        "for i in 0i64..2i64{x=i;} x=i;",
        "for x in 0i64..2i64{x=x;}",
        "for mut i in 0i64..2i64{x=i;}",
        "let n:i64=2i64;for i in 0i64..n{x=i;}",
        "for i in 0i64..2i64{break;}",
        "for i in 0i64..2i64{for j in 0i64..2i64{x+=j;}}",
        "for i in 0i64..2i64{let k:i64=i;x=k;}",
        "for i in 0i64..0i64{x=main();}",
        "for i in 0i64..2i64{x=i;} x+=9223372036854775807i64;",
    ] {
        assert!(import_rust(&wrap(body)).is_err(), "{body}");
    }
}
