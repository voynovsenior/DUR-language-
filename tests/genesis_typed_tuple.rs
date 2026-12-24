#![forbid(unsafe_code)]
use durc::next::{genesis_typed as ir, genesis_typed_vm as vm};

fn run(s: &str) -> vm::Outcome {
    vm::execute(&ir::lower(s).unwrap(), "main", &[], 65536, 0)
        .unwrap()
        .outcome
}
#[test]
fn exact_scalar_flattening_and_repeated_projection() {
    let source = "int twice(int x){return x+x;} bool f(bool a,bool b){return a!=b;} int main(){Tuple<int,bool> a=(twice(10),f(false,true));Tuple<bool,int> b=(a.1,a.0+1);int c=b.1;if(b.0){return c+a.0+1;}else{return 0;}}";
    let flat = "int twice(int x){return x+x;} bool f(bool a,bool b){return a!=b;} int main(){int a0=twice(10);bool a1=f(false,true);bool b0=a1;int b1=a0+1;int c=b1;if(b0){return c+a0+1;}else{return 0;}}";
    assert!(durc::next::check(source).is_ok());
    let m = ir::lower(source).unwrap();
    let n = ir::lower(flat).unwrap();
    for (x, y) in m.functions.iter().zip(n.functions.iter()) {
        assert_eq!(
            (&x.name, &x.params, x.ret, &x.ops),
            (&y.name, &y.params, y.ret, &y.ops)
        );
    }
    assert_eq!(m, ir::decode(&m.encode()).unwrap());
    assert_eq!(run(source), vm::Outcome::Value(vm::Value::Int(42)));
    assert_eq!(m.encode(), ir::lower(source).unwrap().encode());
}
#[test]
fn evaluates_unused_elements_once_in_written_order() {
    let first = "int main(){Tuple<int,int> t=(1/0,9223372036854775807+1);return 42;}";
    let second = "int main(){Tuple<int,int> t=(9223372036854775807+1,1/0);return 42;}";
    for (src, want) in [
        (first, vm::TrapKind::DivisionByZero),
        (second, vm::TrapKind::Overflow),
    ] {
        assert!(durc::next::check(src).is_ok());
        let vm::Outcome::Trap(t) = run(src) else {
            panic!("lost unused tuple field trap");
        };
        assert_eq!(t.kind, want);
    }
    let single = "int main(){Tuple<int> t=(42,);return t.0;}";
    assert_eq!(run(single), vm::Outcome::Value(vm::Value::Int(42)));
    let max = "int main(){Tuple<int,bool,int,bool,int,bool,int,bool> t=(1,true,2,false,3,true,42,false);if(t.7){return 0;}else{return t.6;}}";
    assert_eq!(run(max), vm::Outcome::Value(vm::Value::Int(42)));
    let s = "int main(){Tuple<int,int> t=(10,21);return t.1+t.1;}";
    let m = ir::lower(s).unwrap();
    let f = &m.functions[0];
    assert_eq!(
        f.ops,
        [
            ir::Op::Const(10),
            ir::Op::Bind(0),
            ir::Op::Const(21),
            ir::Op::Bind(1),
            ir::Op::Local(1),
            ir::Op::Local(1),
            ir::Op::Add,
            ir::Op::Ret
        ]
    );
}
#[test]
fn refuse_unsupported_tuple_storage_and_original_type_errors() {
    for s in [
        "int main(){Tuple<int,bool> t=(true,1);return 0;}",
        "int main(){Tuple<int> t=(1,);return t.1;}",
        "int main(){Tuple<Tuple<Tuple<Tuple<int>>>> t=((((1,),),),);return 0;}",
        "int main(){Tuple<int,char> t=(1,'a');return 0;}",
        "int main(){mut Tuple<int> t=(1,);return t.0;}",
        "int main(){Tuple<int> t=(1,);Tuple<int> u=t;return u.0;}",
        "int main(){Tuple<int> t=(1,);return (2,).0;}",
        "int f(Tuple<int> t){return t.0;} int main(){Tuple<int> t=(1,);return f(t);}",
        "Tuple<int> f(){return (1,);} int main(){Tuple<int> t=f();return t.0;}",
        "int main(){Tuple<int> t=(1,);return t.0+genesis_tuple_0_0;}",
        "int main(){int genesis_tuple_1_0=1;Tuple<int> t=(1,);return t.0;}",
        "T id<T>(T a){return a;} int main(){Tuple<int> t=(1,);return id::<int>(t.0);}",
        "int main(){Tuple<int> t=(1,);if(true){return t.0;}else{Tuple<int> u=(2,);return u.0;}}",
        "int main(){Tuple<int> t=(1,);if(true){return t.0;}else{return false;}}",
        "int main(){Tuple<int> t=(1,);auto u=(2,);return u.0;}",
        "int main(){Tuple<bool> t=(false && true,);if(t.0){return 1;}else{return 0;}}",
    ] {
        assert!(ir::lower(s).is_err(), "admitted unsupported tuple: {s}");
    }
}

