#![forbid(unsafe_code)]
use durc::next::{genesis_typed as ir, genesis_typed_vm as vm};
fn run(s: &str) -> vm::Outcome {
    vm::execute(&ir::lower(s).unwrap(), "main", &[], 65536, 0)
        .unwrap()
        .outcome
}

#[test]
fn linear_versions_match_explicit_immutable_scalar_ops() {
    let source = "int twice(int x){return x+x;} int main(){mut int x=20;mut bool ready=false;int old=x;x+=1;x=twice(x);ready=x==42;int latest=x;x=0;if(ready&&old==20){return latest;}else{return x;}}";
    let scalar = "int twice(int x){return x+x;} int main(){int x0=20;bool b0=false;int old=x0;int x1=x0+1;int x2=twice(x1);bool b1=x2==42;int latest=x2;int x3=0;if(b1&&old==20){return latest;}else{return x3;}}";
    assert!(durc::next::check(source).is_ok());
    let m = ir::lower(source).unwrap();
    let n = ir::lower(scalar).unwrap();
    for (x, y) in m.functions.iter().zip(n.functions.iter()) {
        assert_eq!(
            (&x.name, &x.params, x.ret, &x.ops),
            (&y.name, &y.params, y.ret, &y.ops)
        );
    }
    assert_eq!(m, ir::decode(&m.encode()).unwrap());
    assert_eq!(m.encode(), ir::lower(source).unwrap().encode());
    assert_eq!(run(source), vm::Outcome::Value(vm::Value::Int(42)));
}
#[test]
fn all_compound_ops_checked_and_traps_not_erased() {
    for (op, a, b, want) in [
        ("+=", 20, 22, 42),
        ("-=", 45, 3, 42),
        ("*=", 21, 2, 42),
        ("/=", 84, 2, 42),
        ("%=", 85, 43, 42),
        ("&=", 43, 42, 42),
        ("|=", 40, 2, 42),
        ("^=", 40, 2, 42),
        ("<<=", 21, 1, 42),
        (">>=", 84, 1, 42),
    ] {
        let source = format!("int main(){{mut int x={a};x {op} {b};return x;}}");
        assert_eq!(
            run(&source),
            vm::Outcome::Value(vm::Value::Int(want)),
            "{source}"
        );
    }
    let m = ir::lower("int main(){mut int x=21;x*=2;return x;}").unwrap();
    assert_eq!(
        m.functions[0].ops,
        [
            ir::Op::Const(21),
            ir::Op::Bind(0),
            ir::Op::Local(0),
            ir::Op::Const(2),
            ir::Op::Mul,
            ir::Op::Bind(1),
            ir::Op::Local(1),
            ir::Op::Ret
        ]
    );
    for (s, k) in [
        (
            "int main(){mut int x=9223372036854775807;x+=1;x=42;return x;}",
            vm::TrapKind::Overflow,
        ),
        (
            "int main(){mut int x=1;x=1/0;x=42;return x;}",
            vm::TrapKind::DivisionByZero,
        ),
        (
            "int main(){mut int x=1;x<<=64;x=42;return x;}",
            vm::TrapKind::InvalidShift,
        ),
        (
            "int main(){mut int x=-9223372036854775808;x%=-1;x=42;return x;}",
            vm::TrapKind::Overflow,
        ),
        (
            "int main(){mut int x=1/0;x=42;return x;}",
            vm::TrapKind::DivisionByZero,
        ),
        (
            "int main(){mut int x=9223372036854775807;x+=(1/0);x=42;return x;}",
            vm::TrapKind::DivisionByZero,
        ),
    ] {
        assert!(durc::next::check(s).is_ok());
        let vm::Outcome::Trap(t) = run(s) else {
            panic!("lost mutation trap")
        };
        assert_eq!(t.kind, k);
    }
    assert_eq!(
        run("int main(){mut bool b=false;b=!b;if(b){return 42;}else{return 0;}}"),
        vm::Outcome::Value(vm::Value::Int(42))
    );
    assert_eq!(
        run("int main(){mut int x=42;return x;}"),
        vm::Outcome::Value(vm::Value::Int(42))
    );
}
#[test]
fn refuse_joins_loops_aliasing_aggregate_mutation_and_bad_types() {
    // Phase70 admits bounded plain scalar lexical blocks. This formerly
    // rejected fixture now has an explicit positive checked VM assertion.
    assert_eq!(
        run("int main(){mut int x=1;{mut int y=2;y=42;x=y;}return x;}"),
        vm::Outcome::Value(vm::Value::Int(42))
    );
    // Phase73 admits a direct, original-checker-validated exclusive loan.
    // The conflict below is still rejected, rather than broadly disabling alias checks.
    assert_eq!(
        run("int main(){mut int x=1;mut ref int p=mut ref x;*p=42;return x;}"),
        vm::Outcome::Value(vm::Value::Int(42))
    );
    for s in [
        "int main(){int x=1;x=2;return x;}",
        "int main(){mut int x=1;x=true;return x;}",
        "int main(){mut bool x=false;x+=true;return 0;}",
        "int main(){mut int x=1;if(true){x=42;return x;}else{return 0;}}",
        "int main(){mut int x=1;if(true){x=2;}else{x=3;}if(true){x=4;}else{x=5;}if(true){x=6;}else{x=7;}if(true){x=8;}else{x=9;}return x;}",
        "int main(){mut int x=0;while(x<3){x+=1;}return x;}",
        "int main(){mut auto x=1;x=2;return x;}",
        "int main(){mut int x=1;int genesis_mut_2=2;x=42;return x;}",
        "int main(){mut int x=1;Tuple<int> t=(1,);x=t.0;return x;}",
        "int main(){mut int x=1;int[1] a=[42];x=a[0];return x;}",
        "struct R{int a;} int main(){mut int x=1;R r=R{a:42};x=r.a;return x;}",
        "T id<T>(T a){return a;} int main(){mut int x=1;x=id::<int>(42);return x;}",
        "int main(){mut int x=1;mut ref int p=mut ref x;x=42;return *p;}",
        "int main(){mut int x=1;if(true){return x;}else{x=42;return x;}}",
        "int main(){mut bool x=false;x=true&&false;if(x){return 1;}else{return 42;}}",
    ] {
        assert!(ir::lower(s).is_err(), "admitted unsupported mutation {s}");
    }
}
