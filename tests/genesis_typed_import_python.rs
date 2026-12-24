#![forbid(unsafe_code)]
#[path = "support/temp_dir.rs"]
mod temp_dir;
use durc::next::{
    genesis_typed::{Op, decode, lower},
    genesis_typed_import_python::import_python,
    genesis_typed_vm::{Outcome, Value, execute},
};
use std::{fs, process::Command};
fn fixtures() -> Vec<(String, i64)> {
    let mut cases = Vec::new();
    let py = |v: bool| if v { "True" } else { "False" };
    for a in [false, true] {
        for b in [false, true] {
            for c in [false, true] {
                let (sa, sb, sc) = (py(a), py(b), py(c));
                cases.push((format!("def gate(a: bool, b: bool, c: bool) -> bool:\n    return not a == b or b and c\ndef main() -> int:\n    if gate({sa}, {sb}, {sc}):\n        return 42\n    else:\n        return 7\n"),if a!=b||(b&&c){42}else{7}));
                cases.push((format!("def gate(a: bool, b: bool, c: bool) -> bool:\n    return not (a or b) and c\ndef main() -> int:\n    if gate({sa}, {sb}, {sc}):\n        return 13\n    else:\n        return 0\n"),if !(a||b)&&c{13}else{0}));
            }
        }
    }
    cases.extend([
        ("def flip(x: bool) -> bool:\n    return not x\ndef both(x: bool, y: bool) -> bool:\n    flag: bool = flip(x) != y\n    return flag\ndef main() -> int:\n    if both(True, True):\n        return 9223372036854775807\n    else:\n        return -9223372036854775808\n".to_owned(),i64::MAX),
        ("def main() -> int:\n    return -9223372036854775808\n".to_owned(),i64::MIN),
        ("def main() -> int:\n    return 9223372036854775807\n".to_owned(),i64::MAX),
        ("def zero() -> bool:\n    return False\ndef main() -> int:\n    flag: bool = not zero()\n    if flag:\n        if (not False) == True:\n            return -42\n        else:\n            return 0\n    else:\n        return 1\n".to_owned(),-42),
        ("def main() -> int:\n    return -0\n".to_owned(),0),
        ("def eq(a: bool, b: bool, c: bool) -> bool:\n    return (a == b) == c\ndef main() -> int:\n    if eq(True, False, False):\n        return 9\n    else:\n        return 1\n".to_owned(),9),
        ("def main() -> int:\r\n    return 1\r\n".to_owned(),1),
    ]);
    for (a, b) in [
        (-7i64, 3i64),
        (i64::MIN, i64::MAX),
        (i64::MAX, i64::MIN),
        (0, -1),
        (-1, 0),
        (42, 17),
    ] {
        cases.push((format!("def bits(a: int, b: int) -> int:\n    result: int = a & b ^ ~a | b\n    return result\ndef main() -> int:\n    return bits({a}, {b})\n"),((a&b)^!a)|b));
        cases.push((format!("def choose(a: int, b: int, flag: bool) -> int:\n    equal: bool = a == b\n    if not a < b and flag or equal:\n        return a\n    else:\n        return b\ndef main() -> int:\n    return choose({a}, {b}, True)\n"),a.max(b)));
    }
    for (expr, want) in [
        ("1 - 2", -1),
        ("6 + 7 * 8", 62),
        ("(6 + 7) * 8", 104),
        ("-(-2 * 3)", 6),
        ("9223372036854775807 - 1", i64::MAX - 1),
        ("-9223372036854775808 * 1", i64::MIN),
        ("~9223372036854775807", i64::MIN),
        ("(2 | 4) + (3 & 1)", 7),
        ("1 + 2 & 7 ^ 4 | 8", 15),
        ("7 // 3", 2),
        ("-7 // -3", 2),
        ("7 % 3", 1),
        ("-7 % -3", -1),
        ("-6 // 2", -3),
        ("6 // -2", -3),
        ("-6 % 2", 0),
        ("6 % -2", 0),
        ("-9223372036854775808 // 1", i64::MIN),
        ("9223372036854775807 % -1", 0),
        ("-7 >> 1", -4),
        ("-1 >> 63", -1),
        ("-1 << 63", i64::MIN),
        ("1 << 2 + 3", 32),
        ("8 >> 1 * 2", 2),
        ("1 | 2 << 1", 5),
        ("(8 // 3) << 2", 8),
    ] {
        cases.push((format!("def main() -> int:\n    return {expr}\n"), want));
    }
    cases.push(("def select(x: int) -> bool:\n    return x >= 0 and x <= 7\ndef main() -> int:\n    if select(7):\n        return 2 * 21\n    else:\n        return 0\n".to_owned(),42));
    cases.push(("def main() -> int:\n    x: int = -7\n    y: int = -3\n    q: int = x // y\n    r: int = x % y\n    return (q << 2) + r\n".to_owned(),7));
    cases.push((
        "def main() -> int:\n    a: int = 1\n    b: int = a + 1\n    return b * 21\n".to_owned(),
        42,
    ));

    cases
}
#[test]
fn typed_python_canonical_and_vm() {
    for (source, want) in fixtures() {
        let dur = import_python(&source).unwrap_or_else(|e| panic!("{source}: {e}"));
        let ir = lower(&dur).unwrap();
        assert_eq!(decode(&ir.encode()).unwrap(), ir);
        assert!(ir.encode().starts_with("DURIR 8 i64-bool-checked\n"));
        assert_eq!(
            execute(&ir, "main", &[], 65536, 0).unwrap().outcome,
            Outcome::Value(Value::Int(want))
        );
    }
    let min =
        lower(&import_python("def main() -> int:\n    return -9223372036854775808\n").unwrap())
            .unwrap();
    assert_eq!(min.functions[0].ops, vec![Op::Const(i64::MIN), Op::Ret]);
    assert!(
        durc::next::genesis_import_python::import_python(
            "def f(x: bool) -> bool:\n    return x\ndef main() -> int:\n    return 0\n"
        )
        .is_err()
    );
}
#[test]
fn lazy_trace_visits_only_needed_call() {
    for (expr, want, visits) in [
        ("False and helper(True)", false, false),
        ("True or helper(True)", true, false),
        ("True and helper(True)", false, true),
        ("False or helper(False)", true, true),
        ("not (False and helper(True))", true, false),
    ] {
        let source = format!(
            "def helper(x: bool) -> bool:\n    return not x\ndef gate() -> bool:\n    return {expr}\ndef main() -> int:\n    if gate():\n        return 42\n    else:\n        return 0\n"
        );
        let ir = lower(&import_python(&source).unwrap()).unwrap();
        let report = execute(&ir, "gate", &[], 65536, 4096).unwrap();
        assert_eq!(report.outcome, Outcome::Value(Value::Bool(want)));
        assert_eq!(report.trace.iter().any(|e| e.function == "helper"), visits);
        assert!(
            ir.functions
                .iter()
                .find(|f| f.name == "gate")
                .unwrap()
                .ops
                .iter()
                .any(|op| matches!(op, Op::BranchFalse(_)))
        );
    }
}
#[test]
fn typed_python_strict_refusal() {
    for source in [
        "def main():\n    return 0\n",
        "def main(x: bool) -> int:\n    return 0\n",
        "def main() -> bool:\n    return True\n",
        "def main() -> int:\n return 0\n",
        "def main() -> int:\n\treturn 0\n",
        "def main() -> int: return 0\n",
        "def main() -> int:\n    return 0; print(1)\n",
        "def main() -> int:\n    return 9223372036854775808\n",
        "def main() -> int:\n    return -9223372036854775809\n",
        "def main() -> int:\n    return 01\n",
        "def main() -> int:\n    return 1_000\n",
        "def main() -> int:\n    return 0x10\n",
        "def main() -> int:\n    return 1.0\n",
        "def main() -> int:\n    return +1\n",
        "def main() -> int:\n    return True\n",
        "def main() -> int:\n    return True and False\n",
        "def main() -> int:\n    if 1:\n        return 1\n    else:\n        return 0\n",
        "def main() -> int:\n    if True:\n        return 1\n",
        "def main() -> int:\n    return 0\n    return 1\n",
        "def main() -> int:\n    return 0\nmain()\n",
        "@decorator\ndef main() -> int:\n    return 0\n",
        "import os\ndef main() -> int:\n    return 0\n",
        "# coding: utf-7\ndef main() -> int:\n    return 0\n",
        "def main() -> int:\n    return 0 # comment\n",
        "def main() -> int:\n    return \\\n0\n",
        "def main() -> int:\r    return 0\r",
        "def main() -> int:\n    return 0\0\n",
        "def bool(x: bool) -> bool:\n    return x\ndef main() -> int:\n    return 0\n",
        "def f(x: bool = True) -> bool:\n    return x\ndef main() -> int:\n    return 0\n",
        "def f(x: bool, /) -> bool:\n    return x\ndef main() -> int:\n    return 0\n",
        "def f(x: bool) -> bool:\n    return f(x)\ndef main() -> int:\n    return 0\n",
        "def f(x: bool) -> bool:\n    return g(x)\ndef g(x: bool) -> bool:\n    return x\ndef main() -> int:\n    return 0\n",
        "def f(x: bool) -> bool:\n    return x\ndef main() -> int:\n    if f(x=True):\n        return 1\n    else:\n        return 0\n",
        "def f(x: bool) -> bool:\n    return x\ndef main() -> int:\n    if f(True, False):\n        return 1\n    else:\n        return 0\n",
        "def f(x: bool) -> bool:\n    return x\ndef g(x: bool) -> bool:\n    return f(x or False)\ndef main() -> int:\n    return 0\n",
        "def f(x: bool) -> bool:\n    return x\ndef g(x: bool) -> bool:\n    return f(not (x or False))\ndef main() -> int:\n    return 0\n",
        "def f(x: bool) -> bool:\n    flag: bool = not (x and True)\n    return flag\ndef main() -> int:\n    return 0\n",
        "def f(x: bool) -> bool:\n    return x == True == False\ndef main() -> int:\n    return 0\n",
        "def f(x: bool) -> bool:\n    return (x or True) == False\ndef main() -> int:\n    return 0\n",
        "def f(x: bool) -> bool:\n    return x == not False\ndef main() -> int:\n    return 0\n",
        "def f(x: bool) -> bool:\n    return x is True\ndef main() -> int:\n    return 0\n",
        "def f(x: bool) -> bool:\n    return x == 1\ndef main() -> int:\n    return 0\n",
        "def f(x: bool) -> bool:\n    return x and 1\ndef main() -> int:\n    return 0\n",
        "def f(x: bool) -> bool:\n    return x & True\ndef main() -> int:\n    return 0\n",
        "def f(x: bool) -> bool:\n    flag = x\n    return flag\ndef main() -> int:\n    return 0\n",
        "def f(x: bool) -> bool:\n    flag: bool = flag\n    return flag\ndef main() -> int:\n    return 0\n",
        "def f(x: bool) -> bool:\n    x: bool = False\n    return x\ndef main() -> int:\n    return 0\n",
        "def f(x: bool) -> bool:\n    return x\ndef g(f: bool) -> bool:\n    return f\ndef main() -> int:\n    return 0\n",
        "def f(x: bool) -> bool:\n    return x\n",
        "def main() -> int:\n    return 9223372036854775807 + 1\n",
        "def main() -> int:\n    return (9223372036854775807 + 1) - 1\n",
        "def main() -> int:\n    return -9223372036854775808 - 1\n",
        "def main() -> int:\n    return -9223372036854775808 * -1\n",
        "def main() -> int:\n    return -(-9223372036854775808)\n",
        "def main() -> int:\n    return 2 ** 3\n",
        "def f(x: int) -> int:\n    return x + 1\ndef main() -> int:\n    return f(0)\n",
        "def f(x: int) -> int:\n    return x * 0\ndef main() -> int:\n    return f(0)\n",
        "def f(x: int) -> int:\n    return -x\ndef main() -> int:\n    return f(0)\n",
        "def f(x: int) -> bool:\n    return not x\ndef main() -> int:\n    return 0\n",
        "def f(x: int) -> bool:\n    return x and True\ndef main() -> int:\n    return 0\n",
        "def f(x: int) -> bool:\n    return x < 3 < 4\ndef main() -> int:\n    return 0\n",
        "def f(x: bool) -> bool:\n    return x < True\ndef main() -> int:\n    return 0\n",
        "def f(x: int) -> int:\n    return x\ndef main() -> int:\n    return f(True)\n",
        "def f(x: bool) -> int:\n    return x\ndef main() -> int:\n    return 0\n",
        "def main() -> int:\n    x: int = False\n    return x\n",
        "def main() -> int:\n    return ~True\n",
    ] {
        assert!(import_python(source).is_err(), "admitted {source}");
    }
    let depth = format!(
        "def f(x: bool) -> bool:\n    return {}x\ndef main() -> int:\n    return 0\n",
        "not ".repeat(100)
    );
    assert!(import_python(&depth).is_err());
    assert!(import_python(&" ".repeat(65537)).is_err());
}
#[test]
#[ignore = "requires actual CPython 3; explicit differential gate"]
fn typed_python_native_differential() {
    let dir = temp_dir::reserve("typed-python-import");
    for (i, (source, want)) in fixtures().into_iter().enumerate() {
        let dur = import_python(&source).unwrap();
        let ir = lower(&dur).unwrap();
        let input = dir.join(format!("case{i}.py"));
        fs::write(&input, format!("{source}\nprint(main())\n")).unwrap();
        let out = Command::new("python3")
            .arg("-I")
            .arg(&input)
            .output()
            .unwrap();
        assert!(out.status.success(), "{source}: {out:?}");
        assert!(out.stderr.is_empty());
        assert_eq!(out.stdout, format!("{want}\n").as_bytes());
        let generated = durc::next::genesis_typed_morph::emit(&ir, "python").unwrap();
        let exported = dir.join(format!("export{i}.py"));
        fs::write(&exported, generated).unwrap();
        let result = Command::new("python3")
            .arg("-I")
            .arg(&exported)
            .output()
            .unwrap();
        assert!(result.status.success(), "{dur}: {result:?}");
        assert_eq!(result.stdout, out.stdout);
        assert!(result.stderr.is_empty());
        assert_eq!(
            execute(&ir, "main", &[], 65536, 0).unwrap().outcome,
            Outcome::Value(Value::Int(want))
        );
    }
    fs::remove_dir_all(dir).unwrap();
}

