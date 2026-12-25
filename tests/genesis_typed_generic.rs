#![forbid(unsafe_code)]
use durc::next::{genesis_typed as ir, genesis_typed_vm as vm};
#[test]
fn explicit_per_template_scalar_specialization() {
    let source = "T keep<T>(T a){T b=a;return b;} T num<T>(T a){return a;} int main(){if(keep::<bool>(true)){return num::<int>(42);}else{return 0;}}";
    let m = ir::lower(source).unwrap();
    let keep = m.functions.iter().find(|f| f.name == "keep").unwrap();
    assert_eq!(keep.ret, ir::ScalarType::Bool);
    assert_eq!(keep.params[0].1, ir::ScalarType::Bool);
    let num = m.functions.iter().find(|f| f.name == "num").unwrap();
    assert_eq!(num.ret, ir::ScalarType::Int);
    assert_eq!(
        vm::execute(&m, "main", &[], 65536, 0).unwrap().outcome,
        vm::Outcome::Value(vm::Value::Int(42))
    );
    assert_eq!(ir::decode(&m.encode()).unwrap(), m);
}
#[test]
fn refuses_implicit_unused_and_invalid_generic() {
    for s in [
        "T id<T>(T a){return a;} int main(){return id(42);}",
        "T id<T>(T a){return a;} int main(){return 0;}",
        "T id<T>(T a){return true;} int main(){if(id::<bool>(true)){return 1;}else{return 0;}}",
        "T id<T>(T a){return a;} int main(){return id::<int>(true);}",
    ] {
        assert!(ir::lower(s).is_err(), "{s}");
    }
}

#[test]
fn same_specialization_across_calls_and_terminal_branches_matches_monomorph() {
    let source = "T choose<T>(bool flag,T a,T b){T x=a;if(flag){return x;}else{return b;}}
bool constant<T>(T unused){return true;}
bool neg(bool x){return !x;}
bool leaf(bool x){return choose::<bool>(constant::<bool>(x),x,neg(x));}
int main(){if(leaf(choose::<bool>(false,false,true))){return 42;}else{return 0;}}";
    let mono = "bool choose(bool flag,bool a,bool b){bool x=a;if(flag){return x;}else{return b;}}
bool constant(bool unused){return true;}
bool neg(bool x){return !x;}
bool leaf(bool x){return choose(constant(x),x,neg(x));}
int main(){if(leaf(choose(false,false,true))){return 42;}else{return 0;}}";
    assert!(durc::next::check(source).is_ok());
    let a = ir::lower(source).unwrap();
    let b = ir::lower(mono).unwrap();
    for (x, y) in a.functions.iter().zip(&b.functions) {
        assert_eq!(
            (&x.name, &x.params, x.ret, &x.ops),
            (&y.name, &y.params, y.ret, &y.ops)
        );
    }
    assert_eq!(a.functions.len(), b.functions.len());
    for x in [true, false] {
        for y in [true, false] {
            for flag in [true, false] {
                let args = [
                    vm::Value::Bool(flag),
                    vm::Value::Bool(x),
                    vm::Value::Bool(y),
                ];
                assert_eq!(
                    vm::execute(&a, "choose", &args, 65536, 0).unwrap().outcome,
                    vm::Outcome::Value(vm::Value::Bool(if flag { x } else { y }))
                );
            }
        }
    }
    let report = vm::execute(&a, "main", &[], 65536, 0).unwrap();
    assert_eq!(report.outcome, vm::Outcome::Value(vm::Value::Int(42)));
}

