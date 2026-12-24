#![forbid(unsafe_code)]
#[path = "support/temp_dir.rs"]
mod temp_dir;

use durc::next::{
    genesis::{lower, Op},
    genesis_import_python::import_python,
    genesis_vm::{execute, Outcome},
};
use std::fs;
use std::process::Command;

fn run(source: &str) -> i64 {
    let dur = import_python(source).unwrap();
    let module = lower(&dur).unwrap();
    match execute(&module, "main", &[], 65_536, 0).unwrap().outcome {
        Outcome::Value(v) => v,
        other => panic!("unexpected outcome {other:?}"),
    }
}

#[test]
fn signed_bitwise_python_matches_native_fixture_execution() {
    let dir = temp_dir::reserve("genesis-python-source-ir6");
    for (i, (source, expected)) in [
        ("def main() -> int:\n    return 42\n", 42),
        ("def main() -> int:\n    return ~0\n", -1),
        ("def main() -> int:\n    return ~-1\n", 0),
        ("def main() -> int:\n    return ~9223372036854775807\n", i64::MIN),
        ("def main() -> int:\n    return ~-9223372036854775808\n", i64::MAX),
        ("def main() -> int:\n    return ~~-7\n", -7),
        ("def main() -> int:\n    return -7 & 3\n", 1),
        ("def main() -> int:\n    return -7 | 3\n", -5),
        ("def main() -> int:\n    return -7 ^ 3\n", -6),
        ("def main() -> int:\n    return 1 | 2 ^ 3\n", 1),
        ("def main() -> int:\n    return 4 ^ 3 & 5\n", 5),
        ("def main() -> int:\n    return ~5 & 7\n", 2),
        ("def mask(a: int, b: int) -> int:\n    return a & b\ndef main() -> int:\n    return mask(12, 10) | 3\n", 11),
        ("# sample\ndef main() -> int:\n    x: int = 12 & 10\n    if x | 3 == 11:\n        return x ^ 1\n    else:\n        return 42\n", 9),
        ("def helper(a: int) -> int:\n    if a < 0:\n        if a < -10:\n            return ~a\n        else:\n            return 2\n    else:\n        return 3\ndef main() -> int:\n    return helper(-11)\n", 10),
        ("def main() -> int:\n    if 2 != 3:\n        return 7 ^ 1\n    else:\n        return ~0\n", 6),
    ].into_iter().enumerate() {
        assert_eq!(run(source), expected, "{source}");
        let path = dir.join(format!("case{i}.py"));
        fs::write(&path, source).unwrap();
        let recovered = dir.join(format!("case{i}.dur"));
        let imported = Command::new(env!("CARGO_BIN_EXE_dur"))
            .arg("import-source").arg(&path).args(["--from","python","--out"]).arg(&recovered)
            .output().unwrap();
        assert!(imported.status.success(),"{source}: {imported:?}");
        assert_eq!(fs::read_to_string(recovered).unwrap(),import_python(source).unwrap());
        // Execute only known test fixtures, never importer input from a user.
        let trusted = dir.join(format!("trusted{i}.py"));
        fs::write(&trusted, format!("{source}\nprint(main())\n")).unwrap();
        let python = if cfg!(windows) { "python" } else { "python3" };
        let observed = Command::new(python).args(["-I","-B"]).arg(&trusted).output().unwrap();
        assert!(observed.status.success(),"{source}: {observed:?}");
        assert_eq!(String::from_utf8_lossy(&observed.stdout).trim(),expected.to_string());
    }
    fs::remove_dir_all(dir).unwrap();
}

#[test]
fn bitwise_lowering_precedence_and_legacy_profiles() {
    let bitwise =
        lower(&import_python("def main() -> int:\n    return ~5 & 7 ^ 3 | 1\n").unwrap()).unwrap();
    assert!(bitwise.encode().starts_with("DURIR 6 i64-checked"));
    assert_eq!(
        bitwise.functions[0].ops,
        [
            Op::Const(5),
            Op::BitNot,
            Op::Const(7),
            Op::BitAnd,
            Op::Const(3),
            Op::BitXor,
            Op::Const(1),
            Op::BitOr,
        ]
    );
    for (source, version) in [
        ("def main() -> int:\n    return 42\n",1),
        ("def main() -> int:\n    a: int = 42\n    return a\n",2),
        ("def main() -> int:\n    if 1 == 1:\n        return 42\n    else:\n        return 0\n",3),
        ("def main() -> int:\n    if 1 == 1:\n        if 2 == 2:\n            return 42\n        else:\n            return 1\n    else:\n        return 0\n",4),
    ] {
        let translated = lower(&import_python(source).unwrap()).unwrap();
        assert!(translated.encode().starts_with(&format!("DURIR {version} i64-checked")));
        assert_eq!(run(source),42);
    }
}

