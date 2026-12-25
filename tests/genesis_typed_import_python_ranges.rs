#![forbid(unsafe_code)]
use durc::next::{
    genesis_typed as ir, genesis_typed_aux as aux, genesis_typed_import_python::import_python,
    genesis_typed_vm as vm,
};
use std::{fs, process::Command};
#[path = "support/temp_dir.rs"]
mod temp;
const SOURCE: &str = r#"def f(seed: int, b: bool) -> int:
    x: int = seed
    y: int = 20
    flag: bool = b
    for i in range(-2, 3):
        x ^= i
        y += i
        flag = not flag
        y += 1
    y *= 2
    if flag:
        return x ^ y
    else:
        return x
def empty() -> int:
    x: int = 21
    for i in range(5, 2):
        x = i
    x *= 2
    return x
def maxedge() -> int:
    x: int = 0
    for i in range(9223372036854775806, 9223372036854775807):
        x = i
    return x
def minedge() -> int:
    x: int = 0
    for i in range(-9223372036854775808, -9223372036854775806):
        x = i
    return x
def full() -> int:
    x: int = 10
    for i in range(32):
        x += 1
    return x
def main() -> int:
    return full()
"#;
#[test]
#[ignore = "requires actual Python interpreter; explicit native differential gate"]
fn python_literal_range_native_ir_recovery_and_oracle() {
    let dur = import_python(SOURCE).unwrap();
    assert!(dur.contains("for(int i in -2..3)"));
    assert!(dur.contains("for(int i in 0..32)"));
    let module = ir::lower(&dur).unwrap();
    let wire = module.encode();
    assert_eq!(module, ir::decode(&wire).unwrap());
    assert_eq!(wire, ir::lower(&dur).unwrap().encode());
    let recovered = ir::lower(&aux::recover(&module).unwrap()).unwrap();
    let mut source = SOURCE.to_owned();
    let mut expected = String::new();
    for b in [false, true] {
        for seed in [i64::MIN, i64::MAX, -42, -1, 0, 1, 42] {
            let mut x = seed;
            for i in -2..3 {
                x ^= i;
            }
            let want = if b { x } else { x ^ 50 };
            let args = [vm::Value::Int(seed), vm::Value::Bool(b)];
            for m in [&module, &recovered] {
                let found = vm::execute(m, "f", &args, 65_536, 0).unwrap();
                assert_eq!(found.outcome, vm::Outcome::Value(vm::Value::Int(want)));
            }
            source.push_str(&format!(
                "v=f({seed},{})\nassert type(v) is int\nprint(v)\n",
                if b { "True" } else { "False" }
            ));
            expected.push_str(&format!("{want}\n"));
        }
    }
    for (name, want) in [
        ("empty", 42),
        ("maxedge", i64::MAX - 1),
        ("minedge", i64::MIN + 1),
        ("full", 42),
        ("main", 42),
    ] {
        for m in [&module, &recovered] {
            assert_eq!(
                vm::execute(m, name, &[], 65_536, 0).unwrap().outcome,
                vm::Outcome::Value(vm::Value::Int(want))
            );
        }
        source.push_str(&format!("v={name}()\nassert type(v) is int\nprint(v)\n"));
        expected.push_str(&format!("{want}\n"));
    }
    let root = temp::reserve("typed-python-ranges");
    let file = root.join("native.py");
    fs::write(&file, source).unwrap();
    let actual = Command::new("python3")
        .arg("-I")
        .arg(&file)
        .output()
        .unwrap();
    assert!(
        actual.status.success(),
        "{}",
        String::from_utf8_lossy(&actual.stderr)
    );
    assert_eq!(String::from_utf8(actual.stdout).unwrap(), expected);
    fs::remove_dir_all(root).unwrap();
}
#[test]
fn python_literal_range_refusal_and_exact_iteration_witnesses() {
    for body in [
        "x: int = 0\n    for i in range(33):\n        x += 1\n    return x",
        "x: int = 0\n    for i in range(-9223372036854775808, 9223372036854775807):\n        x += 1\n    return x",
        "x: int = 0\n    for i in range(seed):\n        x += 1\n    return x",
        "x: int = 0\n    for i in range(1+2):\n        x += 1\n    return x",
        "x: int = 0\n    for i in range(3, 0, -1):\n        x += 1\n    return x",
        "x: int = 0\n    for i in range(True):\n        x += 1\n    return x",
        "x: int = 9223372036854775806\n    for i in range(2):\n        x += 1\n    x = 0\n    return x",
        "x: int = 42\n    for i in range(-1, 1):\n        x //= i\n    return x",
        "x: int = -7\n    for i in range(3, 4):\n        x //= i\n    return x",
        "x: int = seed\n    for i in range(2):\n        x += i\n    return x",
        "x: int = 0\n    for i in range(0):\n        x //= 0\n    return x",
        "x: int = 0\n    for i in range(2):\n        x += 1\n    return i",
        "x: int = 0\n    for i in range(2):\n        x += 1\n    i: int = 0\n    return x",
        "x: int = 0\n    for i in range(2):\n        i = 1\n    return x",
        "x: int = 0\n    for seed in range(2):\n        x += 1\n    return x",
        "x: int = 0\n    for i in range(2):\n        x += 1\n    else:\n        x = 0\n    return x",
        "x: int = 0\n    for i in range(2):\n        x += 1\n    for j in range(2):\n        x += 1\n    return x",
        "x: int = 0\n    for i in range(2):\n        for j in range(2):\n            x += 1\n    return x",
        "x: int = 0\n    for i in range(2):\n        break\n    return x",
        "x: int = 0\n    for i in range(2):\n        y: int = 0\n        x += y\n    return x",
        "x: int = 0\n    for i in range(2):\n        if True:\n            x += 1\n    return x",
        "x: int = 0\n    for i in range(2):\n        return x\n    return x",
        "x: int = 0\n    range: int = 1\n    for i in range(2):\n        x += 1\n    return x",
        "x: int = 0\n    for i in range(2):\n        x += 1\n    range: int = 1\n    return x",
        "x: int = 0\n    for range in range(2):\n        x += 1\n    return x",
    ] {
        let src=format!("def f(seed: int) -> int:\n    {body}\ndef main() -> int:\n    return f(0)\n");
        assert!(import_python(&src).is_err(),"admitted unsupported range: {src}");
    }
    let shadowed="def f() -> int:\n    x: int = 0\n    for i in range(2):\n        x += 1\n    return x\ndef range(n: int) -> int:\n    return n\ndef main() -> int:\n    return f()\n";
    assert!(import_python(shadowed).is_err());
    let prior_call="def i(n: int) -> int:\n    return n\ndef f() -> int:\n    x: int = i(0)\n    for i in range(2):\n        x ^= i\n    return x\ndef main() -> int:\n    return f()\n";
    assert!(import_python(prior_call).is_err());
    let safe="def main() -> int:\n    x: int = 20\n    for i in range(1, 4):\n        x += i\n    x *= 2\n    return x\n";
    let m = ir::lower(&import_python(safe).unwrap()).unwrap();
    assert_eq!(
        vm::execute(&m, "main", &[], 65_536, 0).unwrap().outcome,
        vm::Outcome::Value(vm::Value::Int(52))
    );
}