#[test]
fn generic_recheck_refuses_nested_generic_and_non_parametric_bodies() {
    for s in [
        "T id<T>(T a){return 1;} int main(){return id::<int>(42);}",
        "T id<T>(T a){return a+1;} int main(){return id::<int>(42);}",
        "T id<T>(T a){return a;} T wrap<T>(T a){return id(a);} int main(){return wrap::<int>(42);}",
        "T id<T>(T a){return a;} T wrap<T>(T a){return id::<T>(a);} int main(){return wrap::<int>(42);}",
        "T rec<T>(T a){return rec(a);} int main(){return rec::<int>(42);}",
        "T id<T>(T a){mut T x=a;return x;} int main(){return id::<int>(42);}",
        "T id<T>(T a){if(true){T x=a;return x;}else{return a;}} int main(){return id::<int>(42);}",
        "T foo<T,U,V>(T a,U b,V c){return a;} int main(){return foo::<int,bool,int>(42,true,0);}",
        "int f<T>(int a){return a;} int main(){return f::<int>(42);}",
        "T unused<T>(T a){return a;} T id<T>(T a){return a;} int main(){return id::<int>(42);}",
        "T id<T>(T a){return a;} int main(){return id::<int>(42)+id(1);}",
    ] {
        assert!(ir::lower(s).is_err(), "accepted {s}");
    }
}

#[test]
fn explicit_multi_scalar_specialization_preserves_types_order_and_locations() {
    let source = "T keep<T>(T a){T b=a;return b;}
bool flag(bool x){return keep::<bool>(keep::<bool>(x));}
int main(){if(flag(true)){return keep::<int>(42);}else{return keep::<int>(0);}}";
    assert!(durc::next::check(source).is_ok());
    let m = ir::lower(source).unwrap();
    let names = m
        .functions
        .iter()
        .map(|f| f.name.as_str())
        .collect::<Vec<_>>();
    assert_eq!(
        names,
        ["flag", "keep__genesis_bool", "keep__genesis_i64", "main"]
    );
    let b = &m.functions[1];
    let i = &m.functions[2];
    assert_eq!(b.ret, ir::ScalarType::Bool);
    assert_eq!(i.ret, ir::ScalarType::Int);
    assert_eq!(b.params, [("a".into(), ir::ScalarType::Bool)]);
    assert_eq!(i.params, [("a".into(), ir::ScalarType::Int)]);
    assert_eq!(b.span, i.span);
    assert_eq!(b.ops, i.ops);
    assert_eq!(ir::decode(&m.encode()).unwrap(), m);
    assert_eq!(ir::lower(source).unwrap().encode(), m.encode());
    for x in [false, true] {
        assert_eq!(
            vm::execute(&m, &b.name, &[vm::Value::Bool(x)], 65536, 0)
                .unwrap()
                .outcome,
            vm::Outcome::Value(vm::Value::Bool(x))
        );
    }
    for x in [i64::MIN, -1, 0, 42, i64::MAX] {
        assert_eq!(
            vm::execute(&m, &i.name, &[vm::Value::Int(x)], 65536, 0)
                .unwrap()
                .outcome,
            vm::Outcome::Value(vm::Value::Int(x))
        );
    }
    assert!(vm::execute(&m, "keep", &[vm::Value::Int(1)], 65536, 0).is_err());
    assert_eq!(
        vm::execute(&m, "main", &[], 65536, 0).unwrap().outcome,
        vm::Outcome::Value(vm::Value::Int(42))
    );
}

#[test]
fn explicit_choices_include_dead_ordinary_functions_and_terminal_branches() {
    for s in [
        "T id<T>(T a){return a;} int dead(){return id::<int>(42);} int main(){if(id::<bool>(true)){return 1;}else{return 0;}}",
        "T id<T>(T a){return a;} int main(){if(true){return id::<int>(42);}else{if(id::<bool>(false)){return 0;}else{return 1;}}}",
    ] {
        let m = ir::lower(s).unwrap();
        assert!(m.functions.iter().any(|f| f.name == "id__genesis_bool"));
        assert!(m.functions.iter().any(|f| f.name == "id__genesis_i64"));
        assert!(!m.functions.iter().any(|f| f.name == "id"));
    }
    let mono = "T id<T>(T a){return a;} bool f(){return id::<bool>(true);} int main(){if(f()){return 1;}else{return 0;}}";
    let m = ir::lower(mono).unwrap();
    assert!(m.functions.iter().any(|f| f.name == "id"));
    assert!(!m
        .functions
        .iter()
        .any(|f| f.name.starts_with("id__genesis_")));
}

