#![forbid(unsafe_code)]
use durc::next::{genesis_typed as ir, genesis_typed_vm as vm};
const D: &str = "enum State{Idle,Ready,Fail}";
fn wrap(body: &str) -> String {
    format!("{D} int choose(bool b,int x){{{body}}}int main(){{return choose(true,41);}}")
}
#[test]
fn dynamic_selection_preserves_lazy_arms_and_roundtrips() {
    let src=wrap("mut State s=State::Idle;if(b){s=State::Ready;}else{s=State::Fail;}match(s){State::Fail=>{return 1/0;},State::Ready=>{return x+1;},State::Idle=>{return 77;}}");
    let m = ir::lower(&src).unwrap();
    assert_eq!(m, ir::decode(&m.encode()).unwrap());
    for x in [-9223372036854775808, -100, -1, 0, 41, 12345, i64::MAX] {
        for b in [true, false] {
            let res = vm::execute(
                &m,
                "choose",
                &[vm::Value::Bool(b), vm::Value::Int(x)],
                10000,
                0,
            )
            .unwrap()
            .outcome;
            match (b, x.checked_add(1), res) {
                (true, Some(y), vm::Outcome::Value(vm::Value::Int(z))) => assert_eq!(y, z),
                (true, None, vm::Outcome::Trap(t)) => assert_eq!(t.kind, vm::TrapKind::Overflow),
                (false, _, vm::Outcome::Trap(t)) => {
                    assert_eq!(t.kind, vm::TrapKind::DivisionByZero)
                }
                r => panic!("{r:?}"),
            }
        }
    }
    for target in ["c", "rust", "python", "go"] {
        assert!(durc::next::genesis_typed_morph::emit(&m, target).is_ok());
    }
}
#[test]
fn all_constructor_arm_orders_and_wildcards() {
    let names = ["Idle", "Ready", "Fail"];
    for (k, name) in names.iter().enumerate() {
        for first in 0..3 {
            for second in 0..3 {
                if first == second {
                    continue;
                }
                let last = 3 - first - second;
                for wildcard in [false, true] {
                    let tail = if wildcard {
                        "_".into()
                    } else {
                        format!("State::{}", names[last])
                    };
                    let s=wrap(&format!("State s=State::{name};match(s){{State::{}=>{{return {first};}},State::{}=>{{return {second};}},{tail}=>{{return {last};}}}}",names[first],names[second]));
                    let r = vm::execute(&ir::lower(&s).unwrap(), "main", &[], 10000, 0).unwrap();
                    assert_eq!(r.outcome, vm::Outcome::Value(vm::Value::Int(k as i64)));
                }
            }
        }
    }
}
#[test]
fn rejects_partial_unguarded_or_out_of_profile() {
    for s in [
 wrap("State s=State::Idle;match(s){State::Idle=>{return 1;}}"),
 wrap("State s=State::Idle;match(s){State::Idle=>{return 1;},State::Idle=>{return 2;},_=>{return 0;}}"),
 wrap("State s=State::Idle;match(s){State::Idle=>{return 1;},_=>{return true;}}"),
 wrap("State s=State::Idle;match(s){State::Idle=>{return 1;},_=>{int y=42;return y;}}"),
 wrap("mut State s=State::Idle;if(b){s=State::Ready;}else{s=State::Unknown;}match(s){_=>{return 42;}}"),
 wrap("State s=State::Idle;match(s){_=>{return s;}}"),
 wrap("auto s=State::Idle;match(s){_=>{return 42;}}"),
 wrap("return 42;"),
 "enum E{A(int),B} int main(){mut E e=E::A(2);match(e){E::A(x)=>{return x;},_=>{return 0;}}}".into(),
 "enum E{A,B} int f(E e){match(e){_=>{return 0;}}} int main(){return f(E::A);}".into(),
 "enum E{A,B,C,D,F,G,H,I,J} int main(){E e=E::B;match(e){_=>{return 0;}}}".into(),
 ]{assert!(ir::lower(&s).is_err(),"unexpectedly admitted {s}");}
}
