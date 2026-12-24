#![forbid(unsafe_code)]
use durc::next::{genesis_typed as ir, genesis_typed_vm as vm};
fn run(s: &str) -> vm::Outcome {
    vm::execute(&ir::lower(s).unwrap(), "main", &[], 65536, 0)
        .unwrap()
        .outcome
}

#[test]
fn literal_range_unroll_matches_scalar_versions_and_exact_iteration_calls() {
    let source = "int twice(int x){return x*2;} int main(){mut int sum=30;for(int i in 1..4){sum+=twice(i);}return sum;}";
    let explicit = "int twice(int x){return x*2;} int main(){mut int sum=30;int i0=1;sum+=twice(i0);int i1=2;sum+=twice(i1);int i2=3;sum+=twice(i2);return sum;}";
    assert!(durc::next::check(source).is_ok());
    let m = ir::lower(source).unwrap();
    let n = ir::lower(explicit).unwrap();
    assert_eq!(m.functions.len(), n.functions.len());
    for (x, y) in m.functions.iter().zip(n.functions.iter()) {
        assert_eq!(
            (&x.name, &x.params, x.ret, &x.ops),
            (&y.name, &y.params, y.ret, &y.ops)
        );
    }
    assert_eq!(m, ir::decode(&m.encode()).unwrap());
    assert_eq!(m.encode(), ir::lower(source).unwrap().encode());
    let result = vm::execute(&m, "main", &[], 65536, 256).unwrap();
    assert_eq!(result.outcome, vm::Outcome::Value(vm::Value::Int(42)));
    assert_eq!(
        result
            .trace
            .iter()
            .filter(|e| e.function == "twice" && e.pc == 0 && e.phase == vm::Phase::Before)
            .count(),
        3
    );
}
#[test]
fn half_open_empty_negative_and_signed_edge_ranges() {
    for (s, x) in [
        (
            "int main(){mut int x=42;for(int i in 3..3){x=1/0;}return x;}",
            42,
        ),
        (
            "int main(){mut int x=42;for(int i in 5..2){x=1/0;}return x;}",
            42,
        ),
        (
            "int main(){mut int x=42;for(int i in -1..2){x+=i;}return x;}",
            42,
        ),
        (
            "int main(){mut int x=0;for(int i in 0..32){x+=1;}return x;}",
            32,
        ),
        (
            "int main(){mut int x=0;for(int i in 9223372036854775806..9223372036854775807){x=i;}return x;}",
            i64::MAX - 1,
        ),
        (
            "int main(){mut int x=0;for(int i in -9223372036854775808..-9223372036854775807){x=i;}return x;}",
            i64::MIN,
        ),
        (
            "int main(){mut int x=0;for(int i in 9223372036854775807..-9223372036854775808){x=1/0;}return x;}",
            0,
        ),
        ("int main(){for(int i in 0..2){}return 42;}", 42),
    ] {
        assert!(
            durc::next::check(s).is_ok(),
            "ordinary frontend rejected {s}"
        );
        assert_eq!(run(s), vm::Outcome::Value(vm::Value::Int(x)), "{s}");
    }
    for (s, k) in [
        (
            "int main(){mut int x=0;for(int i in 0..3){x+=1/(1-i);}x=42;return x;}",
            vm::TrapKind::DivisionByZero,
        ),
        (
            "int main(){mut int x=9223372036854775806;for(int i in 0..2){x+=1;}x=42;return x;}",
            vm::TrapKind::Overflow,
        ),
    ] {
        let vm::Outcome::Trap(t) = run(s) else {
            panic!("lost iteration trap")
        };
        assert_eq!(t.kind, k);
    }
}
#[test]
fn range_refuses_dynamic_or_oversized_and_unsupported_dead_body() {
    for s in [
        "int main(){mut int x=0;for(int i in 0..33){x+=i;}return x;}",
        "int main(){mut int x=0;for(int i in -9223372036854775808..9223372036854775807){x+=i;}return x;}",
        "int main(){mut int x=0;int n=3;for(int i in 0..n){x+=i;}return x;}",
        "int main(){mut int x=0;for(int i in 0..1+2){x+=i;}return x;}",
        "int main(){mut int x=0;for(int i in 0..3){break;}return x;}",
        "int main(){mut int x=0;for(int i in 0..3){continue;}return x;}",
        "int main(){mut int x=0;for(int i in 0..3){return i;}return x;}",
        "int main(){mut int x=0;for(int i in 0..3){int y=i;x+=y;}return x;}",
        "int main(){mut int x=0;for(int i in 0..3){if(i==1){x+=1;}else{x+=2;}}return x;}",
        "int main(){mut int x=0;for(int i in 0..3){i=1;}return x;}",
        "int main(){mut int x=0;for(int i in 0..2){x+=i;}for(int i in 0..2){x+=i;}return x;}",
        "int main(){mut int x=0;for(uint8 i in 0..3){}return x;}",
        "int main(){mut int x=0;int genesis_loop_0_2_0=1;for(int i in 0..3){x+=i;}return x;}",
        "int main(){mut int x=0;for(int i in 0..0){println(\"bad\");}return x;}",
        "int main(){mut int x=0;for(int i in 0..0){int y=42;x=y;}return x;}",
        "bool f(){mut bool x=false;for(int i in 0..0){x=true&&false;}return x;} int main(){return 0;}",
        "int f(){mut int x=0;for(int i in 0..0){x=f();}return x;} int main(){return 0;}",
        "int f(){return 1;} int main(){mut int x=0;for(int i in 0..0){x=f();}return x;}",
        "int main(){mut auto x=0;for(int i in 0..3){x+=i;}return x;}",
        "int main(){mut int x=0;int[1] a=[1];for(int i in 0..3){x+=a[0];}return x;}",
        "int main(){mut int x=0;for(int i in 0..3){x+=i;}if(true){x=42;}else{x=0;}return x;}",
    ] {
        assert!(ir::lower(s).is_err(), "admitted unsupported range {s}");
    }
    let body = |n: usize| {
        format!(
            "int main(){{mut int x=0;for(int i in 0..1){{{}}}return x;}}",
            "x+=1;".repeat(n)
        )
    };
    assert_eq!(run(&body(16)), vm::Outcome::Value(vm::Value::Int(16)));
    assert!(ir::lower(&body(17)).is_err());
    let module = |n: usize| {
        let mut s = String::new();
        for i in 0..n {
            s.push_str(&format!(
                "int f{i}(){{mut int x=0;for(int i in 0..1){{x+=1;}}return x;}}"
            ));
        }
        s.push_str("int main(){return f0();}");
        s
    };
    assert_eq!(run(&module(8)), vm::Outcome::Value(vm::Value::Int(1)));
    assert!(
        ir::lower(&module(9))
            .unwrap_err()
            .contains("module loop count")
    );
}