#[test]
fn generated_collision_and_concrete_expansion_bounds_fail_closed() {
    for s in [
        "T id<T>(T a){return a;} bool id__genesis_bool(bool x){return x;} int main(){if(id::<bool>(true)){return id::<int>(42);}else{return 0;}}",
        "T id<T>(T a){return a;} int id__genesis_i64(int x){return x;} int main(){if(id::<bool>(true)){return id::<int>(42);}else{return 0;}}",
        "T id<T>(T a){return a;} int main(){int id__genesis_i64=5;if(id::<bool>(true)){return id::<int>(id__genesis_i64);}else{return 0;}}",
        "T id<T>(T a){return a;} int f(int id__genesis_i64){return id__genesis_i64;} int main(){if(id::<bool>(true)){return id::<int>(42);}else{return 0;}}",
    ] {
        assert!(durc::next::check(s).is_ok(), "not originally admitted {s}");
        let e = ir::lower(s).unwrap_err();
        assert!(e.contains("specialization generated name collision"), "{e}");
    }
    let long = "a".repeat(120);
    let single = format!("T {long}<T>(T a){{return a;}} int main(){{return {long}::<int>(42);}}");
    assert!(ir::lower(&single).is_ok());
    let multi = format!(
        "T {long}<T>(T a){{return a;}} int main(){{if({long}::<bool>(true)){{return {long}::<int>(42);}}else{{return 0;}}}}"
    );
    assert!(ir::lower(&multi)
        .unwrap_err()
        .contains("generated name collision or limit"));
    let base = "T id<T>(T a){return a;} int main(){if(id::<bool>(true)){return id::<int>(42);}else{return 0;}}";
    let mut at_limit = base.to_owned();
    for n in 0..125 {
        at_limit.push_str(&format!("int filler{n}(){{return 0;}}"));
    }
    assert_eq!(ir::lower(&at_limit).unwrap().functions.len(), 128);
    at_limit.push_str("int excess(){return 0;}");
    assert!(ir::lower(&at_limit)
        .unwrap_err()
        .contains("128 concrete functions"));
}

#[test]
fn concrete_specializations_inside_templates_match_monomorph() {
    let source = "T id<T>(T a){return a;}\nT wrap<T>(T a){bool yes=id::<bool>(true);int n=id::<int>(42);if(yes && n==42){return a;}else{return a;}}\nint main(){if(wrap::<bool>(true)){return wrap::<int>(42);}else{return 0;}}";
    let mono = "bool id__genesis_bool(bool a){return a;}\nint id__genesis_i64(int a){return a;}\nbool wrap__genesis_bool(bool a){bool yes=id__genesis_bool(true);int n=id__genesis_i64(42);if(yes && n==42){return a;}else{return a;}}\nint wrap__genesis_i64(int a){bool yes=id__genesis_bool(true);int n=id__genesis_i64(42);if(yes && n==42){return a;}else{return a;}}\nint main(){if(wrap__genesis_bool(true)){return wrap__genesis_i64(42);}else{return 0;}}";
    assert!(durc::next::check(source).is_ok());
    let m = ir::lower(source).unwrap();
    let n = ir::lower(mono).unwrap();
    assert_eq!(m.functions.len(), n.functions.len());
    for (x, y) in m.functions.iter().zip(&n.functions) {
        assert_eq!(
            (&x.name, &x.params, x.ret, &x.ops),
            (&y.name, &y.params, y.ret, &y.ops)
        );
    }
    assert_eq!(m, ir::decode(&m.encode()).unwrap());
    assert_eq!(m.encode(), ir::lower(source).unwrap().encode());
    for x in [false, true] {
        assert_eq!(
            vm::execute(&m, "wrap__genesis_bool", &[vm::Value::Bool(x)], 65536, 0)
                .unwrap()
                .outcome,
            vm::Outcome::Value(vm::Value::Bool(x))
        );
    }
    for x in [i64::MIN, -1, 0, 42, i64::MAX] {
        assert_eq!(
            vm::execute(&m, "wrap__genesis_i64", &[vm::Value::Int(x)], 65536, 0)
                .unwrap()
                .outcome,
            vm::Outcome::Value(vm::Value::Int(x))
        );
    }
    assert_eq!(
        vm::execute(&m, "main", &[], 65536, 0).unwrap().outcome,
        vm::Outcome::Value(vm::Value::Int(42))
    );
}

