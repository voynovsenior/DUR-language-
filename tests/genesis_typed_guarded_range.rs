#![forbid(unsafe_code)]
use durc::next::{genesis_typed as ir, genesis_typed_vm as vm};
#[test]
fn exact_guarded_dynamic_count_and_user_fallback() {
    let src="int f(int n){if(n>=0&&n<=7){mut int total=0;for(int i in 0..n){total+=i;}return total;}else{return -1;}}int main(){return f(4);}";
    assert!(durc::next::check(src).is_ok());
    let m = ir::lower(src).unwrap();
    for n in [i64::MIN, -1, 0, 1, 2, 3, 4, 5, 6, 7, 8, i64::MAX] {
        let r = vm::execute(&m, "f", &[vm::Value::Int(n)], 65536, 4096).unwrap();
        let valid = (0..=7).contains(&n);
        assert_eq!(
            r.outcome,
            vm::Outcome::Value(vm::Value::Int(if valid { n * (n - 1) / 2 } else { -1 }))
        );
        let helper = r
            .trace
            .iter()
            .filter(|e| {
                e.function.starts_with("dur_genesis_guarded_range_")
                    && e.pc == 0
                    && e.phase == vm::Phase::Before
            })
            .collect::<Vec<_>>();
        assert_eq!(helper.len(), usize::from(valid));
        if valid {
            assert!(helper[0].function.ends_with(&format!("_{n}")));
        }
    }
}
#[test]
fn only_selected_helper_evaluates_prefix_and_checked_trap() {
    let src="int f(int n,int x){if(n>=0&&n<=7){mut int total=x;for(int i in 0..n){total+=1;}return total;}else{return 42;}}int main(){return f(0,0);}";
    let m = ir::lower(src).unwrap();
    for (n, x, y) in [(0, i64::MAX, i64::MAX), (7, 0, 7), (8, i64::MAX, 42)] {
        assert_eq!(
            vm::execute(&m, "f", &[vm::Value::Int(n), vm::Value::Int(x)], 65536, 0)
                .unwrap()
                .outcome,
            vm::Outcome::Value(vm::Value::Int(y))
        );
    }
    assert!(
        matches!(vm::execute(&m,"f",&[vm::Value::Int(1),vm::Value::Int(i64::MAX)],65536,0).unwrap().outcome,vm::Outcome::Trap(t) if t.kind==vm::TrapKind::Overflow)
    );
}
#[test]
fn wrong_guard_or_unproven_bounds_refused() {
    for s in ["int f(int n){if(n>=0&&n<=8){mut int x=0;for(int i in 0..n){x+=i;}return x;}else{return 0;}}int main(){return f(1);}","int f(int n){if(n>0&&n<=7){mut int x=0;for(int i in 0..n){x+=i;}return x;}else{return 0;}}int main(){return f(1);}","int f(int n,int m){if(n>=0&&n<=7){mut int x=0;for(int i in 0..m){x+=i;}return x;}else{return 0;}}int main(){return f(1,1);}","int f(int n){if(n>=0&&n<=7){mut int x=0;for(int i in 1..n){x+=i;}return x;}else{return 0;}}int main(){return f(1);}","int f(int n){if(n>=0&&n<=7){int n=10;mut int x=0;for(int i in 0..n){x+=i;}return x;}else{return 0;}}int main(){return f(1);}"]{assert!(ir::lower(s).is_err(),"{s}");}
}