#[test]
fn python_static_floor_rem_shift_and_local_proof_matrix() {
    let grid = [i64::MIN, -42, -1, 0, 1, 42, i64::MAX];
    let evaluate = |a: i64, op: &str, b: i64, expected: Option<i64>| {
        for locals in [false, true] {
            let source = if locals {
                format!(
                    "def main() -> int:\n    a: int = {a}\n    b: int = {b}\n    return a {op} b\n"
                )
            } else {
                format!("def main() -> int:\n    return ({a}) {op} ({b})\n")
            };
            if let Some(want) = expected {
                let dur = import_python(&source).unwrap_or_else(|e| panic!("{a} {op} {b}: {e}"));
                let module = lower(&dur).unwrap();
                assert_eq!(decode(&module.encode()).unwrap(), module);
                let kind = match op {
                    "//" => Op::Div,
                    "%" => Op::Rem,
                    "<<" => Op::Shl,
                    ">>" => Op::Shr,
                    _ => unreachable!(),
                };
                assert!(
                    module.functions[0].ops.contains(&kind),
                    "missing checked op {source}"
                );
                assert_eq!(
                    execute(&module, "main", &[], 65536, 0).unwrap().outcome,
                    Outcome::Value(Value::Int(want)),
                    "{source}"
                );
            } else {
                assert!(
                    import_python(&source).is_err(),
                    "admitted discrepancy {source}"
                );
            }
        }
    };
    for a in grid {
        for b in grid {
            // Compare the foreign floor domain to truncation, not merely
            // whether the arbitrary-precision Python result fits i64.
            let q = a.checked_div(b);
            let r = a.checked_rem(b);
            let agree = r.is_some_and(|r| r == 0 || (a < 0) == (b < 0));
            evaluate(a, "//", b, if agree { q } else { None });
            evaluate(a, "%", b, if agree { r } else { None });
        }
        for b in [-1, 0, 1, 31, 32, 62, 63, 64, i64::MAX] {
            let valid = (0..64).contains(&b);
            evaluate(
                a,
                "<<",
                b,
                if valid {
                    i64::try_from(i128::from(a) << (b as u32)).ok()
                } else {
                    None
                },
            );
            evaluate(a, ">>", b, if valid { Some(a >> (b as u32)) } else { None });
        }
    }
}

