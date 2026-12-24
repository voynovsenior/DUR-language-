#![forbid(unsafe_code)]
use durc::next::{
    genesis_typed as ir, genesis_typed_aux as aux, genesis_typed_import_python::import_python,
    genesis_typed_vm as vm,
};
use std::{fs, process::Command};
#[path = "support/temp_dir.rs"]
mod temp;
const SOURCE: &str = r#"def f(seed: int, b: bool) -> int:
    x: int = 20
    fixed: int = x
    x += 22
    x -= 1
    x *= 2
    x //= 2
    x %= 43
    x |= 2
    x &= 63
    x ^= 1
    x <<= 1
    x >>= 1
    x = x - fixed
    y: int = seed
    y ^= 13
    y &= -9
    y |= 8
    ready: bool = b
    ready = not ready
    if ready:
        return y ^ x
    else:
        return y
def main() -> int:
    return f(0, False)
"#;
#[test]
#[ignore = "requires actual Python interpreter; explicit native differential gate"]
fn python_linear_root_writes_native_ir_recovery_and_oracle() {
    let dur = import_python(SOURCE).unwrap();
    assert!(dur.contains("mut int x"));
    assert!(dur.contains("mut bool ready"));
    assert!(dur.contains("x /= 2;"));
    assert!(!dur.contains("mut int fixed"));
    assert!(!dur.contains("//="));
    let module = ir::lower(&dur).unwrap();
    let wire = module.encode();
    assert_eq!(module, ir::decode(&wire).unwrap());
    assert_eq!(wire, ir::lower(&dur).unwrap().encode());
    let recovered = ir::lower(&aux::recover(&module).unwrap()).unwrap();
    let mut source = SOURCE.to_owned();
    let mut expected = String::new();
    for b in [false, true] {
        for seed in [i64::MIN, i64::MAX, -42, -1, 0, 1, 42] {
            let y = ((seed ^ 13) & -9) | 8;
            let want = if b { y } else { y ^ 22 };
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
    let root = temp::reserve("typed-python-mutation");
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
fn python_mutation_witness_reset_and_refusal() {
    let code="def f(seed: int) -> int:\n    x: int = seed\n    old: int = x\n    x ^= 1\n    x = 21\n    x *= 2\n    return old ^ x\ndef main() -> int:\n    return f(0)\n";
    let m = ir::lower(&import_python(code).unwrap()).unwrap();
    assert_eq!(
        vm::execute(&m, "main", &[], 65_536, 0).unwrap().outcome,
        vm::Outcome::Value(vm::Value::Int(42))
    );
    let code =
        "def main() -> int:\n    x: int = -8\n    x //= 4\n    x *= 2\n    x %= -4\n    return x\n";
    let m = ir::lower(&import_python(code).unwrap()).unwrap();
    assert_eq!(
        vm::execute(&m, "main", &[], 65_536, 0).unwrap().outcome,
        vm::Outcome::Value(vm::Value::Int(0))
    );
    for body in [
        "x: int = 9223372036854775807\n    x += 1\n    x = 0\n    return x",
        "x: int = -9223372036854775808\n    x //= -1\n    return x",
        "x: int = -7\n    x //= 3\n    return x",
        "x: int = 7\n    x %= -3\n    return x",
        "x: int = 1\n    x <<= 63\n    return x",
        "x: int = 0\n    x >>= 64\n    return x",
        "x: int = 42\n    x //= 0\n    return x",
        "x: int = 1\n    x = True\n    return x",
        "x: bool = True\n    x &= False\n    return 0",
        "x: int = 1\n    x = seed\n    x += 1\n    return x",
        "x: int = 1\n    x ^= seed\n    x *= 0\n    return x",
        "x: int = 42\n    x / = 2\n    return x",
        "x: int = 42\n    x **= 2\n    return x",
        "x = 1\n    return x",
        "seed = 1\n    return seed",
        "x: tuple[int, bool] = (42, True)\n    x = 1\n    return x[0]",
        "x: tuple[int, bool] = (42, True)\n    x[0] = 1\n    return x[0]",
        "x: int = 1\n    y: int = 2\n    x, y = 2, 1\n    return x",
        "x: int = 1\n    if True:\n        x = 2\n        return x\n    else:\n        return x",
        "x: int = 1\n    x: int = 2\n    return x",
    ] {
        let src =
            format!("def f(seed: int) -> int:\n    {body}\ndef main() -> int:\n    return f(0)\n");
        assert!(
            import_python(&src).is_err(),
            "admitted unsupported assignment: {src}"
        );
    }
}
