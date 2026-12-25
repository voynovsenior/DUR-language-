#![forbid(unsafe_code)]
use durc::next::{genesis_typed as ir, genesis_typed_vm as vm};
#[test]
fn explicit_pure_static_both_scalar_receivers() {
    let source="trait Pick{pure static Self choose(Self a,Self b,bool flag);}
impl Pick for int{static int choose(int a,int b,bool flag){if(flag){return a;}else{return b;}}}
impl Pick for bool{static bool choose(bool a,bool b,bool flag){if(flag){return a;}else{return b;}}}
int main(){if(Pick::bool::choose(true,false,true)){return Pick::int::choose(42,0,true);}else{return 0;}}";
    assert!(durc::next::check(source).is_ok());
    let m = ir::lower(source).unwrap();
    let a = m
        .functions
        .iter()
        .find(|f| f.name == "__genesis_trait_Pick_bool_choose")
        .unwrap();
    let b = m
        .functions
        .iter()
        .find(|f| f.name == "__genesis_trait_Pick_i64_choose")
        .unwrap();
    assert_eq!(a.ret, ir::ScalarType::Bool);
    assert_eq!(b.ret, ir::ScalarType::Int);
    for f in [false, true] {
        for x in [false, true] {
            for y in [false, true] {
                assert_eq!(
                    vm::execute(
                        &m,
                        &a.name,
                        &[vm::Value::Bool(x), vm::Value::Bool(y), vm::Value::Bool(f)],
                        65536,
                        0
                    )
                    .unwrap()
                    .outcome,
                    vm::Outcome::Value(vm::Value::Bool(if f { x } else { y }))
                );
            }
        }
        for x in [i64::MIN, 0, i64::MAX] {
            for y in [i64::MIN, 0, i64::MAX] {
                assert_eq!(
                    vm::execute(
                        &m,
                        &b.name,
                        &[vm::Value::Int(x), vm::Value::Int(y), vm::Value::Bool(f)],
                        65536,
                        0
                    )
                    .unwrap()
                    .outcome,
                    vm::Outcome::Value(vm::Value::Int(if f { x } else { y }))
                );
            }
        }
    }
    assert_eq!(
        vm::execute(&m, "main", &[], 65536, 0).unwrap().outcome,
        vm::Outcome::Value(vm::Value::Int(42))
    );
    assert_eq!(ir::decode(&m.encode()).unwrap(), m);
    assert_eq!(ir::lower(source).unwrap().encode(), m.encode());
}
#[test]
fn explicit_trait_matches_handwritten_monomorph() {
    let source = "trait Read{pure static int calc(Self x,int y);}
impl Read for bool{static int calc(bool x,int y){if(x){return y+1;}else{return y-1;}}}
int main(){return Read::bool::calc(true,41);}";
    let mono =
        "pure int __genesis_trait_Read_bool_calc(bool x,int y){if(x){return y+1;}else{return y-1;}}
int main(){return __genesis_trait_Read_bool_calc(true,41);}";
    let m = ir::lower(source).unwrap();
    let n = ir::lower(mono).unwrap();
    for (x, y) in m.functions.iter().zip(&n.functions) {
        assert_eq!(
            (&x.name, &x.params, x.ret, &x.ops),
            (&y.name, &y.params, y.ret, &y.ops)
        );
    }
}
#[test]
fn unsupported_trait_forms_and_effects_rejected() {
    for s in [
        "trait Read{static int calc(Self x);}impl Read for int{static int calc(int x){return x;}}int main(){return Read::int::calc(42);}",
        "trait Read{pure static int calc(Self x){return 42;}}impl Read for int{}int main(){return Read::int::calc(0);}",
        "trait Read{pure static int calc(Self x);}impl Read for int{static int calc(int x){return x;}}int main(){return Read::auto::calc(42);}",
        "trait Read{pure static int calc(Self x);}impl Read for int{static int calc(int x){return x;}}int main(){return 42;}",
        "trait Read{pure static int calc(Self x);}impl Read for bool{static int calc(bool x){return 42;}}int main(){return Read::int::calc(42);}",
        "trait Read{pure static int calc(Self x);}impl Read for int{static int calc(int x){return print_text(\"x\");}}int main(){return Read::int::calc(42);}",
        "trait Read{pure static int calc(Self x);}impl Read for int{static int calc(int x){return x;}}int __genesis_trait_Read_i64_calc(int x){return 0;}int main(){return Read::int::calc(42);}",
        "trait Read{type R;pure static Self::R calc(Self x);}impl Read for int{type R=int;static int calc(int x){return x;}}int main(){return Read::int::calc(42);}",
        "trait Read{pure static int calc(Self x);pure static int calc2(Self x);}impl Read for int{static int calc(int x){return x;}static int calc2(int x){return x;}}int main(){return Read::int::calc(42);}",
        "trait Read{pure static int calc(Self x);}impl Read for int{static int calc(int x){return x;}}T f<T>(T x){return x;}int main(){return Read::int::calc(f::<int>(42));}",
        "trait Read{pure static int calc(Self x);}impl Read for int{static int calc(int x){return Read::int::calc(x);}}int main(){return Read::int::calc(42);}"
    ] {assert!(ir::lower(s).is_err(),"accepted {s}");}
}