#[test]
fn nested_named_projections_and_scalar_flattening() {
    let source = "int twice(int x){return x+x;} int main(){Tuple<Tuple<int,bool>,Tuple<Tuple<bool,int>,int>> t=((twice(10),true),((false,21),1));Tuple<Tuple<int,bool>,int> u=((t.0.0+t.1.0.1,t.0.1),t.1.1);if(u.0.1&&!t.1.0.0){return u.0.0+u.1;}else{return 0;}}";
    let scalar = "int twice(int x){return x+x;} int main(){int a=twice(10);bool b=true;bool c=false;int d=21;int e=1;int f=a+d;bool g=b;int h=e;if(g&&!c){return f+h;}else{return 0;}}";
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
    assert_eq!(run(source), vm::Outcome::Value(vm::Value::Int(42)));
}
#[test]
fn nested_depth_first_evaluation_and_bounds() {
    for (s, k) in [
        (
            "int main(){Tuple<Tuple<int>,int> t=((1/0,),9223372036854775807+1);return 42;}",
            vm::TrapKind::DivisionByZero,
        ),
        (
            "int main(){Tuple<int,Tuple<int>> t=(9223372036854775807+1,(1/0,));return 42;}",
            vm::TrapKind::Overflow,
        ),
    ] {
        assert!(durc::next::check(s).is_ok());
        let vm::Outcome::Trap(t) = run(s) else {
            panic!("lost nested leaf trap")
        };
        assert_eq!(t.kind, k);
    }
    let group_type = "Tuple<int,int,int,int,int,int,int,int>";
    let group_value = "(1,2,3,4,5,6,7,42)";
    let types = [group_type; 4].join(",");
    let values = [group_value; 4].join(",");
    let max = format!("int main(){{Tuple<{types}> t=({values});return t.3.7;}}");
    assert!(durc::next::check(&max).is_ok());
    assert_eq!(run(&max), vm::Outcome::Value(vm::Value::Int(42)));
    let excess = format!("int main(){{Tuple<{types},int> t=({values},0);return t.3.7;}}");
    assert!(durc::next::check(&excess).is_ok());
    assert!(ir::lower(&excess).unwrap_err().contains("leaf bound"));
    let depth4 = "int main(){Tuple<Tuple<Tuple<Tuple<int>>>> t=((((1,),),),);return t.0.0.0.0;}";
    assert!(ir::lower(depth4).is_err());
}
#[test]
fn nested_aggregate_escape_or_shape_invalid_refused() {
    for s in [
        "int main(){Tuple<Tuple<int>,bool> t=((1,),true);Tuple<int> a=t.0;return a.0;}",
        "int main(){Tuple<Tuple<int>,bool> t=((1,),true);Tuple<Tuple<int>,bool> a=(t.0,t.1);return a.0.0;}",
        "int main(){Tuple<Tuple<int>,bool> t=((1,),true);return t.0;}",
        "int main(){Tuple<Tuple<int>,bool> t=((1,),true);return t.0.1;}",
        "int main(){Tuple<Tuple<int>,bool> t=((true,),true);return 0;}",
        "int main(){Tuple<Tuple<int>,bool> t=((1,),true);return ((1,),false).0.0;}",
        "int main(){int genesis_tuple_1_0_0=1;Tuple<Tuple<int>,bool> t=((1,),true);return t.0.0;}",
        "int main(){Tuple<Tuple<int>,bool> t=((1,),true);if(true){return t.0.0;}else{Tuple<int> a=t.0;return a.0;}}",
    ] {
        assert!(
            ir::lower(s).is_err(),
            "admitted unsupported nested tuple {s}"
        );
    }
}
