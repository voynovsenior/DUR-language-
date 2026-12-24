#![forbid(unsafe_code)]
use durc::next::{
    genesis_typed as ir, genesis_typed_aux as aux, genesis_typed_import_python::import_python,
    genesis_typed_vm as vm,
};
use std::{fs, process::Command};
#[path = "support/temp_dir.rs"]
mod temp;
const SOURCE: &str = r#"def cond(b: bool) -> bool:
    return b
def f(a: bool, b: bool, c: bool, seed: int) -> int:
    x: int = 40
    y: int = seed
    ready: bool = False
    fixed: int = 7
    if cond(a):
        x += 2
        y ^= 13
    else:
        x = 42
        y &= -9
    x *= 2
    if cond(b):
        x -= 2
        ready = True
    else:
        x += 2
        ready = False
    y ^= x
    if cond(c):
        x = 84
        y |= 8
    else:
        x = 84
        y &= fixed
    x //= 2
    if ready:
        return y ^ x
    else:
        return y
def main() -> int:
    return f(True, True, True, 0)
"#;
#[test]
#[ignore = "requires actual Python interpreter; explicit native differential gate"]
fn python_conditional_root_writes_native_ir_recovery_and_oracle() {
    let dur = import_python(SOURCE).unwrap();
    assert!(dur.contains("mut int x"));
    assert!(dur.contains("mut bool ready"));
    assert!(dur.contains("x /= 2;"));
    assert!(!dur.contains("mut int fixed"));
    let module = ir::lower(&dur).unwrap();
    let wire = module.encode();
    assert_eq!(module, ir::decode(&wire).unwrap());
    assert_eq!(wire, ir::lower(&dur).unwrap().encode());
    let recovered = ir::lower(&aux::recover(&module).unwrap()).unwrap();
    let mut source = SOURCE.to_owned();
    let mut expected = String::new();
    for a in [false, true] {
        for b in [false, true] {
            for c in [false, true] {
                for seed in [i64::MIN, i64::MAX, -42, -1, 0, 1, 42] {
                    let mut y = if a { seed ^ 13 } else { seed & -9 };
                    y ^= if b { 82 } else { 86 };
                    y = if c { y | 8 } else { y & 7 };
                    let want = if b { y ^ 42 } else { y };
                    let args = [
                        vm::Value::Bool(a),
                        vm::Value::Bool(b),
                        vm::Value::Bool(c),
                        vm::Value::Int(seed),
                    ];
                    for m in [&module, &recovered] {
                        let found = vm::execute(m, "f", &args, 65_536, 0).unwrap();
                        assert_eq!(found.outcome, vm::Outcome::Value(vm::Value::Int(want)));
                    }
                    let py = |v: bool| if v { "True" } else { "False" };
                    source.push_str(&format!(
                        "v=f({},{},{},{seed})\nassert type(v) is int\nprint(v)\n",
                        py(a),
                        py(b),
                        py(c)
                    ));
                    expected.push_str(&format!("{want}\n"));
                }
            }
        }
    }
    let root = temp::reserve("typed-python-joins");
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
fn python_conditional_fresh_arms_and_conservative_merge() {
    let source="def main() -> int:\n    x: int = 9223372036854775806\n    if True:\n        x += 1\n    else:\n        x += 1\n    x -= 1\n    return x\n";
    let m = ir::lower(&import_python(source).unwrap()).unwrap();
    let r = vm::execute(&m, "main", &[], 65_536, 0).unwrap();
    assert_eq!(r.outcome, vm::Outcome::Value(vm::Value::Int(i64::MAX - 1)));
    for body in [
        "x: int = 0\n    if a:\n        x = 9223372036854775807\n    else:\n        x = 0\n    x += 1\n    return x",
        "x: int = 0\n    if a:\n        x = 0\n    else:\n        x = 9223372036854775807\n    x += 1\n    return x",
        "x: int = 0\n    if a:\n        x = seed\n    else:\n        x = 0\n    x += 1\n    return x",
        "x: int = 0\n    if a:\n        x = 0\n    else:\n        x = seed\n    x += 1\n    return x",
        "x: int = 0\n    if a:\n        x = 0\n    else:\n        x //= 0\n    return x",
        "x: int = -7\n    if a:\n        x = 0\n    else:\n        x //= 3\n    return x",
        "x: int = 0\n    if a:\n        x = 1\n    return x",
        "x: int = 0\n    if a:\n        x = 1\n    else:\n        pass\n    return x",
        "x: int = 0\n    if a:\n        x = 1\n    else:\n        x = 2\n        return x\n    return x",
        "x: int = 0\n    if a:\n        x = 1\n    else:\n        z: int = 2\n        x = z\n    return x",
        "x: int = 0\n    if a:\n        x = 1\n        if a:\n            x = 2\n        else:\n            x = 3\n    else:\n        x = 4\n    return x",
        "x: int = 0\n    if seed:\n        x = 1\n    else:\n        x = 2\n    return x",
        "x: int = 0\n    if a:\n        x = 1\n    else:\n        x = True\n    return x",
        "x: int = 0\n    if a:\n        x = 1\n    else:\n        x = 2\n    if a:\n        x = 3\n    else:\n        x = 4\n    if a:\n        x = 5\n    else:\n        x = 6\n    if a:\n        x = 7\n    else:\n        x = 8\n    return x",
        "if a:\n        seed = 1\n    else:\n        seed = 2\n    return seed",
        "x: tuple[int,bool] = (1,True)\n    if a:\n        x = 1\n    else:\n        x = 2\n    return x[0]",
        "x: int = 0\n    if a:\n        x = 1\n    elif a:\n        x = 2\n    else:\n        x = 3\n    return x",
        "x: int = 0\n    if a:\n        x = 1\n    else:\n        x = 2\n            x += 1\n    return x",
    ] {
        let src=format!("def f(a: bool, seed: int) -> int:\n    {body}\ndef main() -> int:\n    return f(True, 0)\n");
        assert!(import_python(&src).is_err(),"admitted unsupported join: {src}");
    }
}
