//! Independent typed recovery and conservative static resource envelope tests.
use durc::next::genesis_typed::{lower, Op, ScalarType};
use durc::next::genesis_typed_aux::{plan, recover, CAPABILITIES, EFFECTS};

fn roundtrip(source: &str) -> String {
    let original = lower(source).expect("source lowered");
    let text = recover(&original).expect("exact editable recovery");
    let result = lower(&text).expect("re-lower recovered source");
    assert_eq!(original.functions.len(), result.functions.len());
    for (a, b) in original.functions.iter().zip(&result.functions) {
        assert_eq!(
            (&a.name, &a.params, a.ret, &a.ops),
            (&b.name, &b.params, b.ret, &b.ops)
        );
    }
    text
}

#[test]
fn bool_parameters_locals_calls_not_and_nested_terminal_recovery() {
    let text = roundtrip(
        r#"
        bool invert(bool input) { return !input; }
        bool decide(int a, bool b) {
            bool c = invert(b);
            int x = a << 2;
            if (c == false) { if (x != 0) { return true; } else { return c; } }
            else { return x < 42; }
        }
        int main() { if (decide(1, false)) { return -9223372036854775808; } else { return 7; } }
    "#,
    );
    assert!(text.contains("bool invert(bool input)"));
    assert!(text.contains("bool genesis_local_0"));
    assert!(text.contains("int genesis_local_1"));
    assert!(text.contains("!") && text.contains("false") && text.contains("else"));
}

#[test]
fn arithmetic_and_local_names_recover() {
    let text = roundtrip(
        r#"
        int calc(int genesis_local_0, int y) {
            int t = ~(genesis_local_0 % y);
            int q = (t / y) + ((y * t) - (-y));
            return ((q & 3) | (t ^ 8)) >> 1;
        }
        int main() { return calc(42, 2); }
    "#,
    );
    assert!(text.contains("int genesis_local_1") && text.contains("int genesis_local_2"));
}

#[test]
fn conservative_shield_counts_typed_values_branches_and_calls() {
    let module = lower(
        r#"
        bool invert(bool input) { return !input; }
        int main() {
            bool ready = invert(false);
            if (ready) { return 9 + 1; } else { return 2; }
        }
    "#,
    )
    .unwrap();
    let p = plan(&module, "main").unwrap();
    let main = module.functions.iter().find(|f| f.name == "main").unwrap();
    let invert = module
        .functions
        .iter()
        .find(|f| f.name == "invert")
        .unwrap();
    assert_eq!(p.max_fuel, (main.ops.len() + invert.ops.len()) as u64);
    assert_eq!(
        (p.max_call_depth, p.max_frame_stack, p.max_frame_locals),
        (2, 2, 1)
    );
    assert_eq!(plan(&module, "invert").unwrap().max_call_depth, 1);
    assert!(p.require_budget(p.max_fuel).is_ok());
    assert!(p.require_budget(p.max_fuel - 1).is_err());
    assert!(plan(&module, "unknown").is_err());
    assert!(CAPABILITIES.is_empty() && EFFECTS.is_empty());
}

#[test]
fn invalid_module_never_produces_source_or_plan() {
    let mut module = lower("int main() { return 42; }").unwrap();
    module.functions[0].ops = vec![Op::Bool(true), Op::Ret];
    assert!(module.validate().is_err());
    assert!(recover(&module).is_err());
    assert!(plan(&module, "main").is_err());
    module.functions[0].ops = vec![Op::Const(42), Op::Ret];
    module.functions[0].ret = ScalarType::Bool;
    assert!(recover(&module).is_err());
}

#[test]
fn lazy_conditions_recover_as_exact_terminal_trees() {
    let text =
        roundtrip("int main(){ if (true && (false || true)) { return 42; } else { return 0; }}");
    assert!(text.contains("else"));
}

#[test]
fn exact_recovery_refuses_unrepresentable_depth() {
    let mut m = lower("int main() { return 1; }").unwrap();
    m.functions[0].ops = vec![Op::Const(1)];
    m.functions[0]
        .ops
        .extend(std::iter::repeat_n(Op::Neg, 100));
    m.functions[0].ops.push(Op::Ret);
    // Wire and source have independent structural bounds. Whether a future
    // validator tightens wire admission or not, never output invalid source.
    assert!(recover(&m).is_err());
}