#[test]
fn template_nested_calls_check_all_paths_and_graph_bounds() {
    let ok = "T id<T>(T a){return a;} T mid<T>(T a){bool x=id::<bool>(true);return a;} T outer<T>(T a){int x=mid::<int>(1);return a;} int main(){return outer::<int>(42);}";
    assert!(durc::next::check(ok).is_ok());
    let m = ir::lower(ok).unwrap();
    assert_eq!(
        m.functions
            .iter()
            .map(|f| f.name.as_str())
            .collect::<Vec<_>>(),
        ["id", "main", "mid", "outer"]
    );
    assert_eq!(
        vm::execute(&m, "main", &[], 65536, 0).unwrap().outcome,
        vm::Outcome::Value(vm::Value::Int(42))
    );
    for s in [
        "T id<T>(T a){return a;} T wrap<T>(T a){return id::<T>(a);} int main(){return wrap::<int>(42);}",
        "T id<T>(T a){return a;} T wrap<T>(T a){int x=id(1);return a;} int main(){return wrap::<int>(42);}",
        "T id<T>(T a){return a;} T wrap<T>(T a){int x=id::<int>(true);return a;} int main(){return wrap::<int>(42);}",
        "T recur<T>(T a){int x=recur::<int>(1);return a;} int main(){return recur::<int>(42);}",
        "T a<T>(T x){int y=b::<int>(0);return x;} T b<T>(T x){int y=a::<int>(0);return x;} int main(){return a::<int>(42);}",
        "T a<T>(T x){int y=b::<int>(0);return x;} T b<T>(T x){return x;} T unused<T>(T x){return x;} int main(){return a::<int>(42);}",
        "T id<T>(T a){return a;} T wrap<T>(T a){if(true){return a;}else{if(id(true)){return a;}else{return a;}}} int main(){return wrap::<int>(42);}",
    ] {
        assert!(
            ir::lower(s).is_err(),
            "admitted unsupported template call: {s}"
        );
    }
}

#[test]
fn two_scalar_generic_parameters_all_four_ordered_specializations() {
    let source = "B second<A,B>(A a,B b){A hold=a;B out=b;return out;}
int bbi(){if(second::<bool,bool>(false,true)){return 1;}else{return 0;}}
int bii(){return second::<bool,int>(true,41);}
bool ibi(){return second::<int,bool>(1,false);}
int iii(){return second::<int,int>(0,42);}
int main(){if(ibi()){return bbi()+bii();}else{return iii();}}";
    assert!(durc::next::check(source).is_ok());
    let m = ir::lower(source).unwrap();
    let shapes = [
        ("bool_bool", ir::ScalarType::Bool, ir::ScalarType::Bool),
        ("bool_i64", ir::ScalarType::Bool, ir::ScalarType::Int),
        ("i64_bool", ir::ScalarType::Int, ir::ScalarType::Bool),
        ("i64_i64", ir::ScalarType::Int, ir::ScalarType::Int),
    ];
    for (suffix, a, b) in shapes {
        let name = format!("second__genesis_{suffix}");
        let func = m.functions.iter().find(|f| f.name == name).unwrap();
        assert_eq!(func.params, [("a".into(), a), ("b".into(), b)]);
        assert_eq!(func.ret, b);
        let av = match a {
            ir::ScalarType::Bool => vec![vm::Value::Bool(false), vm::Value::Bool(true)],
            ir::ScalarType::Int => vec![
                vm::Value::Int(i64::MIN),
                vm::Value::Int(0),
                vm::Value::Int(i64::MAX),
            ],
        };
        let bv = match b {
            ir::ScalarType::Bool => vec![vm::Value::Bool(false), vm::Value::Bool(true)],
            ir::ScalarType::Int => vec![
                vm::Value::Int(i64::MIN),
                vm::Value::Int(0),
                vm::Value::Int(i64::MAX),
            ],
        };
        for x in &av {
            for y in &bv {
                assert_eq!(
                    vm::execute(&m, &name, &[*x, *y], 65536, 0).unwrap().outcome,
                    vm::Outcome::Value(*y)
                );
            }
        }
    }
    assert_eq!(m.encode(), ir::lower(source).unwrap().encode());
    assert_eq!(m, ir::decode(&m.encode()).unwrap());
    assert_eq!(
        vm::execute(&m, "main", &[], 65536, 0).unwrap().outcome,
        vm::Outcome::Value(vm::Value::Int(42))
    );
}