#[test]
fn python_refuses_unknown_local_values_and_floor_discrepancies() {
    for s in [
        "def main() -> int:\n    return -7 // 3\n",
        "def main() -> int:\n    return 7 // -3\n",
        "def main() -> int:\n    return -7 % 3\n",
        "def main() -> int:\n    return 7 % -3\n",
        "def main() -> int:\n    return -9223372036854775808 // -1\n",
        "def main() -> int:\n    return -9223372036854775808 % -1\n",
        "def main() -> int:\n    return 0 // 0\n",
        "def main() -> int:\n    return 0 % 0\n",
        "def main() -> int:\n    return 1 << 63\n",
        "def main() -> int:\n    return (1 << 63) - 1\n",
        "def main() -> int:\n    return -2 << 63\n",
        "def main() -> int:\n    return -1 >> 64\n",
        "def main() -> int:\n    return 0 << 64\n",
        "def main() -> int:\n    return 1 >> -1\n",
        "def main() -> int:\n    return 1 << -1\n",
        "def main() -> int:\n    return 1 / 2\n",
        "def main() -> int:\n    return True // 2\n",
        "def main() -> int:\n    return 1 << True\n",
        "def f(x: int) -> int:\n    a: int = x\n    return a // 2\ndef main() -> int:\n    return f(0)\n",
        "def f(x: int) -> int:\n    a: int = 2\n    return x % a\ndef main() -> int:\n    return f(0)\n",
        "def f(x: int) -> int:\n    a: int = 2\n    return a << x\ndef main() -> int:\n    return f(0)\n",
        "def f(x: int) -> int:\n    a: int = x\n    return a >> 0\ndef main() -> int:\n    return f(0)\n",
        "def f() -> int:\n    return 2\ndef main() -> int:\n    a: int = f()\n    return a + 1\n",
        "def f() -> int:\n    return 2\ndef main() -> int:\n    a: int = f()\n    return 1 // a\n",
        "def main() -> int:\n    a: int = 2\n    a = 1\n    return a // 2\n",
        "def main() -> int:\n    a: int = 2\n    a: int = 1\n    return a // 2\n",
        "def main() -> int:\n    a: int = 9223372036854775807\n    b: int = a + 1\n    return b - 1\n",
        "def main() -> int:\n    a: int = -7\n    b: int = 3\n    return a % b\n",
        "def main() -> int:\n    if True:\n        return 42\n    else:\n        return 1 // 0\n",
    ] {
        assert!(import_python(s).is_err(), "accepted {s}");
    }
}

