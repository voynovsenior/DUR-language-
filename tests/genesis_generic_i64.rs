use durc::next::genesis::{decode, lower, Module, Op};
use durc::next::genesis_recover::recover;
use durc::next::genesis_vm::{execute, Outcome};
use durc::next::{check, check_deterministic};

fn run(source: &str) -> Module {
    assert!(check(source).is_ok(), "{source}: {:?}", check(source));
    let m = lower(source).unwrap();
    assert_eq!(decode(&m.encode()).unwrap(), m);
    assert_eq!(
        execute(&m, "main", &[], 100, 0).unwrap().outcome,
        Outcome::Value(42)
    );
    m
}

#[test]
fn inferred_and_explicit_i64_specializations_are_one_function() {
    let source = "T id<T>(T a){return a;} int main(){return id(42);}";
    let m = run(source);
    assert!(
        check_deterministic(source).is_err(),
        "legacy deterministic profile must stay unchanged"
    );
    assert_eq!(
        m.encode(),
        "DURIR 2 i64-checked\nfn id 20 21 a\narg 0\nend\nfn main 42 48\nconst 42\ncall 0\nend\n"
    );
    let source =
        "pure T id<T>(T a){T b=a;return b;} int main(){return id::<int>(21)+id::<int64>(21);}";
    let m = run(source);
    assert_eq!(m.functions.len(), 2);
    assert_eq!(m.functions[0].name, "id");
    assert_eq!(m.functions[0].ops, [Op::Arg(0), Op::Bind(0), Op::Local(0)]);
    assert_eq!(
        m.functions[1]
            .ops
            .iter()
            .filter(|op| **op == Op::Call(0))
            .count(),
        2
    );
}

#[test]
fn chained_templates_local_inference_and_terminal_logic() {
    let source="T id<T>(T a){return a;} U choose<U>(U a,U b,int n){auto v=id(a);if(n==0){return v;}else{return id(b);}} int main(){return choose(42,1,0);}";
    let m = run(source);
    assert_eq!(m.functions.len(), 3);
    assert!(m.encode().starts_with("DURIR 3 "));
    assert_eq!(
        m.functions
            .iter()
            .map(|f| f.name.as_str())
            .collect::<Vec<_>>(),
        ["choose", "id", "main"]
    );
    let recovered = recover(&m).unwrap();
    assert!(!recovered.contains("<T>"));
    let concrete = lower(&recovered).unwrap();
    for (a, b) in m.functions.iter().zip(&concrete.functions) {
        assert_eq!((&a.name, &a.params, &a.ops), (&b.name, &b.params, &b.ops));
    }
    assert_eq!(
        execute(&concrete, "main", &[], 100, 0).unwrap().outcome,
        Outcome::Value(42)
    );
}

#[test]
fn original_type_errors_cannot_be_repaired_by_substitution() {
    for s in [
        "T bad<T>(T x){return 1;} int main(){return bad(42);}",
        "T bad<T>(T x,T y){return x+y;} int main(){return bad(20,22);}",
        "T bad<T>(T x){T y=42;return y;} int main(){return bad(42);}",
    ] {
        assert!(check(s).is_err(), "{s}");
        assert!(lower(s).is_err(), "{s}");
    }
}

#[test]
fn explicit_inferred_non_i64_and_dead_calls_are_rejected_after_real_check() {
    for s in [
        "T id<T>(T a){return a;} int main(){if(id(true)){return 1;}else{return 0;}}",
        "T id<T>(T a){return a;} int main(){if(id::<bool>(true)){return 1;}else{return 0;}}",
        "int witness<T>(T a){return 0;} int main(){if(false){return witness(true);}else{return 42;}}",
        "int witness<T>(T a){return 0;} int hidden(){return witness::<bool>(false);} int main(){return 42;}",
        "T id<T>(T a){return a;} int main(){if(id(1)==42||id(true)){return 1;}else{return 0;}}",
    ] {
        assert!(check(s).is_ok(),"ordinary checker must admit this non-Genesis program: {s}: {:?}",check(s));
        assert!(lower(s).is_err(),"{s}");
    }
}

#[test]
fn bound_or_multiple_params_and_unsupported_body_stay_refused() {
    for s in [
        "T first<T,U>(T a,U b){return a;} int main(){return first(42,0);}",
        "trait Marker{} impl Marker for int{} T id<T:Marker>(T a){return a;} int main(){return id(42);}",
        "T id<T>(T a){mut T b=a;return b;} int main(){return id(42);}",
        "T id<T>(T a){if(true){T b=a;return b;}else{return a;}} int main(){return id(42);}",
        "T id<T>(T a){return id(a);} int main(){return id(42);}",
        "T id<T>(T a){return a;} int main(){return id::<int,int>(42);}",
        "T id<T>(T a){return a;} int main(){return id::<bool>(42);}",
        "T id<T>(T a){return a;} struct Other{int x;} int main(){return id(42);}",
        "T id<T>(T a){return a;} bool unused(bool x){return x;} int main(){return id(42);}",
    ] {assert!(lower(s).is_err(),"{s}");}

    // Unused valid declarations are still checked and represented by the one
    // concrete i64 signature, not silently deleted.
    let m = run("T unused<T>(T a){return a;} int main(){return 42;}");
    assert_eq!(m.functions.len(), 2);
    assert_eq!(
        execute(&m, "unused", &[-123], 100, 0).unwrap().outcome,
        Outcome::Value(-123)
    );
}
