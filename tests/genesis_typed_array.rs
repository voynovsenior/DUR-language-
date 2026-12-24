#![forbid(unsafe_code)]
use durc::next::{genesis_typed as ir, genesis_typed_vm as vm};
fn run(s: &str) -> vm::Outcome {
    vm::execute(&ir::lower(s).unwrap(), "main", &[], 65536, 0)
        .unwrap()
        .outcome
}

#[test]
fn fixed_array_scalar_slots_and_literal_projections_match_scalar_ops() {
    let source = "int twice(int x){return x+x;} bool f(bool a,bool b){return a!=b;} int main(){int[2] a=[twice(10),21];bool[2] b=[f(false,true),false];int[2] c=[a[0]+a[1],1];if(b[0]&&!b[1]){return c[0]+c[1];}else{return 0;}}";
    let scalar = "int twice(int x){return x+x;} bool f(bool a,bool b){return a!=b;} int main(){int a0=twice(10);int a1=21;bool b0=f(false,true);bool b1=false;int c0=a0+a1;int c1=1;if(b0&&!b1){return c0+c1;}else{return 0;}}";
    assert!(durc::next::check(source).is_ok());
    let m = ir::lower(source).unwrap();
    let n = ir::lower(scalar).unwrap();
    assert_eq!(m.functions.len(), n.functions.len());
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
fn fixed_array_evaluates_unused_elements_once_in_written_order() {
    for (s, k) in [
        (
            "int main(){int[2] a=[1/0,9223372036854775807+1];return 42;}",
            vm::TrapKind::DivisionByZero,
        ),
        (
            "int main(){int[2] a=[9223372036854775807+1,1/0];return 42;}",
            vm::TrapKind::Overflow,
        ),
    ] {
        assert!(durc::next::check(s).is_ok());
        let vm::Outcome::Trap(t) = run(s) else {
            panic!("lost unused array element trap")
        };
        assert_eq!(t.kind, k);
    }
    let m = ir::lower("int main(){int[2] a=[1,21];return a[1]+a[1];}").unwrap();
    assert_eq!(
        m.functions[0].ops,
        [
            ir::Op::Const(1),
            ir::Op::Bind(0),
            ir::Op::Const(21),
            ir::Op::Bind(1),
            ir::Op::Local(1),
            ir::Op::Local(1),
            ir::Op::Add,
            ir::Op::Ret
        ]
    );
    let max = format!(
        "int main(){{int[64] a=[{}];return a[63];}}",
        (0..64).map(|i| i.to_string()).collect::<Vec<_>>().join(",")
    );
    assert!(durc::next::check(&max).is_ok());
    assert_eq!(run(&max), vm::Outcome::Value(vm::Value::Int(63)));
    let too_many = format!(
        "int main(){{int[65] a=[{}];return a[64];}}",
        (0..65).map(|i| i.to_string()).collect::<Vec<_>>().join(",")
    );
    assert!(ir::lower(&too_many).is_err());
    assert_eq!(
        run("int main(){bool[1] a=[true];if(a[0]){return 42;}else{return 0;}}"),
        vm::Outcome::Value(vm::Value::Int(42))
    );
}
#[test]
fn fixed_array_dynamic_or_out_of_range_indexes_and_unsupported_storage_refused() {
    for s in [
        "int main(){int[2] a=[1];return a[0];}",
        "int main(){int[2] a=[1,true];return a[0];}",
        "int main(){int[2] a=[1,2];return a[2];}",
        "int main(){int[2] a=[1,2];return a[-1];}",
        "int main(){int[2] a=[1,2];return a[1+0];}",
        "int main(){int[2] a=[1,2];int i=1;return a[i];}",
        "int f(int i){int[2] a=[1,2];return a[i];} int main(){return f(1);}",
        "int main(){int[2] a=[1,2];return a[true];}",
        "int main(){int[2] a=[1,2];return array_len(a);}",
        "int main(){int[2] a=[1,2];return array_get(a,0);}",
        "int main(){int[2] a=[1,2];return [3,4][0];}",
        "int main(){mut int[2] a=[1,2];a[0]=42;return a[0];}",
        "int main(){int[2] a=[1,2];int[2] b=a;return b[0];}",
        "int f(int[2] a){return a[0];} int main(){int[2] a=[1,2];return f(a);}",
        "int[2] f(){return [1,2];} int main(){int[2] a=f();return a[0];}",
        "int main(){int genesis_array_1_0=1;int[2] a=[1,2];return a[0];}",
        "int main(){int[2] a=[1,2];auto b=[3,4];return a[0]+b[0];}",
        "int main(){int[2] a=[1,2];Tuple<int> t=(1,);return a[0]+t.0;}",
        "struct R{int a;} int main(){int[2] a=[1,2];R r=R{a:1};return a[0]+r.a;}",
        "T id<T>(T a){return a;} int main(){int[2] a=[1,2];return id::<int>(a[0]);}",
        "int main(){int[2] a=[1,2];if(true){return a[0];}else{return a[3];}}",
        "int main(){int[2] a=[1,2];if(true){return a[0];}else{int[2] b=[2,3];return b[0];}}",
        "int main(){char[1] a=['x'];return 42;}",
    ] {
        assert!(ir::lower(s).is_err(), "admitted unsupported array {s}");
    }
}