#[test]
fn two_scalar_specialization_matches_handwritten_monomorph_and_single_name() {
    let source="A first<A,B>(A a,B b){A keep=a;B unused=b;return keep;}
C outer<C,D>(C c,D d){int n=first::<int,bool>(42,true);bool y=first::<bool,int>(true,n);if(y){return c;}else{return c;}}
int main(){if(outer::<bool,int>(true,1)){return outer::<int,bool>(42,false);}else{return 0;}}";
    let mono="bool first__genesis_bool_i64(bool a,int b){bool keep=a;int unused=b;return keep;}
int first__genesis_i64_bool(int a,bool b){int keep=a;bool unused=b;return keep;}
bool outer__genesis_bool_i64(bool c,int d){int n=first__genesis_i64_bool(42,true);bool y=first__genesis_bool_i64(true,n);if(y){return c;}else{return c;}}
int outer__genesis_i64_bool(int c,bool d){int n=first__genesis_i64_bool(42,true);bool y=first__genesis_bool_i64(true,n);if(y){return c;}else{return c;}}
int main(){if(outer__genesis_bool_i64(true,1)){return outer__genesis_i64_bool(42,false);}else{return 0;}}";
    let m = ir::lower(source).unwrap();
    let n = ir::lower(mono).unwrap();
    assert_eq!(m.functions.len(), n.functions.len());
    for (x, y) in m.functions.iter().zip(&n.functions) {
        assert_eq!(
            (&x.name, &x.params, x.ret, &x.ops),
            (&y.name, &y.params, y.ret, &y.ops)
        );
    }
    let one =
        ir::lower("T pick<T,U>(T a,U b){return a;} int main(){return pick::<int,bool>(42,true);}")
            .unwrap();
    assert!(one.functions.iter().any(|f| f.name == "pick"));
    assert_eq!(
        vm::execute(&one, "main", &[], 65536, 0).unwrap().outcome,
        vm::Outcome::Value(vm::Value::Int(42))
    );
}

#[test]
fn two_scalar_fails_closed_for_wrong_arity_type_inference_and_collisions() {
    for s in [
        "T pick<T,U>(T a,U b){return a;} int main(){return pick::<int>(42,true);}",
        "T pick<T,U>(T a,U b){return a;} int main(){return pick::<int,bool>(42,1);}",
        "T pick<T,U>(T a,U b){return a;} int main(){return pick(42,true);}",
        "T pick<T,U>(T a,U b){return a;} int main(){return pick::<int,int,bool>(42,1);}",
        "T pick<T,U>(T a,int b){return a;} int main(){return pick::<int,bool>(42,1);}",
        "T pick<T,U>(T a,U b){return b;} int main(){return pick::<int,bool>(42,true);}",
        "T pick<T,U>(T a,U b){return a;} T wrap<T,U>(T a,U b){return pick::<T,U>(a,b);} int main(){return wrap::<int,bool>(42,true);}",
        "T pick<T,U>(T a,U b){return a;} int pick__genesis_i64_i64(int a,int b){return a;} int main(){if(pick::<bool,bool>(true,false)){return pick::<int,int>(42,1);}else{return 0;}}",
    ] {
        assert!(ir::lower(s).is_err(),"accepted {s}");
    }
}

