#![forbid(unsafe_code)]
use durc::next::{genesis_typed as ir, genesis_typed_vm as vm};
fn run(s: &str) -> vm::Outcome {
    vm::execute(&ir::lower(s).unwrap(), "main", &[], 65536, 0)
        .unwrap()
        .outcome
}

#[test]
fn named_fields_flatten_in_literal_order_and_match_scalar_ops() {
    let source = "struct Pair{int num;bool ready;} struct Other{bool ok;int answer;} int twice(int x){return x+x;} int main(){Pair p=Pair{ready:true,num:twice(10)};Other q=Other{answer:p.num+1,ok:p.ready};if(q.ok){return p.num+q.answer+1;}else{return 0;}}";
    let scalar = "int twice(int x){return x+x;} int main(){bool a=true;int b=twice(10);int c=b+1;bool d=a;if(d){return b+c+1;}else{return 0;}}";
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
fn record_literal_order_keeps_unused_field_traps_and_bounds() {
    for (s, k) in [
        (
            "struct R{int a;int b;} int main(){R x=R{b:1/0,a:9223372036854775807+1};return 42;}",
            vm::TrapKind::DivisionByZero,
        ),
        (
            "struct R{int a;int b;} int main(){R x=R{b:9223372036854775807+1,a:1/0};return 42;}",
            vm::TrapKind::Overflow,
        ),
    ] {
        assert!(durc::next::check(s).is_ok());
        let vm::Outcome::Trap(t) = run(s) else {
            panic!("lost record initializer trap")
        };
        assert_eq!(t.kind, k);
    }
    let max = "struct R{int a;bool b;int c;bool d;int e;bool f;bool g;int h;} int main(){R x=R{h:42,g:false,f:true,e:3,d:false,c:2,b:true,a:1};return x.h;}";
    assert_eq!(run(max), vm::Outcome::Value(vm::Value::Int(42)));
    let too_many = "struct R{int a;bool b;int c;bool d;int e;bool f;bool g;int h;int i;} int main(){R x=R{h:42,g:false,f:true,e:3,d:false,c:2,b:true,a:1,i:0};return x.h;}";
    assert!(durc::next::check(too_many).is_ok());
    assert!(ir::lower(too_many).unwrap_err().contains("1..8"));
}
#[test]
fn record_unsupported_storage_and_original_type_errors_refused() {
    for s in [
        "struct R{int a;bool b;} int main(){R x=R{a:true,b:false};return 0;}",
        "struct R{int a;bool b;} int main(){R x=R{a:1};return 0;}",
        "struct R{int a;} int main(){R x=R{a:1,a:2};return 0;}",
        "struct R{int a;} int main(){R x=R{a:1};return x.nope;}",
        "struct R{int a;} int main(){mut R x=R{a:1};x.a=2;return x.a;}",
        "struct R{int a;} int main(){R x=R{a:1};R y=x;return y.a;}",
        "struct R{int a;} int f(R x){return x.a;} int main(){R x=R{a:1};return f(x);}",
        "struct R{int a;} R f(){return R{a:1};} int main(){R x=f();return x.a;}",
        "struct R{int a;} int main(){R x=R{a:1};return (R{a:2}).a;}",
        "struct R{int a;} struct S{R inner;} int main(){R x=R{a:1};S y=S{inner:R{a:2}};return x.a;}",
        "struct R{int a;} struct U{bool b;} int main(){R x=R{a:1};return x.a;}",
        "struct R{int a;} int main(){auto x=R{a:1};return x.a;}",
        "struct R{int a;} int main(){int genesis_record_1_0=1;R x=R{a:2};return x.a;}",
        "struct R{int a;} int main(){R x=R{a:1};Tuple<int> t=(1,);return x.a+t.0;}",
        "struct R<T>{T a;} int main(){R<int> x=R<int>{a:1};return x.a;}",
        "struct R{int a;} T id<T>(T a){return a;} int main(){R x=R{a:1};return id::<int>(x.a);}",
        "struct R{int a;} int main(){R x=R{a:1};if(true){return x.a;}else{R y=R{a:2};return y.a;}}",
        "struct R{int a;} int main(){R x=R{a:1};if(true){return x.a;}else{return false;}}",
    ] {
        assert!(ir::lower(s).is_err(), "admitted unsupported record {s}");
    }
}

#[test]
fn record_inventory_limit_is_bounded_even_for_unused_fields() {
    let source = |count: usize| {
        let mut s = String::new();
        for i in 0..count {
            s.push_str(&format!("struct R{i}{{int value;}}"));
        }
        s.push_str("int main(){");
        for i in 0..count {
            s.push_str(&format!("R{i} r{i}=R{i}{{value:{i}}};"));
        }
        s.push_str(&format!("return r{}.value;}}", count - 1));
        s
    };
    let max = source(32);
    assert!(durc::next::check(&max).is_ok());
    assert_eq!(run(&max), vm::Outcome::Value(vm::Value::Int(31)));
    let excess = source(33);
    assert!(durc::next::check(&excess).is_ok());
    assert!(
        ir::lower(&excess)
            .unwrap_err()
            .contains("concrete flat records only")
    );
}