#[test]
fn signed_induction_recovery_preserves_canonical_ops() {
    use durc::next::genesis_typed_aux;
    for source in [
        "int main(){mut int x=42;for(int i in -2..2){x+=i;}return x+2;}",
        "int main(){mut int x=0;for(int i in -9223372036854775808..-9223372036854775806){x=i;}return x;}",
    ] {
        let m = ir::lower(source).unwrap();
        let recovered = genesis_typed_aux::recover(&m).unwrap();
        let mut rebuilt = ir::lower(&recovered).unwrap();
        assert_eq!(m.functions.len(), rebuilt.functions.len());
        for (old, new) in m.functions.iter().zip(rebuilt.functions.iter_mut()) {
            assert_eq!(
                (&old.name, &old.params, old.ret, &old.ops),
                (&new.name, &new.params, new.ret, &new.ops)
            );
            // Canonical source recovery necessarily changes source offsets.
            // Normalize only original spans before comparing complete wire.
            new.span = old.span;
        }
        assert_eq!(m.encode(), rebuilt.encode());
        assert_eq!(
            vm::execute(&m, "main", &[], 65536, 0).unwrap().outcome,
            vm::execute(&rebuilt, "main", &[], 65536, 0)
                .unwrap()
                .outcome
        );
    }
}