#[test]
fn two_parameter_expansion_limit_and_collision_checks() {
    let source = "A first<A,B>(A a,B b){return a;} int main(){bool x=first::<bool,bool>(true,false);int y=first::<int,int>(21,0);if(first::<bool,int>(x,0)){return y+first::<int,bool>(21,false);}else{return 0;}}";
    let mut at_limit = source.to_owned();
    for n in 0..123 {
        at_limit.push_str(&format!("int filler{n}(){{return 0;}}"));
    }
    assert_eq!(ir::lower(&at_limit).unwrap().functions.len(), 128);
    at_limit.push_str("int excess(){return 0;}");
    assert!(ir::lower(&at_limit)
        .unwrap_err()
        .contains("128 concrete functions"));
    let collision = format!("{source} int first__genesis_i64_i64(int v){{return v;}}");
    assert!(durc::next::check(&collision).is_ok());
    assert!(ir::lower(&collision)
        .unwrap_err()
        .contains("generated name collision"));
}

#[test]
fn empty_marker_bounds_are_validated_then_erased() {
    let source="trait Ready{} impl Ready for int{} impl Ready for bool{} T keep<T:Ready>(T x){return x;} int main(){if(keep::<bool>(true)){return keep::<int>(42);}else{return 0;}}";
    let mono="bool keep__genesis_bool(bool x){return x;} int keep__genesis_i64(int x){return x;} int main(){if(keep__genesis_bool(true)){return keep__genesis_i64(42);}else{return 0;}}";
    assert!(durc::next::check(source).is_ok());
    let m = ir::lower(source).unwrap();
    let n = ir::lower(mono).unwrap();
    for (x, y) in m.functions.iter().zip(&n.functions) {
        assert_eq!(
            (&x.name, &x.params, x.ret, &x.ops),
            (&y.name, &y.params, y.ret, &y.ops)
        );
    }
    assert_eq!(m, ir::decode(&m.encode()).unwrap());
    assert_eq!(
        vm::execute(&m, "main", &[], 65536, 0).unwrap().outcome,
        vm::Outcome::Value(vm::Value::Int(42))
    );
}

#[test]
fn two_scalar_params_validate_independent_marker_bounds() {
    let source="trait Numeric{}trait Flag{}impl Numeric for int{}impl Flag for bool{} T first<T:Numeric,U:Flag>(T x,U y){U y2=y;return x;} int main(){return first::<int,bool>(42,true);}";
    let m = ir::lower(source).unwrap();
    assert_eq!(
        vm::execute(&m, "main", &[], 65536, 0).unwrap().outcome,
        vm::Outcome::Value(vm::Value::Int(42))
    );
    let multiple="trait A{}trait B{}impl A for int{}impl B for int{} T keep<T:A+B>(T a){return a;}int main(){return keep::<int>(42);}";
    let m = ir::lower(multiple).unwrap();
    assert_eq!(
        vm::execute(&m, "main", &[], 65536, 0).unwrap().outcome,
        vm::Outcome::Value(vm::Value::Int(42))
    );
}

#[test]
fn marker_bounds_fail_closed_for_unfulfilled_and_non_marker_features() {
    for s in [
        "trait Ready{} T keep<T:Ready>(T a){return a;}int main(){return keep::<int>(42);}",
        "trait Ready{} impl Ready for bool{} T keep<T:Ready>(T a){return a;}int main(){return keep::<int>(42);}",
        "trait A{}trait B{}impl A for int{} T keep<T:A+B>(T a){return a;}int main(){return keep::<int>(42);}",
        "trait A{}trait B{}impl A for int{}impl B for bool{} T first<T:A,U:B>(T a,U b){return a;}int main(){if(first::<bool,int>(true,42)){return 1;}else{return 0;}}",
        "trait Ready{}impl Ready for int{} T keep<T:Ready>(T a){return a;}int main(){return keep(42);}",
        "trait Ready{}impl Ready for int{} T keep<T>(T a){return a;}int main(){return keep::<int>(42);}",
        "trait A{}trait B:A{}impl A for int{}impl B for int{} T keep<T:B>(T a){return a;}int main(){return keep::<int>(42);}",
        "trait A{}impl A for int{}impl A for uint64{} T keep<T:A>(T a){return a;}int main(){return keep::<int>(42);}",
        "trait Ready{pure static int m(Self x);}impl Ready for int{pure static int m(int x){return x;}} T keep<T:Ready>(T a){return a;}int main(){return keep::<int>(42);}",
    ] { assert!(ir::lower(s).is_err(),"accepted {s}"); }
}