#[test]
fn strict_refusal_and_no_clobber() {
    for expr in [
        "1 + 2",
        "1 - 2",
        "1 * 2",
        "1 / 2",
        "1 // 2",
        "1 % 2",
        "1 ** 2",
        "-~1",
        "1 << 64",
        "1 >> -1",
        "1.5",
        "True",
        "False",
        "None",
        "not 0",
        "1 and 2",
        "1 or 2",
        "1 < 2",
        "~True",
        "[1]",
        "(1,2)",
        "1_000",
        "0xFF",
        "01",
        "9223372036854775808",
        "-9223372036854775809",
        "lambda: 1",
        "int(7)",
        "print(1)",
        "unknown",
        "main()",
        "x.y",
        "input()",
        "__import__('os')",
        "1; return 2",
    ] {
        assert!(
            import_python(&format!("def main() -> int:\n    return {expr}\n")).is_err(),
            "accepted {expr}"
        );
    }
    for source in [
        "def main():\n    return 1\n",
        "def main() -> str:\n    return 1\n",
        "def main(a: int) -> int:\n    return a\n",
        "def main() -> int:\n    return later()\ndef later() -> int:\n    return 2\n",
        "def f(x: int) -> int:\n    return x\ndef main() -> int:\n    return f(1,2)\n",
        "def f(x: int) -> int:\n    return x\ndef main() -> int:\n    a: int = f(1)\n    f: int = 2\n    return a\n",
        "def main() -> int:\n    x: int = x\n    return x\n",
        "def main() -> int:\n    x: int = 1\n    x: int = 2\n    return x\n",
        "def main() -> int:\n    x = 1\n    return x\n",
        "def main() -> int:\n    x: bool = True\n    return x\n",
        "def main() -> int:\n    if 1 < 2 < 3:\n        return 1\n    else:\n        return 0\n",
        "def main() -> int:\n    if 1 < 2:\n        return 1\n",
        "def main() -> int:\n    if 1 < 2:\n        x: int = 1\n        return x\n    else:\n        return 0\n",
        "def main() -> int:\n    return 1\n    return 2\n",
        "def main() -> int:\n  return 1\n",
        "def main() -> int:\n\treturn 1\n",
        "@decorator\ndef main() -> int:\n    return 1\n",
        "import os\ndef main() -> int:\n    return 1\n",
        "# coding: utf-7\ndef main() -> int:\n    return 1\n",
        "def main() -> int:\n    return 1\nif __name__ == '__main__':\n    main()\n",
    ] {
        assert!(import_python(source).is_err(),"accepted {source}");
    }
    for expression in ["~".repeat(34) + "0", "1 | ".repeat(80) + "1"] {
        assert!(import_python(&format!("def main() -> int:\n    return {expression}\n")).is_err());
    }
    let dir = temp_dir::reserve("genesis-python-source-refusal");
    let source = dir.join("bad.py");
    let output = dir.join("existing.dur");
    fs::write(&source, "import os\ndef main() -> int:\n    return 1\n").unwrap();
    let result = Command::new(env!("CARGO_BIN_EXE_dur-genesis"))
        .arg("import-source")
        .arg(&source)
        .args(["--from", "python", "--out"])
        .arg(&output)
        .output()
        .unwrap();
    assert!(!result.status.success());
    assert!(!output.exists());
    fs::write(&source, "def main() -> int:\n    return 1\n").unwrap();
    fs::write(&output, "keep").unwrap();
    let result = Command::new(env!("CARGO_BIN_EXE_dur-genesis"))
        .arg("import-source")
        .arg(&source)
        .args(["--from", "python", "--out"])
        .arg(&output)
        .output()
        .unwrap();
    assert!(!result.status.success());
    assert_eq!(fs::read(&output).unwrap(), b"keep");
    let wrong = dir.join("wrong.rs");
    fs::copy(&source, &wrong).unwrap();
    let result = Command::new(env!("CARGO_BIN_EXE_dur-genesis"))
        .arg("import-source")
        .arg(&wrong)
        .args(["--from", "python"])
        .output()
        .unwrap();
    assert!(!result.status.success());
    fs::remove_dir_all(dir).unwrap();
}