fn tuple_fixtures() -> Vec<(String, i64)> {
    let mut cases = vec![
        ("def main() -> int:\n    t: tuple[int] = (42,)\n    return t[0]\n".to_owned(), 42),
        ("def main() -> int:\n    t: tuple[int, bool] = (42, True,)\n    if t[1]:\n        return t[0]\n    else:\n        return 0\n".to_owned(), 42),
        ("def main() -> int:\n    t: tuple[tuple[int], bool] = ((42,), True)\n    u: tuple[bool, int] = (t[1], t[0][0])\n    if u[0]:\n        return u[1]\n    else:\n        return 0\n".to_owned(), 42),
        ("def main() -> int:\n    t: tuple[tuple[tuple[int]]] = (((42,),),)\n    return t[0][0][0]\n".to_owned(), 42),
        ("def main() -> int:\n    t: tuple[int,int] = (-6,2)\n    return t[0] // t[1]\n".to_owned(), -3),
    ];
    let types = ["tuple[int,int,int,int,int,int,int,int]"; 4].join(",");
    let vals = ["(1,2,3,4,5,6,7,42)"; 4].join(",");
    cases.push((
        format!("def main() -> int:\n    t: tuple[{types}] = ({vals})\n    return t[3][7]\n"),
        42,
    ));
    for n in [i64::MIN, -42, -1, 0, 1, 42, i64::MAX] {
        for b in [true, false] {
            let py = if b { "True" } else { "False" };
            cases.push((format!("def flip(x: bool) -> bool:\n    return not x\ndef probe(x: int, b: bool) -> int:\n    t: tuple[tuple[int,bool],int] = ((x,flip(b)),~x)\n    if t[0][1] and not b:\n        return t[0][0]\n    else:\n        return t[1]\ndef main() -> int:\n    return probe({n},{py})\n"), if b {!n} else {n}));
        }
    }
    cases
}
#[test]
#[ignore = "requires actual CPython 3; explicit differential gate"]
fn python_tuple_native_cpython_vm_and_export() {
    let dir = temp_dir::reserve("typed-python-tuple-native");
    fs::create_dir_all(&dir).unwrap();
    let original = dir.join("original.py");
    let exported = dir.join("exported.py");
    for (source, want) in tuple_fixtures() {
        let dur = import_python(&source).unwrap_or_else(|e| panic!("{source}: {e}"));
        assert!(dur.contains("Tuple<"));
        let ir = lower(&dur).unwrap();
        assert_eq!(decode(&ir.encode()).unwrap(), ir);
        assert!(
            ir.functions
                .iter()
                .any(|f| f.ops.iter().any(|op| matches!(op, Op::Bind(_))))
        );
        assert_eq!(
            execute(&ir, "main", &[], 65536, 0).unwrap().outcome,
            Outcome::Value(Value::Int(want))
        );
        fs::write(&original, format!("{source}\nprint(main())\n")).unwrap();
        let py = Command::new("python3")
            .arg("-I")
            .arg(&original)
            .output()
            .unwrap();
        assert!(py.status.success(), "{source}: {py:?}");
        assert_eq!(py.stdout, format!("{want}\n").as_bytes());
        let generated = durc::next::genesis_typed_morph::emit(&ir, "python").unwrap();
        fs::write(&exported, generated).unwrap();
        let actual = Command::new("python3")
            .arg("-I")
            .arg(&exported)
            .output()
            .unwrap();
        assert!(actual.status.success(), "{dur}: {actual:?}");
        assert_eq!(actual.stdout, py.stdout);
    }
    fs::remove_dir_all(dir).unwrap();
}
#[test]
fn python_tuple_refusals() {
    let types = ["tuple[int,int,int,int,int,int,int,int]"; 4].join(",");
    let vals = ["(1,2,3,4,5,6,7,42)"; 4].join(",");
    let too_many =
        format!("def main() -> int:\n    t: tuple[{types},int] = ({vals},0)\n    return t[0][0]\n");
    assert!(import_python(&too_many).is_err());
    for src in [
        "def main() -> int:\n    t: tuple[int] = (42)\n    return t[0]\n",
        "def main() -> int:\n    t: tuple[int] = (42,)\n    return t[-1]\n",
        "def main() -> int:\n    t: tuple[int] = (42,)\n    return t[0:1]\n",
        "def main() -> int:\n    t: tuple[int] = (42,)\n    return t[True]\n",
        "def main() -> int:\n    t: tuple[int] = (42,)\n    return t[1]\n",
        "def main() -> int:\n    t: tuple[int] = (42,)\n    return t[0+0]\n",
        "def main() -> int:\n    t: tuple[int] = (42,)\n    return t\n",
        "def main() -> int:\n    t: tuple[int] = (42,)\n    return t[0][0]\n",
        "def main() -> int:\n    t: tuple[int,bool] = (True,42)\n    return 42\n",
        "def main() -> int:\n    t: tuple[int,bool] = (42,)\n    return 42\n",
        "def main() -> int:\n    t: tuple[int] = (42,43,)\n    return 42\n",
        "def main() -> int:\n    t: tuple[int] = (42,)\n    u: tuple[int] = t\n    return u[0]\n",
        "def main() -> int:\n    t: tuple[int] = (42,)\n    t[0] = 7\n    return t[0]\n",
        "def main() -> int:\n    t: tuple[int] = (42,)\n    t: tuple[int] = (7,)\n    return t[0]\n",
        "def main() -> int:\n    t: tuple[int] = (42,)\n    u: tuple[tuple[int]] = (t,)\n    return u[0][0]\n",
        "def main() -> int:\n    t: tuple[tuple[tuple[tuple[int]]]] = ((((42,),),),)\n    return 0\n",
        "def main() -> int:\n    t: tuple[int,int,int,int,int,int,int,int,int] = (1,2,3,4,5,6,7,8,9)\n    return 0\n",
        "def main() -> int:\n    t: tuple[int] = (9223372036854775807+1,)\n    return 42\n",
        "def main() -> int:\n    t: tuple[int] = (-7 // 3,)\n    return 42\n",
        "def f(x: int) -> int:\n    t: tuple[int] = (x,)\n    return t[0]+1\ndef main() -> int:\n    return f(0)\n",
        "def f(x: tuple[int]) -> int:\n    return x[0]\ndef main() -> int:\n    return 42\n",
        "def f() -> tuple[int]:\n    return (42,)\ndef main() -> int:\n    return 42\n",
        "def main() -> int:\n    t: tuple[int] = [42]\n    return t[0]\n",
        "def main() -> int:\n    t: tuple[] = ()\n    return 42\n",
    ] {
        assert!(
            import_python(src).is_err(),
            "admitted unsupported tuple: {src}"
        );
    }
}
