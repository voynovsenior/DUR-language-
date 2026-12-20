#![forbid(unsafe_code)]

// Option<Option<int>> guards deliberately use a shape outside shallow
// verified sums, and do not add statement/runtime charges.

use std::fs;
use std::path::{Path, PathBuf};
use std::process::{Command, Output};
use std::sync::atomic::{AtomicU64, Ordering};
use std::time::{SystemTime, UNIX_EPOCH};

struct Temp(PathBuf);
impl Temp {
    fn new() -> Self {
        static NEXT: AtomicU64 = AtomicU64::new(0);
        let seq = NEXT.fetch_add(1, Ordering::Relaxed);
        let now = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap()
            .as_nanos();
        let dir =
            std::env::temp_dir().join(format!("dur-shared-ir-{}-{now}-{seq}", std::process::id()));
        fs::create_dir(&dir).unwrap();
        Self(dir)
    }
}
impl Drop for Temp {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

fn cli(op: &str, profile: Option<&str>, file: &Path) -> Output {
    let mut command = Command::new(env!("CARGO_BIN_EXE_dur-next"));
    command.arg(op);
    if let Some(profile) = profile {
        command.args(["--profile", profile]);
    }
    if op.starts_with("check") || op.starts_with("emit-") {
        command.env("PATH", file.parent().unwrap().join("no-toolchain"));
    }
    command.arg(file).output().unwrap()
}

fn rust_body<'a>(rust: &'a str, symbol: &str) -> &'a str {
    let body = rust.split_once(&format!("fn {symbol}(")).unwrap().1;
    body.split_once("\n}\n").unwrap().0
}

/// General AST -> verified IR -> general AST in one native program. Force
/// the middle function to AST with a non-trapping record field access;
/// this leaves source statement charges and the observed results unchanged.
#[test]
fn mixed_native_calls_match_the_checked_ast_reference_in_every_profile() {
    let dir = Temp::new();
    let main = dir.0.join("main.dur");
    let reference = dir.0.join("ref.dur");
    for (condition, outcome, expected) in [
        ("false", "return 40;", "42\n"),
        ("true", "return 1 / 0;", ""),
    ] {
        let source = format!(
            r#"
            struct BridgeGuard {{ bool ok; Option<Option<int>> ast_only; }}
            int legacy(bool fail) {{
                if ((BridgeGuard {{ ok:true, ast_only:Option<Option<int>>::None }}).ok) {{ {outcome} }}
                return 0;
            }}
            int scalar(bool flag) {{
                mut int n = 0;
                while (n < 5) {{
                    n += 1;
                    if (n == 4) {{ continue; }}
                    if (n == 5) {{ break; }}
                }}
                if (flag || !false) {{ return legacy(flag) + n - 3; }}
                return 0;
            }}
            int main() {{
                if ((BridgeGuard {{ ok:true, ast_only:Option<Option<int>>::None }}).ok) {{ return scalar({condition}); }}
                return 0;
            }}
        "#
        );
        fs::write(&main, &source).unwrap();
        fs::write(
            &reference,
            format!(
                "struct Guard {{ bool ok; Option<Option<int>> ast_only; }} {}",
                source.replace(
                    "flag || !false",
                    "(Guard { ok:true, ast_only:Option<Option<int>>::None }).ok && (flag || !false)"
                )
            ),
        )
        .unwrap();

        let generated = cli("emit-rust", None, &main);
        assert!(generated.status.success(), "{generated:?}");
        let mixed = String::from_utf8(generated.stdout).unwrap();
        assert!(rust_body(&mixed, "dur_fn_7363616c6172").contains("enum DurBlock")); // scalar
        assert!(!rust_body(&mixed, "dur_fn_6c6567616379").contains("enum DurBlock")); // legacy
        assert!(!rust_body(&mixed, "dur_fn_6d61696e").contains("enum DurBlock")); // main
        let reference_rust = cli("emit-rust", None, &reference);
        assert!(reference_rust.status.success(), "{reference_rust:?}");
        assert!(!String::from_utf8(reference_rust.stdout)
            .unwrap()
            .contains("enum DurBlock"));
        let deterministic = cli("emit-rust-deterministic", None, &main);
        assert_eq!(deterministic.status.code(), Some(1));
        assert!(deterministic.stdout.is_empty());

        for profile in ["debug", "speed", "size"] {
            let actual = cli("run", Some(profile), &main);
            let legacy = cli("run", Some(profile), &reference);
            let code = if condition == "false" { 0 } else { 1 };
            assert_eq!(actual.status.code(), Some(code), "{actual:?}");
            assert_eq!(actual.status, legacy.status, "{legacy:?}");
            assert_eq!(actual.stdout, legacy.stdout);
            assert_eq!(actual.stdout, expected.as_bytes());
            assert_eq!(actual.stderr, legacy.stderr);
            if code == 0 {
                assert!(actual.stderr.is_empty());
            } else {
                assert_eq!(
                    String::from_utf8_lossy(&actual.stderr).lines().next(),
                    Some("DUR: arithmetic trap: division by zero")
                );
            }
        }
    }
}

#[test]
fn common_scalar_build_and_legacy_ast_agree_on_exact_runtime_fuel() {
    let dir = Temp::new();
    let main = dir.0.join("main.dur");
    let reference = dir.0.join("ref.dur");
    for (return_stmt, status) in [("{return n;}", 0), ("{{return n;}}", 1)] {
        let source =
            format!("int main() {{ mut int n=0; while(n < 499997) {{ n += 1; }} {return_stmt} }}");
        fs::write(&main, &source).unwrap();
        fs::write(
            &reference,
            format!(
                "struct Guard {{ bool ok; Option<Option<int>> ast_only; }} {}",
                source.replace(
                    "n < 499997",
                    "(Guard { ok:true, ast_only:Option<Option<int>>::None }).ok && n < 499997"
                )
            ),
        )
        .unwrap();
        let mixed = cli("run", Some("speed"), &main);
        let deterministic = cli("run-deterministic", Some("speed"), &main);
        let legacy = cli("run", Some("speed"), &reference);
        assert_eq!(mixed.stderr, deterministic.stderr);
        assert_eq!(mixed.stderr, legacy.stderr);
        let expected = if status == 0 {
            &b"499997\n"[..]
        } else {
            &b""[..]
        };
        for out in [&mixed, &deterministic, &legacy] {
            assert_eq!(out.status.code(), Some(status), "{out:?}");
            assert_eq!(out.stdout, expected, "{out:?}");
            if status != 0 {
                assert_eq!(
                    String::from_utf8_lossy(&out.stderr).lines().next(),
                    Some("DUR: execution limit: statement and loop budget exhausted")
                );
            }
        }
    }
}

#[test]
fn float_ir_and_checked_ast_agree_on_subnormals_short_circuit_and_traps() {
    let dir = Temp::new();
    let main = dir.0.join("main.dur");
    let reference = dir.0.join("ref.dur");
    for (first, last, error) in [
        ("5e-324", "5e-324", None),
        ("1.0 / -0.0", "1e308 * 1e308", Some("division by zero")),
        ("5e-324", "1e308 * 1e308", Some("multiplication overflow")),
        ("5e-324", "1.0 % -0.0", Some("remainder by zero")),
    ] {
        let source = format!(
            r#"
            float64 calc(float64 first, bool pick, float64 last) {{
                mut float64 n = first;
                n += last;
                n *= 2.0;
                n /= 2.0;
                if (!pick) {{ return 0.0; }}
                return n - 0.0;
            }}
            int main() {{
                float64 smallest = 5e-324;
                float64 v = calc({first}, (true || 1.0 / -0.0 == 0.0) && !false, {last});
                if (v == 1e-323 && -0.0 == 0.0) {{ return 42; }}
                return 0;
            }}
        "#
        );
        fs::write(&main, &source).unwrap();
        fs::write(
            &reference,
            format!(
                "struct Guard {{ bool ok; Option<Option<int>> ast_only; }} {}",
                source
                    .replace(
                        "if (!pick)",
                        "if ((Guard { ok:true, ast_only:Option<Option<int>>::None }).ok && !pick)"
                    )
                    .replace(
                        "if (v ==",
                        "if ((Guard { ok:true, ast_only:Option<Option<int>>::None }).ok && v =="
                    )
            ),
        )
        .unwrap();

        let generated = cli("emit-rust", None, &main);
        assert!(generated.status.success(), "{generated:?}");
        let ir = String::from_utf8(generated.stdout).unwrap();
        assert!(rust_body(&ir, "dur_fn_63616c63").contains("enum DurBlock"));
        assert!(rust_body(&ir, "dur_fn_6d61696e").contains("(f64, bool)"));
        assert!(ir.contains("f64::from_bits(0x0000000000000001u64)"));
        let ast = cli("emit-rust", None, &reference);
        assert!(ast.status.success(), "{ast:?}");
        assert!(!String::from_utf8(ast.stdout)
            .unwrap()
            .contains("enum DurBlock"));
        for op in ["check-deterministic", "emit-rust-deterministic"] {
            let refused = cli(op, None, &main);
            assert_eq!(refused.status.code(), Some(1));
            assert!(refused.stdout.is_empty());
            assert!(String::from_utf8_lossy(&refused.stderr).contains("must use int or bool"));
        }

        for profile in ["debug", "speed", "size"] {
            let actual = cli("run", Some(profile), &main);
            let legacy = cli("run", Some(profile), &reference);
            assert_eq!(
                actual.status.code(),
                Some(i32::from(error.is_some())),
                "{actual:?}"
            );
            assert_eq!(actual.status, legacy.status, "{legacy:?}");
            assert_eq!(actual.stdout, legacy.stdout);
            assert_eq!(actual.stderr, legacy.stderr);
            if let Some(message) = error {
                let header = format!("DUR: arithmetic trap: {message}");
                assert!(actual.stdout.is_empty());
                assert_eq!(
                    String::from_utf8_lossy(&actual.stderr).lines().next(),
                    Some(header.as_str())
                );
            } else {
                assert_eq!(actual.stdout, b"42\n");
                assert!(actual.stderr.is_empty());
            }
        }
    }
}

#[test]
fn array_ir_matches_ast_value_and_evaluation_order_across_profiles() {
    let dir = Temp::new();
    let main = dir.0.join("main.dur");
    let reference = dir.0.join("ref.dur");
    let program = r#"
        int[2] make(int n) {
            mut int[2] a = [n, 0];
            a = [a[0], n];
            return a;
        }
        int sample(int[2] a, bool pick, int n) {
            if (pick) { return a[n]; }
            return 0;
        }
        int main() {
            int[2] a = make(21);
            int b = sample(a, true || 1 / 0 == 0, 1);
            float64[2] f = [0.0, 5e-324];
            bool[2] ok = [false, f[1] == 5e-324];
            if (ok[1]) { return b + a[0]; }
            return 0;
        }
    "#;
    fs::write(&main, program).unwrap();
    fs::write(
        &reference,
        format!(
            "struct Guard {{ bool ok; Option<Option<int>> ast_only; }} {}",
            program
                .replace(
                    "return a;",
                    "if ((Guard { ok:true, ast_only:Option<Option<int>>::None }).ok) { return a; } return [0,0];"
                )
                .replace("if (pick)", "if ((Guard { ok:true, ast_only:Option<Option<int>>::None }).ok && pick)")
                .replace("if (ok[1])", "if ((Guard { ok:true, ast_only:Option<Option<int>>::None }).ok && ok[1])")
        ),
    )
    .unwrap();
    let output = cli("emit-rust", None, &main);
    assert!(output.status.success(), "{output:?}");
    let ir = String::from_utf8(output.stdout).unwrap();
    assert!(rust_body(&ir, "dur_fn_6d616b65").contains("enum DurBlock"));
    assert!(rust_body(&ir, "dur_fn_73616d706c65").contains("enum DurBlock"));
    assert!(rust_body(&ir, "dur_fn_6d61696e").contains("([i64; 2], bool)"));
    let ast = cli("emit-rust", None, &reference);
    assert!(ast.status.success(), "{ast:?}");
    assert!(!String::from_utf8(ast.stdout)
        .unwrap()
        .contains("enum DurBlock"));
    let rejected = cli("check-deterministic", None, &main);
    assert_eq!(rejected.status.code(), Some(1));
    assert!(rejected.stdout.is_empty());

    for profile in ["debug", "speed", "size"] {
        let actual = cli("run", Some(profile), &main);
        let legacy = cli("run", Some(profile), &reference);
        assert!(actual.status.success(), "{actual:?}");
        assert_eq!(actual.status, legacy.status, "{legacy:?}");
        assert_eq!(actual.stdout, legacy.stdout);
        assert_eq!(actual.stdout, b"42\n");
        assert_eq!(actual.stderr, legacy.stderr);
    }
    for (expression, header) in [
        ("[1 / 0, 0][2]", "DUR: arithmetic trap: division by zero"),
        (
            "[1 / 0, 0][9223372036854775807 + 1]",
            "DUR: arithmetic trap: division by zero",
        ),
        ("[0, 1][1 / 0]", "DUR: arithmetic trap: division by zero"),
        ("[0, 1][-1]", "DUR: execution trap: index out of bounds"),
        ("[0, 1][2]", "DUR: execution trap: index out of bounds"),
    ] {
        fs::write(&main, format!("int main() {{ return {expression}; }}")).unwrap();
        fs::write(&reference, format!(
            "struct Guard {{ bool ok; Option<Option<int>> ast_only; }} int main() {{ if ((Guard {{ ok:true, ast_only:Option<Option<int>>::None }}).ok) {{ return {expression}; }} return 0; }}"
        )).unwrap();
        let actual = cli("run", Some("speed"), &main);
        let legacy = cli("run", Some("speed"), &reference);
        assert_eq!(actual.status.code(), Some(1), "{actual:?}");
        assert_eq!(actual.status, legacy.status, "{legacy:?}");
        assert!(actual.stdout.is_empty() && legacy.stdout.is_empty());
        assert_eq!(actual.stderr, legacy.stderr);
        assert_eq!(
            String::from_utf8_lossy(&actual.stderr).lines().next(),
            Some(header)
        );
    }
}

#[test]
fn conservative_array_projection_bound_uses_ast_without_rejecting_program() {
    let dir = Temp::new();
    let main = dir.0.join("main.dur");
    for reads in [7, 8] {
        let expression = "a[0]+".repeat(reads - 1) + "a[0]";
        fs::write(
            &main,
            format!("int sum(int[64] a){{return {expression};}} int main(){{return 42;}}"),
        )
        .unwrap();
        let output = cli("emit-rust", None, &main);
        assert!(output.status.success(), "{output:?}");
        let rendered = String::from_utf8(output.stdout).unwrap();
        // One 64-element argument plus each 64-element read:
        // 512 exact fits; an additional array copy selects the AST.
        assert_eq!(
            rust_body(&rendered, "dur_fn_73756d").contains("enum DurBlock"),
            reads == 7
        );
        assert!(rust_body(&rendered, "dur_fn_6d61696e").contains("enum DurBlock"));
    }
}

#[test]
fn indexed_mutation_keeps_offset_live_across_short_circuit_and_matches_ast() {
    let dir = Temp::new();
    let main = dir.0.join("main.dur");
    let reference = dir.0.join("ref.dur");
    let program = r#"
        int index(int a) { return a + 1; }
        int main() {
            mut int[2] a = [17, 20];
            a[index(0)] += a[0];
            a[index(-1)] = a[1] + 5;
            mut float64[1] f = [10.0];
            f[0] /= 4.0;
            mut bool[2] b = [false, false];
            b[1] = (true || 1 / 0 == 0) && f[0] == 2.5;
            if (b[1]) { return a[0]; }
            return 0;
        }
    "#;
    fs::write(&main, program).unwrap();
    fs::write(
        &reference,
        format!(
            "struct Guard {{ bool ok; Option<Option<int>> ast_only; }} {}",
            program.replace(
                "if (b[1])",
                "if ((Guard { ok:true, ast_only:Option<Option<int>>::None }).ok && b[1])"
            )
        ),
    )
    .unwrap();
    let output = cli("emit-rust", None, &main);
    assert!(output.status.success(), "{output:?}");
    let rust = String::from_utf8(output.stdout).unwrap();
    let body = rust_body(&rust, "dur_fn_6d61696e");
    assert!(body.contains("enum DurBlock"));
    assert!(body.contains("(usize, bool)"));
    assert!(
        body.contains("dur_offset(")
            && body.contains("dur_slot_value(")
            && body.contains("dur_slot_set(")
    );
    let ast = cli("emit-rust", None, &reference);
    assert!(ast.status.success(), "{ast:?}");
    assert!(
        !rust_body(&String::from_utf8(ast.stdout).unwrap(), "dur_fn_6d61696e")
            .contains("enum DurBlock")
    );
    let deterministic = cli("check-deterministic", None, &main);
    assert_eq!(deterministic.status.code(), Some(1));

    for profile in ["debug", "speed", "size"] {
        let actual = cli("run", Some(profile), &main);
        let legacy = cli("run", Some(profile), &reference);
        assert!(actual.status.success(), "{actual:?}");
        assert_eq!(actual.status, legacy.status, "{legacy:?}");
        assert_eq!(actual.stdout, legacy.stdout);
        assert_eq!(actual.stdout, b"42\n");
        assert_eq!(actual.stderr, legacy.stderr);
    }
}

#[test]
fn indexed_mutation_traps_before_rhs_and_keeps_exact_runtime_fuel() {
    let dir = Temp::new();
    let main = dir.0.join("main.dur");
    let reference = dir.0.join("ref.dur");

    for (mutation, header) in [
        ("a[1] = 1 / 0;", "DUR: execution trap: index out of bounds"),
        (
            "a[-1] += 1 / 0;",
            "DUR: execution trap: index out of bounds",
        ),
        (
            "a[1 / 0] = 9223372036854775807 + 1;",
            "DUR: arithmetic trap: division by zero",
        ),
        ("a[0] *= 1 / 0;", "DUR: arithmetic trap: division by zero"),
        ("a[0] += 1;", "DUR: arithmetic trap: addition overflow"),
    ] {
        let tail = format!("mut int[1] a=[9223372036854775807]; {mutation} return a[0];");
        fs::write(&main, format!("int main(){{{tail}}}")).unwrap();
        fs::write(&reference, format!(
            "struct Guard {{ bool ok; Option<Option<int>> ast_only; }} int main(){{if ((Guard {{ ok:true, ast_only:Option<Option<int>>::None }}).ok) {{{tail}}} return 0;}}"
        )).unwrap();
        let actual = cli("run", Some("speed"), &main);
        let legacy = cli("run", Some("speed"), &reference);
        assert_eq!(actual.status.code(), Some(1), "{actual:?}");
        assert_eq!(actual.status, legacy.status, "{legacy:?}");
        assert!(actual.stdout.is_empty() && legacy.stdout.is_empty());
        assert_eq!(actual.stderr, legacy.stderr);
        assert_eq!(
            String::from_utf8_lossy(&actual.stderr).lines().next(),
            Some(header)
        );
    }

    for (tail, status) in [("{return a[0];}", 0), ("{{return a[0];}}", 1)] {
        let source =
            format!("int main(){{mut int[1] a=[0]; while (a[0] < 499997) {{a[0] += 1;}} {tail}}}");
        fs::write(&main, &source).unwrap();
        fs::write(
            &reference,
            format!(
                "struct Guard {{ bool ok; Option<Option<int>> ast_only; }} {}",
                source.replace(
                    "a[0] < 499997",
                    "(Guard { ok:true, ast_only:Option<Option<int>>::None }).ok && a[0] < 499997"
                )
            ),
        )
        .unwrap();
        let actual = cli("run", Some("speed"), &main);
        let legacy = cli("run", Some("speed"), &reference);
        assert_eq!(actual.status.code(), Some(status), "{actual:?}");
        assert_eq!(actual.status, legacy.status, "{legacy:?}");
        assert_eq!(actual.stdout, legacy.stdout);
        assert_eq!(actual.stderr, legacy.stderr);
        if status == 0 {
            assert_eq!(actual.stdout, b"499997\n");
        } else {
            assert!(actual.stdout.is_empty());
            assert_eq!(
                String::from_utf8_lossy(&actual.stderr).lines().next(),
                Some("DUR: execution limit: statement and loop budget exhausted")
            );
        }
    }
}

#[test]
fn flat_record_ir_preserves_nominal_values_calls_and_field_order() {
    let dir = Temp::new();
    let main = dir.0.join("main.dur");
    let hybrid = dir.0.join("hybrid.dur");
    let reference = dir.0.join("ref.dur");
    let program = r#"
        struct Pair { bool ready; float64 tag; int n; }
        Pair seed(int n) { return Pair { n: n, tag: 0.25, ready: true }; }
        int eval(Pair q, bool condition, Pair other) {
            if (condition && q.ready && q.tag == other.tag) { return q.n; }
            return 0;
        }
        int main() {
            Pair p = seed(40);
            mut Pair q = p;
            q = Pair { n: q.n + 2, ready: p.ready, tag: 0.25 };
            return eval(q, true || 1 / 0 == 0, p);
        }
    "#;
    fs::write(&main, program).unwrap();
    let mixed = format!(
        "struct Guard {{ bool ok; Option<Option<int>> ast_only; }} {}",
        program.replace(
            "return Pair { n: n, tag: 0.25, ready: true };",
            "if ((Guard { ok:true, ast_only:Option<Option<int>>::None }).ok) { return Pair { n:n, tag:0.25, ready:true }; } return Pair { n:0,tag:0.0,ready:false };"
        )
    );
    fs::write(&hybrid, &mixed).unwrap();
    fs::write(&reference, mixed
        .replace("if (condition &&", "if ((Guard { ok:true, ast_only:Option<Option<int>>::None }).ok && condition &&")
        .replace(
            "return eval(q, true || 1 / 0 == 0, p);",
            "if ((Guard { ok:true, ast_only:Option<Option<int>>::None }).ok) { return eval(q, true || 1 / 0 == 0, p); } return 0;"
        )
    ).unwrap();
    for (file, expected) in [
        (&main, [true, true, true]),
        (&hybrid, [false, true, true]),
        (&reference, [false, false, false]),
    ] {
        let generated = cli("emit-rust", None, file);
        assert!(generated.status.success(), "{generated:?}");
        let rust = String::from_utf8(generated.stdout).unwrap();
        let functions = ["dur_fn_73656564", "dur_fn_6576616c", "dur_fn_6d61696e"];
        for (name, selected) in functions.into_iter().zip(expected) {
            assert_eq!(
                rust_body(&rust, name).contains("enum DurBlock"),
                selected,
                "{name}"
            );
        }
        if expected[2] {
            assert!(rust_body(&rust, functions[2]).contains("(dur_ty_50616972, bool)"));
        }
    }
    let deterministic = cli("emit-rust-deterministic", None, &main);
    assert_eq!(deterministic.status.code(), Some(1));
    assert!(deterministic.stdout.is_empty());

    for profile in ["debug", "speed", "size"] {
        let actual = cli("run", Some(profile), &main);
        assert!(actual.status.success(), "{actual:?}");
        assert_eq!(actual.stdout, b"42\n");
        assert!(actual.stderr.is_empty());
        for file in [&hybrid, &reference] {
            let result = cli("run", Some(profile), file);
            assert_eq!(actual.status, result.status, "{result:?}");
            assert_eq!(actual.stdout, result.stdout);
            assert_eq!(actual.stderr, result.stderr);
        }
    }

    for (fields, header) in [
        (
            "second: 1 / 0, first: 9223372036854775807 + 1",
            "DUR: arithmetic trap: division by zero",
        ),
        (
            "first: 9223372036854775807 + 1, second: 1 / 0",
            "DUR: arithmetic trap: addition overflow",
        ),
    ] {
        let declarations = "struct R { int first; int second; }";
        let literal = format!("R r = R {{{fields}}}; return r.first;");
        fs::write(&main, format!("{declarations} int main(){{{literal}}}")).unwrap();
        fs::write(&reference, format!(
            "{declarations} struct Guard{{bool ok; Option<Option<int>> ast_only;}} int main(){{if ((Guard{{ok:true, ast_only:Option<Option<int>>::None}}).ok) {{{literal}}} return 0;}}"
        )).unwrap();
        let actual = cli("run", Some("speed"), &main);
        let legacy = cli("run", Some("speed"), &reference);
        assert_eq!(actual.status.code(), Some(1), "{actual:?}");
        assert_eq!(actual.status, legacy.status, "{legacy:?}");
        assert!(actual.stdout.is_empty() && legacy.stdout.is_empty());
        assert_eq!(actual.stderr, legacy.stderr);
        assert_eq!(
            String::from_utf8_lossy(&actual.stderr).lines().next(),
            Some(header)
        );
    }
}

#[test]
fn flat_record_projection_cap_and_non_scalar_record_fallback_are_local() {
    let dir = Temp::new();
    let main = dir.0.join("main.dur");
    let fields = (0..32).map(|i| format!("int f{i};")).collect::<String>();
    for reads in [15, 16] {
        let expression = "v.f0+".repeat(reads - 1) + "v.f0";
        fs::write(&main, format!(
            "struct Wide{{ {fields} }} struct Nested{{ Wide inner; Option<Option<int>> unsupported; }} int sum(Wide v){{return {expression};}} int nested(Nested v){{return v.inner.f0;}} int main(){{return 42;}}"
        )).unwrap();
        let generated = cli("emit-rust", None, &main);
        assert!(generated.status.success(), "{generated:?}");
        let rust = String::from_utf8(generated.stdout).unwrap();
        assert_eq!(
            rust_body(&rust, "dur_fn_73756d").contains("enum DurBlock"),
            reads == 15
        );
        assert!(!rust_body(&rust, "dur_fn_6e6573746564").contains("enum DurBlock"));
        assert!(rust_body(&rust, "dur_fn_6d61696e").contains("enum DurBlock"));
    }
}

#[test]
fn nested_record_ir_and_ast_keep_nominal_calls_projection_and_inner_field_order() {
    let dir = Temp::new();
    let main = dir.0.join("main.dur");
    let hybrid = dir.0.join("hybrid.dur");
    let reference = dir.0.join("ref.dur");
    let source = r#"
        struct Outer { Middle part; int extra; }
        struct Middle { Leaf leaf; bool enabled; }
        struct Leaf { int n; float64 fraction; }
        Outer make(int n) {
            return Outer { extra: 2, part: Middle { enabled: true, leaf: Leaf { fraction:0.25, n:n } } };
        }
        int read(Middle m, bool check, int other) {
            if (check && m.enabled && m.leaf.fraction == 0.25) { return m.leaf.n + other; }
            return 0;
        }
        int main() {
            Outer original = make(40);
            mut Outer copy = original;
            copy = Outer { extra: copy.extra, part: copy.part };
            return read(copy.part, true || 1 / 0 == 0, copy.extra);
        }
    "#;
    fs::write(&main, source).unwrap();
    let mixed = format!(
        "struct Guard {{ bool ok; Option<Option<int>> ast_only; }} {}",
        source.replace(
            "return Outer { extra: 2, part: Middle { enabled: true, leaf: Leaf { fraction:0.25, n:n } } };",
            "if ((Guard {ok:true, ast_only:Option<Option<int>>::None}).ok) { return Outer { extra:2, part:Middle {enabled:true,leaf:Leaf{fraction:0.25,n:n}} }; } return Outer {extra:0,part:Middle{enabled:false,leaf:Leaf{fraction:0.0,n:0}}};"
        )
    );
    fs::write(&hybrid, &mixed).unwrap();
    fs::write(&reference, mixed
        .replace("if (check &&", "if ((Guard {ok:true, ast_only:Option<Option<int>>::None}).ok && check &&")
        .replace(
            "return read(copy.part, true || 1 / 0 == 0, copy.extra);",
            "if ((Guard {ok:true, ast_only:Option<Option<int>>::None}).ok) { return read(copy.part, true || 1 / 0 == 0, copy.extra); } return 0;"
        )
    ).unwrap();
    for (file, in_ir) in [
        (&main, [true, true, true]),
        (&hybrid, [false, true, true]),
        (&reference, [false, false, false]),
    ] {
        let emitted = cli("emit-rust", None, file);
        assert!(emitted.status.success(), "{emitted:?}");
        let rust = String::from_utf8(emitted.stdout).unwrap();
        for (symbol, selected) in ["dur_fn_6d616b65", "dur_fn_72656164", "dur_fn_6d61696e"]
            .into_iter()
            .zip(in_ir)
        {
            assert_eq!(
                rust_body(&rust, symbol).contains("enum DurBlock"),
                selected,
                "{symbol}"
            );
        }
        if in_ir[2] {
            assert!(rust_body(&rust, "dur_fn_6d61696e").contains("(dur_ty_4d6964646c65, bool)"));
        }
    }
    let deterministic = cli("emit-rust-deterministic", None, &main);
    assert_eq!(deterministic.status.code(), Some(1));
    assert!(deterministic.stdout.is_empty());

    for profile in ["debug", "speed", "size"] {
        let actual = cli("run", Some(profile), &main);
        assert!(actual.status.success(), "{actual:?}");
        assert_eq!(actual.stdout, b"42\n");
        assert!(actual.stderr.is_empty());
        for file in [&hybrid, &reference] {
            let result = cli("run", Some(profile), file);
            assert_eq!(actual.status, result.status, "{result:?}");
            assert_eq!(actual.stdout, result.stdout);
            assert_eq!(actual.stderr, result.stderr);
        }
    }
    for (fields, header) in [
        (
            "second: 1 / 0, first: 9223372036854775807 + 1",
            "DUR: arithmetic trap: division by zero",
        ),
        (
            "first: 9223372036854775807 + 1, second: 1 / 0",
            "DUR: arithmetic trap: addition overflow",
        ),
    ] {
        let declarations = "struct Top { Part inner; } struct Part { int first; int second; }";
        let tail = format!("Top t = Top {{inner: Part {{{fields}}}}}; return t.inner.first;");
        fs::write(&main, format!("{declarations} int main(){{{tail}}}")).unwrap();
        fs::write(&reference, format!(
            "{declarations} struct Guard{{bool ok; Option<Option<int>> ast_only;}} int main(){{if ((Guard{{ok:true, ast_only:Option<Option<int>>::None}}).ok) {{{tail}}} return 0;}}"
        )).unwrap();
        let actual = cli("run", Some("speed"), &main);
        let legacy = cli("run", Some("speed"), &reference);
        assert_eq!(actual.status.code(), Some(1), "{actual:?}");
        assert_eq!(actual.status, legacy.status, "{legacy:?}");
        assert!(actual.stdout.is_empty() && legacy.stdout.is_empty());
        assert_eq!(actual.stderr, legacy.stderr);
        assert_eq!(
            String::from_utf8_lossy(&actual.stderr).lines().next(),
            Some(header)
        );
    }
}

#[test]
fn nested_renderer_bound_counts_transitive_leaf_and_projected_cells() {
    let dir = Temp::new();
    let main = dir.0.join("main.dur");
    let fields = (0..32).map(|i| format!("int f{i};")).collect::<String>();
    for reads in [7, 8] {
        let expression = "v.child.f0+".repeat(reads - 1) + "v.child.f0";
        fs::write(&main, format!(
            "struct Outer{{Inner child;}} struct Inner{{{fields}}} int sum(Outer v, Inner extra){{return {expression};}} int main(){{return 42;}}"
        )).unwrap();
        let generated = cli("emit-rust", None, &main);
        assert!(generated.status.success(), "{generated:?}");
        let rust = String::from_utf8(generated.stdout).unwrap();
        // 64 cells in parameters, another 32 for each load and each
        // projection. Seven uses reach 512 exactly; eight falls back.
        assert_eq!(
            rust_body(&rust, "dur_fn_73756d").contains("enum DurBlock"),
            reads == 7
        );
        assert!(rust_body(&rust, "dur_fn_6d61696e").contains("enum DurBlock"));
    }
}

#[test]
fn nested_record_writes_match_ast_across_profiles_and_preserve_copy_isolation() {
    let dir = Temp::new();
    let main = dir.0.join("main.dur");
    let reference = dir.0.join("ref.dur");
    let program = r#"
        struct Inner { int n; bool ready; float64 fraction; }
        struct Outer { Inner part; int sibling; }
        int rhs(bool ok, int n) { if (ok) { return n; } return 0; }
        int main() {
            mut Outer r = Outer { part:Inner {n:20, ready:false, fraction:0.25}, sibling:2 };
            Outer saved = r;
            r.part.n += rhs(true || 1 / 0 == 0, r.part.n);
            r.part.ready = true;
            r.part.fraction *= 2.0;
            r.part = Inner { n:r.part.n, ready:r.part.ready, fraction:r.part.fraction };
            if (r.part.ready && r.part.fraction == 0.5 && saved.part.n == 20
                && !saved.part.ready && saved.part.fraction == 0.25) {
                return r.part.n + r.sibling;
            }
            return 0;
        }
    "#;
    fs::write(&main, program).unwrap();
    fs::write(
        &reference,
        format!(
            "struct Guard {{bool ok; Option<Option<int>> ast_only;}} {}",
            program.replace(
                "if (r.part.ready",
                "if ((Guard {ok:true, ast_only:Option<Option<int>>::None}).ok && r.part.ready"
            )
        ),
    )
    .unwrap();
    let ir = cli("emit-rust", None, &main);
    assert!(ir.status.success(), "{ir:?}");
    let rust = String::from_utf8(ir.stdout).unwrap();
    let body = rust_body(&rust, "dur_fn_6d61696e");
    assert!(body.contains("enum DurBlock"));
    assert!(body.contains("((), i64, bool)"));
    assert!(body.contains(".dur_field_70617274.dur_field_6e ="));
    let ast = cli("emit-rust", None, &reference);
    assert!(ast.status.success(), "{ast:?}");
    assert!(
        !rust_body(&String::from_utf8(ast.stdout).unwrap(), "dur_fn_6d61696e")
            .contains("enum DurBlock")
    );
    assert_eq!(
        cli("check-deterministic", None, &main).status.code(),
        Some(1)
    );
    for profile in ["debug", "speed", "size"] {
        let actual = cli("run", Some(profile), &main);
        let prior = cli("run", Some(profile), &reference);
        assert!(actual.status.success(), "{actual:?}");
        assert_eq!(actual.status, prior.status, "{prior:?}");
        assert_eq!(actual.stdout, b"42\n");
        assert_eq!(actual.stdout, prior.stdout);
        assert_eq!(actual.stderr, prior.stderr);
        assert!(actual.stderr.is_empty());
    }
}

#[test]
fn projected_copy_writes_keep_trap_order_fuel_and_source_rejections() {
    let dir = Temp::new();
    let main = dir.0.join("main.dur");
    let reference = dir.0.join("ref.dur");
    let declarations = "struct Leaf{int n;} struct Outer{Leaf leaf;}";
    for (mutation, header) in [
        (
            "r.leaf.n += 1 / 0;",
            "DUR: arithmetic trap: division by zero",
        ),
        ("r.leaf.n += 1;", "DUR: arithmetic trap: addition overflow"),
        (
            "r.leaf.n *= 2;",
            "DUR: arithmetic trap: multiplication overflow",
        ),
    ] {
        let tail = format!(
            "mut Outer r=Outer{{leaf:Leaf{{n:9223372036854775807}}}}; {mutation} return r.leaf.n;"
        );
        fs::write(&main, format!("{declarations} int main(){{{tail}}}")).unwrap();
        fs::write(&reference, format!(
            "{declarations} struct Guard{{bool ok; Option<Option<int>> ast_only;}} int main(){{if ((Guard{{ok:true, ast_only:Option<Option<int>>::None}}).ok) {{{tail}}} return 0;}}"
        )).unwrap();
        let ir = cli("run", Some("speed"), &main);
        let ast = cli("run", Some("speed"), &reference);
        assert_eq!(ir.status.code(), Some(1), "{ir:?}");
        assert_eq!(ir.status, ast.status, "{ast:?}");
        assert!(ir.stdout.is_empty() && ast.stdout.is_empty());
        assert_eq!(ir.stderr, ast.stderr);
        assert_eq!(
            String::from_utf8_lossy(&ir.stderr).lines().next(),
            Some(header)
        );
    }
    for (tail, status) in [("{return r.leaf.n;}", 0), ("{{return r.leaf.n;}}", 1)] {
        let program = format!("{declarations} int main(){{mut Outer r=Outer{{leaf:Leaf{{n:0}}}}; while (r.leaf.n < 499997) {{r.leaf.n += 1;}} {tail}}}");
        fs::write(&main, &program).unwrap();
        fs::write(
            &reference,
            format!(
                "struct Guard{{bool ok; Option<Option<int>> ast_only;}} {}",
                program.replace(
                    "r.leaf.n < 499997",
                    "(Guard{ok:true, ast_only:Option<Option<int>>::None}).ok && r.leaf.n < 499997"
                )
            ),
        )
        .unwrap();
        let ir = cli("run", Some("speed"), &main);
        let ast = cli("run", Some("speed"), &reference);
        assert_eq!(ir.status.code(), Some(status), "{ir:?}");
        assert_eq!(ir.status, ast.status, "{ast:?}");
        assert_eq!(ir.stdout, ast.stdout);
        assert_eq!(ir.stderr, ast.stderr);
        if status == 0 {
            assert_eq!(ir.stdout, b"499997\n");
        } else {
            assert!(ir.stdout.is_empty());
            assert_eq!(
                String::from_utf8_lossy(&ir.stderr).lines().next(),
                Some("DUR: execution limit: statement and loop budget exhausted")
            );
        }
    }

    for (declarations, body, error) in [
        (declarations, "Outer v=Outer{leaf:Leaf{n:0}}; v.leaf.n=42; return v.leaf.n;", "field assignment requires a mutable record"),
        (declarations, "mut Outer v=Outer{leaf:Leaf{n:0}}; v.leaf.bad=42; return 0;", "unknown field"),
        (declarations, "mut Outer v=Outer{leaf:Leaf{n:0}}; ref int loan=ref v.leaf.n; v.leaf.n+=42; return *loan;", "conflict"),
        ("struct A{int n;} struct B{int n;} struct C{A a;}", "mut C c=C{a:A{n:0}}; c.a=B{n:42}; return 0;", "field assignment value"),
        ("struct B{bool on;}", "mut B b=B{on:false}; b.on+=true; return 0;", "compound field assignment"),
        ("struct A{int[1] values;}", "mut A a=A{values:[0]}; a.values+=[42]; return 0;", "compound field assignment"),
    ] {
        fs::write(&main, format!("{declarations} int main(){{{body}}}")).unwrap();
        for op in ["check", "emit-rust"] {
            let error_out = cli(op, None, &main);
            assert_eq!(error_out.status.code(), Some(1), "{op}: {error_out:?}");
            assert!(error_out.stdout.is_empty());
            assert!(String::from_utf8_lossy(&error_out.stderr).contains(error), "{op}: {error_out:?} missing {error}");
        }
    }
}

#[test]
fn compound_copy_write_captures_before_a_reborrowed_rhs_mutates_the_destination() {
    let dir = Temp::new();
    let main = dir.0.join("main.dur");
    fs::write(
        &main,
        r#"
        struct Leaf { int n; }
        struct Outer { Leaf leaf; }
        int change(mut ref int value) { *value = 100; return 22; }
        int main() {
            mut Outer original = Outer { leaf:Leaf { n:20 } };
            Outer saved = original;
            original.leaf.n += change(mut ref original.leaf.n);
            if (saved.leaf.n == 20) { return original.leaf.n; }
            return 0;
        }
    "#,
    )
    .unwrap();
    // Borrowed calls are intentionally emitted via checked AST rather than
    // this IR; reading old after the call would incorrectly produce 122.
    let emitted = cli("emit-rust", None, &main);
    assert!(emitted.status.success(), "{emitted:?}");
    assert!(!rust_body(
        &String::from_utf8(emitted.stdout).unwrap(),
        "dur_fn_6d61696e"
    )
    .contains("enum DurBlock"));
    let result = cli("run", Some("speed"), &main);
    assert!(result.status.success(), "{result:?}");
    assert_eq!(result.stdout, b"42\n");
}

#[test]
fn nested_record_array_values_and_whole_field_writes_agree_with_checked_ast() {
    let dir = Temp::new();
    let main = dir.0.join("main.dur");
    let hybrid = dir.0.join("hybrid.dur");
    let reference = dir.0.join("ref.dur");
    let program = r#"
        struct Outer { Inner inner; int bias; }
        struct Inner { int[2] numbers; bool[2] flags; float64[1] weights; }
        Outer create(int n) { return Outer { bias:0, inner:Inner { numbers:[n,2], flags:[false,false], weights:[0.5] } }; }
        int sum(int[2] values, bool check, int bias) {
            if (check) { return values[0] + values[1] + bias; }
            return 0;
        }
        int main() {
            mut Outer r = create(10);
            Outer previous = r;
            r.inner.numbers = [r.inner.numbers[1], 40];
            r.inner.flags = [true, false];
            r.inner.weights = [2.5];
            if (previous.inner.numbers[0] == 10 && previous.inner.numbers[1] == 2 &&
                !previous.inner.flags[0] && previous.inner.weights[0] == 0.5 &&
                r.inner.flags[0] && !r.inner.flags[1] && r.inner.weights[0] == 2.5) {
                return sum(r.inner.numbers, true || 1 / 0 == 0, r.bias);
            }
            return 0;
        }
    "#;
    fs::write(&main, program).unwrap();
    let mixed = format!(
        "struct Guard {{bool ok; Option<Option<int>> ast_only;}} {}",
        program.replace(
            "return Outer { bias:0, inner:Inner { numbers:[n,2], flags:[false,false], weights:[0.5] } };",
            "if ((Guard{ok:true,ast_only:Option<Option<int>>::None}).ok) { return Outer {bias:0,inner:Inner{numbers:[n,2],flags:[false,false],weights:[0.5]}}; } return Outer{bias:0,inner:Inner{numbers:[0,0],flags:[false,false],weights:[0.0]}};"
        )
    );
    fs::write(&hybrid, &mixed).unwrap();
    fs::write(
        &reference,
        mixed
            .replace(
                "if (check)",
                "if ((Guard{ok:true,ast_only:Option<Option<int>>::None}).ok && check)",
            )
            .replace(
                "if (previous.",
                "if ((Guard{ok:true,ast_only:Option<Option<int>>::None}).ok && previous.",
            ),
    )
    .unwrap();
    for (file, expected) in [
        (&main, [true, true, true]),
        (&hybrid, [false, true, true]),
        (&reference, [false, false, false]),
    ] {
        let emitted = cli("emit-rust", None, file);
        assert!(emitted.status.success(), "{emitted:?}");
        let rust = String::from_utf8(emitted.stdout).unwrap();
        for (symbol, selected) in ["dur_fn_637265617465", "dur_fn_73756d", "dur_fn_6d61696e"]
            .into_iter()
            .zip(expected)
        {
            assert_eq!(
                rust_body(&rust, symbol).contains("enum DurBlock"),
                selected,
                "{symbol}"
            );
        }
        if expected[2] {
            let main_body = rust_body(&rust, "dur_fn_6d61696e");
            assert!(main_body.contains("([i64; 2], bool)"));
            assert!(main_body.contains(".dur_field_696e6e6572.dur_field_6e756d62657273 ="));
        }
    }
    let deterministic = cli("emit-rust-deterministic", None, &main);
    assert_eq!(deterministic.status.code(), Some(1));
    assert!(deterministic.stdout.is_empty());

    for profile in ["debug", "speed", "size"] {
        let output = cli("run", Some(profile), &main);
        assert!(output.status.success(), "{output:?}");
        assert_eq!(
            output.stdout,
            b"42
"
        );
        assert!(output.stderr.is_empty());
        for file in [&hybrid, &reference] {
            let comparison = cli("run", Some(profile), file);
            assert_eq!(output.status, comparison.status, "{comparison:?}");
            assert_eq!(output.stdout, comparison.stdout);
            assert_eq!(output.stderr, comparison.stderr);
        }
    }

    let declarations = "struct Outer { Inner inner; } struct Inner { int[2] numbers; }";
    for (tail, expected) in [
        ("return (Outer{inner:Inner{numbers:[1/0,0]}}).inner.numbers[-1];", "DUR: arithmetic trap: division by zero"),
        ("return (Outer{inner:Inner{numbers:[1,0]}}).inner.numbers[2];", "DUR: execution trap: index out of bounds"),
        ("mut Outer r=Outer{inner:Inner{numbers:[1,2]}}; r.inner.numbers=[1/0,9223372036854775807+1]; return r.inner.numbers[0];", "DUR: arithmetic trap: division by zero"),
    ] {
        fs::write(&main, format!("{declarations} int main(){{{tail}}}")).unwrap();
        fs::write(&reference, format!(
            "{declarations} struct Guard{{bool ok;Option<Option<int>> ast_only;}} int main(){{if((Guard{{ok:true,ast_only:Option<Option<int>>::None}}).ok) {{{tail}}} return 0;}}"
        )).unwrap();
        let ir = cli("run", Some("speed"), &main);
        let ast = cli("run", Some("speed"), &reference);
        assert_eq!(ir.status.code(), Some(1), "{ir:?}");
        assert_eq!(ir.status, ast.status, "{ast:?}");
        assert!(ir.stdout.is_empty() && ast.stdout.is_empty());
        assert_eq!(ir.stderr, ast.stderr);
        assert_eq!(String::from_utf8_lossy(&ir.stderr).lines().next(), Some(expected));
    }

    for (write, error) in [
        ("r.inner.numbers=[1];", "field assignment value"),
        ("r.inner.numbers=[true,false];", "field assignment value"),
        ("r.inner.numbers+=[1,2];", "compound field assignment"),
        ("r.inner.numbers[0][0]=42;", ""),
    ] {
        fs::write(&main, format!(
            "{declarations} int main(){{mut Outer r=Outer{{inner:Inner{{numbers:[1,2]}}}}; {write} return 0;}}"
        )).unwrap();
        let out = cli("check", None, &main);
        assert_eq!(out.status.code(), Some(1), "{out:?}");
        assert!(out.stdout.is_empty());
        assert!(
            String::from_utf8_lossy(&out.stderr).contains(error),
            "{out:?}"
        );
    }
}

#[test]
fn record_array_projection_and_leaf_width_count_in_the_aggregate_cap() {
    let dir = Temp::new();
    let main = dir.0.join("main.dur");
    for reads in [2, 3] {
        let expression = "v.child.lane[0]+".repeat(reads - 1) + "v.child.lane[0]";
        fs::write(&main, format!(
            "struct Outer{{Inner child;}} struct Inner{{int[64] lane;}} int sum(Outer v,Inner extra){{return {expression};}} int main(){{return 42;}}"
        )).unwrap();
        let output = cli("emit-rust", None, &main);
        assert!(output.status.success(), "{output:?}");
        let rust = String::from_utf8(output.stdout).unwrap();
        // 128 cells in parameters, another 192 per use: root read,
        // nested record projection and full 64-element array projection.
        assert_eq!(
            rust_body(&rust, "dur_fn_73756d").contains("enum DurBlock"),
            reads == 2
        );
        assert!(rust_body(&rust, "dur_fn_6d61696e").contains("enum DurBlock"));
    }
}

#[test]
fn composed_indexed_writes_preserve_nominal_slots_and_copy_isolation() {
    let dir = Temp::new();
    let main = dir.0.join("main.dur");
    let reference = dir.0.join("ref.dur");
    let program = r#"
        struct Outer { Inner part; int sibling; }
        struct Inner { int[2] numbers; float64[1] weights; bool[1] flags; }
        int index(bool ok) { if (ok) { return 1; } return 0; }
        int main() {
            mut Outer r=Outer { part: Inner {numbers:[20,22],weights:[1.25],flags:[false]}, sibling:2 };
            Outer saved=r;
            r.part.numbers[index(true)] += r.part.numbers[0];
            r.part.numbers[0] = r.part.numbers[1] - r.sibling;
            r.part.weights[0] *= 2.0;
            r.part.flags[0] = (true || 1/0==0) && r.part.weights[0]==2.5;
            if (r.part.flags[0] && !saved.part.flags[0] &&
                saved.part.weights[0]==1.25 && saved.part.numbers[0]==20 && saved.part.numbers[1]==22) {
                return r.part.numbers[0] + r.sibling;
            }
            return 0;
        }
    "#;
    fs::write(&main, program).unwrap();
    fs::write(
        &reference,
        format!(
            "struct Guard{{bool ok;Option<Option<int>> ast_only;}} {}",
            program.replace(
                "if (r.part.flags[0]",
                "if ((Guard{ok:true,ast_only:Option<Option<int>>::None}).ok && r.part.flags[0]"
            )
        ),
    )
    .unwrap();
    let generated = cli("emit-rust", None, &main);
    assert!(generated.status.success(), "{generated:?}");
    let rust = String::from_utf8(generated.stdout).unwrap();
    let body = rust_body(&rust, "dur_fn_6d61696e");
    assert!(body.contains("enum DurBlock"));
    assert!(body.contains("(usize, bool)"));
    assert!(body.contains("dur_slot_set(&mut dur_slot_"));
    assert!(body.contains(".dur_field_70617274.dur_field_6e756d62657273,"));
    let ast = cli("emit-rust", None, &reference);
    assert!(ast.status.success(), "{ast:?}");
    assert!(
        !rust_body(&String::from_utf8(ast.stdout).unwrap(), "dur_fn_6d61696e")
            .contains("enum DurBlock")
    );
    assert_eq!(
        cli("check-deterministic", None, &main).status.code(),
        Some(1)
    );
    for profile in ["debug", "speed", "size"] {
        let actual = cli("run", Some(profile), &main);
        let baseline = cli("run", Some(profile), &reference);
        assert!(actual.status.success(), "{actual:?}");
        assert_eq!(actual.status, baseline.status, "{baseline:?}");
        assert_eq!(
            actual.stdout,
            b"42
"
        );
        assert_eq!(actual.stdout, baseline.stdout);
        assert_eq!(actual.stderr, baseline.stderr);
    }
}

#[test]
fn composed_indexed_write_checks_bounds_before_rhs_and_retains_native_metering() {
    let dir = Temp::new();
    let main = dir.0.join("main.dur");
    let reference = dir.0.join("ref.dur");
    let declarations = "struct Outer{Inner child;} struct Inner{int[1] values;}";
    for (write, trap) in [
        (
            "r.child.values[1]=1/0;",
            "DUR: execution trap: index out of bounds",
        ),
        (
            "r.child.values[-1]+=1/0;",
            "DUR: execution trap: index out of bounds",
        ),
        (
            "r.child.values[1/0]=9223372036854775807+1;",
            "DUR: arithmetic trap: division by zero",
        ),
        (
            "r.child.values[0]+=1/0;",
            "DUR: arithmetic trap: division by zero",
        ),
        (
            "r.child.values[0]+=1;",
            "DUR: arithmetic trap: addition overflow",
        ),
    ] {
        let tail = format!("mut Outer r=Outer{{child:Inner{{values:[9223372036854775807]}}}}; {write} return r.child.values[0];");
        fs::write(&main, format!("{declarations} int main(){{{tail}}}")).unwrap();
        fs::write(&reference, format!(
            "{declarations} struct Guard{{bool ok;Option<Option<int>> ast_only;}} int main(){{if((Guard{{ok:true,ast_only:Option<Option<int>>::None}}).ok){{{tail}}}return 0;}}"
        )).unwrap();
        let ir = cli("run", Some("speed"), &main);
        let ast = cli("run", Some("speed"), &reference);
        assert_eq!(ir.status.code(), Some(1), "{ir:?}");
        assert_eq!(ir.status, ast.status, "{ast:?}");
        assert!(ir.stdout.is_empty() && ast.stdout.is_empty());
        assert_eq!(ir.stderr, ast.stderr);
        assert_eq!(
            String::from_utf8_lossy(&ir.stderr).lines().next(),
            Some(trap)
        );
    }
    for (tail, status) in [
        ("{return r.child.values[0];}", 0),
        ("{{return r.child.values[0];}}", 1),
    ] {
        let source = format!("{declarations} int main(){{mut Outer r=Outer{{child:Inner{{values:[0]}}}};while(r.child.values[0]<499997){{r.child.values[0]+=1;}}{tail}}}");
        fs::write(&main, &source).unwrap();
        fs::write(
            &reference,
            format!(
                "struct Guard{{bool ok;Option<Option<int>> ast_only;}} {}",
                source.replace(
                    "r.child.values[0]<499997",
                    "(Guard{ok:true,ast_only:Option<Option<int>>::None}).ok && r.child.values[0]<499997"
                )
            ),
        )
        .unwrap();
        let ir = cli("run", Some("speed"), &main);
        let ast = cli("run", Some("speed"), &reference);
        assert_eq!(ir.status.code(), Some(status), "{ir:?}");
        assert_eq!(ir.status, ast.status, "{ast:?}");
        assert_eq!(ir.stdout, ast.stdout);
        assert_eq!(ir.stderr, ast.stderr);
        if status == 0 {
            assert_eq!(
                ir.stdout,
                b"499997
"
            );
        } else {
            assert!(ir.stdout.is_empty());
            assert_eq!(
                String::from_utf8_lossy(&ir.stderr).lines().next(),
                Some("DUR: execution limit: statement and loop budget exhausted")
            );
        }
    }

    for (declaration, body, expected) in [
        (declarations, "Outer r=Outer{child:Inner{values:[0]}};r.child.values[0]=42;return 0;", "immutable binding"),
        (declarations, "mut Outer r=Outer{child:Inner{values:[0]}};r.child.values[true]=42;return 0;", "array index"),
        (declarations, "mut Outer r=Outer{child:Inner{values:[0]}};r.child.values[0]=false;return 0;", "array assignment"),
        (declarations, "mut Outer r=Outer{child:Inner{values:[0]}};r.child[0]=42;return 0;", "requires an array"),
        ("struct A{bool[1] values;}", "mut A a=A{values:[false]};a.values[0]+=true;return 0;", "compound assignment"),
        ("struct A{int[1] values; own Bytes owner;}", "mut A r=A{values:[0],owner:own_bytes(bytes_from_utf8(\"x\"))};r.values[0]=42;return 0;", "mutable owned Copy record"),
    ] {
        fs::write(&main, format!("{declaration} int main(){{{body}}}")).unwrap();
        let out = cli("check", None, &main);
        assert_eq!(out.status.code(), Some(1), "{out:?}");
        assert!(out.stdout.is_empty());
        assert!(String::from_utf8_lossy(&out.stderr).contains(expected), "{out:?} missing {expected}");
    }
}

#[test]
fn integer_bits_and_shifts_match_verified_and_checked_ast_paths() {
    let dir = Temp::new();
    let verified = dir.0.join("bits.dur");
    let ast = dir.0.join("bits-ast.dur");
    let prefix = "struct Guard { bool ok; Option<Option<int>> ast_only; }";
    let guard = "(Guard{ok:true,ast_only:Option<Option<int>>::None}).ok";
    for (body, stdout, stderr) in [
        (
            "int a=5; int b=2;
             if ((2|4^6&3)!=6 || ~(-1)!=0 || 1<<4>>2!=4 || -3>>1 != -2){return -1;}
             if ((-1<<63) != -0x8000000000000000){return -2;}
             return (a<<b+1)+2;",
            "42\n",
            "",
        ),
        (
            "return 0 << 64;",
            "",
            "DUR: arithmetic trap: shift count out of range\n",
        ),
        (
            "return 1 >> -1;",
            "",
            "DUR: arithmetic trap: shift count out of range\n",
        ),
        (
            "return 1 << 63;",
            "",
            "DUR: arithmetic trap: left shift overflow\n",
        ),
        (
            "return -2 << 63;",
            "",
            "DUR: arithmetic trap: left shift overflow\n",
        ),
        (
            "return (1/0) << (1%0);",
            "",
            "DUR: arithmetic trap: division by zero\n",
        ),
        (
            "return (~0) & (1%0);",
            "",
            "DUR: arithmetic trap: remainder by zero\n",
        ),
    ] {
        fs::write(&verified, format!("int main(){{{body}}}")).unwrap();
        fs::write(
            &ast,
            format!("{prefix} int main(){{if({guard}){{{body}}}return 0;}}"),
        )
        .unwrap();
        let generated = cli("emit-rust", None, &verified);
        assert!(generated.status.success(), "{generated:?}");
        assert!(rust_body(
            &String::from_utf8_lossy(&generated.stdout),
            "dur_fn_6d61696e"
        )
        .contains("enum DurBlock"));
        let generated = cli("emit-rust", None, &ast);
        assert!(generated.status.success(), "{generated:?}");
        assert!(!rust_body(
            &String::from_utf8_lossy(&generated.stdout),
            "dur_fn_6d61696e"
        )
        .contains("enum DurBlock"));
        for (op, file) in [
            ("run", &verified),
            ("run", &ast),
            ("run-deterministic", &verified),
        ] {
            let out = cli(op, Some("speed"), file);
            assert_eq!(
                out.status.code(),
                Some(i32::from(!stderr.is_empty())),
                "{body}: {out:?}"
            );
            assert_eq!(String::from_utf8_lossy(&out.stdout), stdout);
            let observed = String::from_utf8_lossy(&out.stderr);
            if stderr.is_empty() {
                assert!(observed.is_empty(), "{out:?}");
            } else {
                let mut lines = observed.lines();
                assert_eq!(lines.next(), Some(stderr.trim_end()));
                assert_eq!(
                    lines.next(),
                    Some("DUR Next: program failed (exit status: 1)")
                );
                assert_eq!(lines.next(), None);
            }
        }
    }
}

#[test]
fn integer_range_is_native_and_matches_the_documented_desugaring_fuel() {
    let dir = Temp::new();
    let source = dir.0.join("range.dur");
    let example = Path::new(env!("CARGO_MANIFEST_DIR")).join("examples/range_loops.dur");
    let witnessed = cli("run", Some("speed"), &example);
    assert!(witnessed.status.success(), "{witnessed:?}");
    assert_eq!(witnessed.stdout, b"42\n");

    fs::write(
        &source,
        "int main(){mut int sum=0; for(int i in -1..4){if(i==2){continue;} sum+=i;}return sum+39;}",
    )
    .unwrap();
    let det = cli("run-deterministic", Some("speed"), &source);
    assert!(det.status.success(), "{det:?}");
    assert_eq!(det.stdout, b"42\n");

    let expanded = dir.0.join("expanded.dur");
    // Function entry costs one tick as well: 3*n+7 reaches the budget.
    for (n, success) in [(333_331, true), (333_332, false)] {
        fs::write(
            &source,
            format!("int main(){{for(int i in 0..{n}){{}} return 42;}}"),
        )
        .unwrap();
        fs::write(&expanded, format!("int main(){{{{mut int current=0; int end={n}; while(current<end){{int i=current;current+=1;}}}} return 42;}}")).unwrap();
        for profile in ["debug", "speed"] {
            let for_loop = cli("run", Some(profile), &source);
            let while_loop = cli("run", Some(profile), &expanded);
            assert_eq!(for_loop.status.success(), success, "{n}: {for_loop:?}");
            assert_eq!(for_loop.status, while_loop.status);
            assert_eq!(for_loop.stdout, while_loop.stdout);
            assert_eq!(for_loop.stderr, while_loop.stderr);
            if success {
                assert_eq!(for_loop.stdout, b"42\n");
            } else {
                assert!(String::from_utf8_lossy(&for_loop.stderr)
                    .contains("statement and loop budget exhausted"));
            }
        }
    }
}

#[test]
fn unconditional_loops_preserve_control_and_budget_in_native_profiles() {
    let dir = Temp::new();
    let src = dir.0.join("loops.dur");
    fs::write(&src, "int main(){mut int sum=0; loop { while(true){sum+=1;break;} if(sum<42){continue;} return sum; }}").unwrap();
    for op in ["run", "run-deterministic"] {
        let out = cli(op, Some("speed"), &src);
        assert!(out.status.success(), "{out:?}");
        assert_eq!(out.stdout, b"42\n");
    }
    fs::write(&src, "int main(){loop{}}").unwrap();
    for op in ["run", "run-deterministic"] {
        let out = cli(op, Some("speed"), &src);
        assert_eq!(out.status.code(), Some(1), "{out:?}");
        assert!(out.stdout.is_empty());
        assert!(
            String::from_utf8_lossy(&out.stderr).contains("statement and loop budget exhausted")
        );
    }
    fs::write(&src, "int main(){mut own Bytes x; loop {x=own_bytes(bytes_from_hex(\"2a\"));break;} return bytes_get(borrow_bytes(ref x),0);}").unwrap();
    let out = cli("run", Some("speed"), &src);
    assert!(out.status.success(), "{out:?}");
    assert_eq!(out.stdout, b"42\n");
}

#[test]
fn scoped_constants_fold_with_runtime_arithmetic_and_never_execute_skipped_traps() {
    let dir = Temp::new();
    let src = dir.0.join("constants.dur");
    fs::write(
        &src,
        "int main(){
           const int base=0x5;
           const int64 whole=(base << 3)+2;
           const bool quiet=false && ((1/0)==0);
           const bool also_quiet=true || (1<<63)==0;
           if(quiet || !also_quiet){return -1;}
           { const int base=whole+1; if(base!=43){return -2;} }
           return whole;
         }",
    )
    .unwrap();
    let emitted = cli("emit-rust", None, &src);
    assert!(emitted.status.success(), "{emitted:?}");
    let body = String::from_utf8_lossy(&emitted.stdout);
    let main = rust_body(&body, "dur_fn_6d61696e");
    assert!(main.contains("42i64"));
    assert!(!main.contains("dur_div("));
    for op in ["run", "run-deterministic"] {
        let out = cli(op, Some("speed"), &src);
        assert!(out.status.success(), "{out:?}");
        assert_eq!(out.stdout, b"42\n");
    }
    for (source, reason) in [
        ("int main(){const int x=1/0;return x;}", "division by zero"),
        ("int main(){const int x=1<<63;return x;}", "left shift overflow"),
        ("int main(){const bool x=false && (true + 1 == 2); return 42;}", "expected int operand"),
        ("int main(){const int x=1; { int x=2; const int y=x; return y; }}", "x is not a preceding visible local constant"),
        ("int main(){const int i=1; for (int i in 0..1){const int y=i;} return i;}", "i is not a preceding visible local constant"),
        ("int main(){const int i=1; match(Option<int>::Some(2)){ Option::Some(i) => {const int y=i;return y;}, Option::None => {return 0;} } }", "i is not a preceding visible local constant"),
        ("int main(){const int x=later; const int later=42; return x;}", "later is not a preceding visible local constant"),
    ] {
        fs::write(&src, source).unwrap();
        let bad = cli("check-json", None, &src);
        assert_eq!(bad.status.code(), Some(1), "{source}: {bad:?}");
        assert!(String::from_utf8_lossy(&bad.stdout).contains(reason), "{source}: {bad:?}");
    }
}

#[test]
fn void_procedures_execute_with_exact_control_and_type_rules() {
    let dir = Temp::new();
    let src = dir.0.join("main.dur");
    fs::write(
        &src,
        "void invoke(bool safe){if(safe){return;} int error=1/0;}
                     void nested(){invoke(true);}
                     int main(){nested();return 42;}",
    )
    .unwrap();
    let generated = cli("emit-rust", None, &src);
    assert!(generated.status.success(), "{generated:?}");
    let rendered = String::from_utf8_lossy(&generated.stdout);
    for symbol in [
        "dur_fn_696e766f6b65",
        "dur_fn_6e6573746564",
        "dur_fn_6d61696e",
    ] {
        assert!(rust_body(&rendered, symbol).contains("enum DurBlock"));
    }
    for profile in ["debug", "speed", "size"] {
        let out = cli("run", Some(profile), &src);
        assert!(out.status.success(), "{out:?}");
        assert_eq!(out.stdout, b"42\n");
    }
    assert_eq!(
        cli("check-deterministic", None, &src).status.code(),
        Some(1)
    );

    fs::write(
        dir.0.join("helper.dur"),
        "module helper;pub void add(mut ref int x){*x=*x+1;}",
    )
    .unwrap();
    fs::write(
        &src,
        "module app scoped;import helper;int main(){mut int n=41;helper.add(mut ref n);return n;}",
    )
    .unwrap();
    let out = cli("run", None, &src);
    assert!(out.status.success(), "{out:?}");
    assert_eq!(out.stdout, b"42\n");

    for (source, reason) in [
        (
            "void f(){return 1;} int main(){return 42;}",
            "void procedure must return without a value",
        ),
        ("int main(){return;}", "type mismatch in return"),
        (
            "int f(){return 42;} int main(){f();return 0;}",
            "standalone procedure call",
        ),
        (
            "void f(){} int main(){auto value=f();return 0;}",
            "void cannot occupy",
        ),
    ] {
        fs::write(&src, source).unwrap();
        let out = cli("check-json", None, &src);
        assert_eq!(out.status.code(), Some(1), "{source}: {out:?}");
        assert!(
            String::from_utf8_lossy(&out.stdout).contains(reason),
            "{source}: {out:?}"
        );
    }
}

#[test]
fn verified_checked_casts_produce_exact_results_and_propagate_errors() {
    let dir = Temp::new();
    let src = dir.0.join("casts.dur");
    fs::write(&src, r#"
       Result<char,CastError> code(int n){
          auto point=cast<char>(n)?;
          return Result<char,CastError>::Ok(point);
       }
       int main(){
         match(code(0xd800)){Result::Err(e)=>{if(e!=CastError::OutOfRange){return -1;}},
                              Result::Ok(c)=>{return -2;}}
         match(cast<float64>(9223372036854775807)){Result::Err(e)=>{},
                                                   Result::Ok(n)=>{return -3;}}
         match(cast<float64>(9007199254740993)){Result::Err(e)=>{},
                                               Result::Ok(n)=>{return -4;}}
         match(cast<float64>(-9223372036854775808)){Result::Ok(n)=>{if(n!=-9223372036854775808.0){return -5;}},
                                                   Result::Err(e)=>{return -6;}}
         match(cast<int>(-42.99)){Result::Ok(n)=>{if(n!=-42){return -7;}},
                                  Result::Err(e)=>{return -8;}}
         match(cast<int>(9223372036854775808.0)){Result::Err(e)=>{},
                                               Result::Ok(n)=>{return -9;}}
         match(cast<bool>(2)){Result::Err(e)=>{},Result::Ok(b)=>{return -10;}}
         match(code(42)){Result::Ok(x)=>{return char_code_point(x);},Result::Err(e)=>{return -11;}}
       }
    "#).unwrap();
    let generated = cli("emit-rust", None, &src);
    assert!(generated.status.success(), "{generated:?}");
    let rendered = String::from_utf8_lossy(&generated.stdout);
    for symbol in ["dur_fn_636f6465", "dur_fn_6d61696e"] {
        assert!(rust_body(&rendered, symbol).contains("enum DurBlock"));
    }
    for profile in ["debug", "speed", "size"] {
        let out = cli("run", Some(profile), &src);
        assert!(out.status.success(), "{out:?}");
        assert_eq!(out.stdout, b"42\n");
    }
    assert_eq!(
        cli("check-deterministic", None, &src).status.code(),
        Some(1)
    );

    for (program, reason) in [
        (
            "int main(){auto bad=cast<char>(true);return 0;}",
            "unsupported checked cast from Bool to Char",
        ),
        (
            "int main(){auto bad=cast<Bytes>(42);return 0;}",
            "cast target must be int, uint64, float64, char or bool",
        ),
        (
            "int main(){return cast<int>(42.0);}",
            "expected Int, found Result",
        ),
    ] {
        fs::write(&src, program).unwrap();
        let out = cli("check-json", None, &src);
        assert_eq!(out.status.code(), Some(1), "{out:?}");
        assert!(
            String::from_utf8_lossy(&out.stdout).contains(reason),
            "{out:?}"
        );
    }
}

#[test]
fn never_calls_have_verified_terminators_and_preserve_budget_traps() {
    let dir = Temp::new();
    let src = dir.0.join("never.dur");
    let halt = "never halt(int input){loop{if(input==2){int trap=1/0;}}}";
    for (body, expected, reason) in [
        ("if(false){halt(0);}return 42;", Some("42"), ""),
        ("halt(2);", None, "division by zero"),
        ("halt(0);", None, "statement and loop budget exhausted"),
    ] {
        fs::write(&src, format!("{halt} int main(){{{body}}}")).unwrap();
        let generated = cli("emit-rust", None, &src);
        assert!(generated.status.success(), "{generated:?}");
        let rendered = String::from_utf8_lossy(&generated.stdout);
        assert!(rust_body(&rendered, "dur_fn_6d61696e").contains("enum DurBlock"));
        let run = cli("run", Some("speed"), &src);
        if let Some(value) = expected {
            assert!(run.status.success(), "{run:?}");
            assert_eq!(String::from_utf8_lossy(&run.stdout).trim_end(), value);
        } else {
            assert_eq!(run.status.code(), Some(1), "{run:?}");
            assert!(run.stdout.is_empty());
            assert!(
                String::from_utf8_lossy(&run.stderr).contains(reason),
                "{run:?}"
            );
        }
    }
    for (source, reason) in [
        (
            "never f(){return;} int main(){return 42;}",
            "never procedure cannot use return",
        ),
        (
            "never f(){} int main(){return 42;}",
            "not all paths provably return",
        ),
        (
            "never f(){loop{}} int main(){auto local=f();return 0;}",
            "never cannot occupy",
        ),
    ] {
        fs::write(&src, source).unwrap();
        let result = cli("check-json", None, &src);
        assert_eq!(result.status.code(), Some(1), "{source}: {result:?}");
        assert!(
            String::from_utf8_lossy(&result.stdout).contains(reason),
            "{result:?}"
        );
    }
}

#[test]
fn compound_bit_assignment_agrees_with_ordinary_fallback_and_profile_checks() {
    let dir = Temp::new();
    let main = dir.0.join("main.dur");
    let fallback = dir.0.join("fallback.dur");
    let bad = dir.0.join("bad.dur");
    let decl = "struct Leaf{int n; int[1] values;}";
    for (tail, expected, trap) in [
        (
            "mut Leaf a=Leaf{n:84,values:[46]};a.n>>=1;a.values[0]&=a.n;return a.values[0];",
            Some(42),
            "",
        ),
        (
            "mut Leaf a=Leaf{n:0,values:[1]};a.values[1]<<=1/0;return 0;",
            None,
            "index out of bounds",
        ),
        ("mut int n=1;n<<=63;return n;", None, "left shift overflow"),
    ] {
        fs::write(&main, format!("{decl} int main(){{{tail}}}")).unwrap();
        fs::write(&fallback,format!("{decl} struct Guard{{bool ok;Option<Option<int>> ast_only;}} int main(){{if((Guard{{ok:true,ast_only:Option<Option<int>>::None}}).ok){{{tail}}}return 0;}}")).unwrap();
        let ir = cli("run", Some("speed"), &main);
        let ast = cli("run", Some("speed"), &fallback);
        assert_eq!(ir.status, ast.status, "{ir:?} {ast:?}");
        assert_eq!(ir.stdout, ast.stdout);
        assert_eq!(ir.stderr, ast.stderr);
        if let Some(value) = expected {
            assert!(ir.status.success(), "{ir:?}");
            assert_eq!(ir.stdout, format!("{value}\n").as_bytes());
        } else {
            assert_eq!(ir.status.code(), Some(1), "{ir:?}");
            assert!(String::from_utf8_lossy(&ir.stderr).contains(trap), "{ir:?}");
        }
    }
    for (body, diagnostic) in [
        (
            "mut float64 n=1.0; n|=2.0; return 0;",
            "compound assignment",
        ),
        (
            "mut bool n=true; n&=false; return 0;",
            "compound assignment",
        ),
        ("int n=1; n^=2; return n;", "immutable binding"),
        ("mut int n=1; n >>= true; return n;", "assignment to n"),
    ] {
        fs::write(&bad, format!("int main(){{{body}}}")).unwrap();
        let result = cli("check", None, &bad);
        assert!(!result.status.success(), "{result:?}");
        assert!(
            String::from_utf8_lossy(&result.stderr).contains(diagnostic),
            "{result:?}"
        );
    }
}

#[test]
fn unsigned_width_preserves_maximum_checked_casts_and_native_parity() {
    let dir = Temp::new();
    let main = dir.0.join("unsigned.dur");
    let fallback = dir.0.join("fallback.dur");
    let prefix = r#"
        uint64 u(int a) {
            match(cast<uint64>(a)){
                Result::Ok(value) => {return value;},
                Result::Err(e) => {return u(0);}
            }
        }
        int i(uint a) {
            match(cast<int>(a)){
                Result::Ok(value) => {return value;},
                Result::Err(e) => {return -1;}
            }
        }
        struct Inner{uint64 value;}
    "#;
    for (tail, expected, trap) in [
        ("uint64 max=~u(0);mut Inner r=Inner{value:u(5)};r.value<<=u(3);r.value|=u(2); if(i(max)!=-1||i(max>>u(63))!=1){ return 0; }return i(r.value);", Some(42), ""),
        ("uint64 x=~u(0);return i(x+u(1));", None, "addition overflow"),
        ("return i(u(0)-u(1));", None, "subtraction overflow"),
        ("return i(u(4)/u(0));", None, "division by zero"),
        ("return i(u(0)<<u(64));", None, "shift count out of range"),
        ("return i((~u(0))<<u(1));", None, "left shift overflow"),
        ("match(cast<uint64>(-1)){Result::Ok(v)=>{return i(v);},Result::Err(e)=>{if(e==CastError::OutOfRange){return 42;}return 0;}}", Some(42), ""),
        ("mut uint64[2] x=[u(1),u(5)];x[1]<<=u(3);x[1]|=u(2);return i(x[1]);", Some(42), ""),
    ] {
        fs::write(&main,format!("{prefix}int main(){{{tail}}}")).unwrap();
        fs::write(&fallback,format!("{prefix}struct Guard{{bool ok;Option<Option<int>> ast_only;}} int main(){{if((Guard{{ok:true,ast_only:Option<Option<int>>::None}}).ok){{{tail}}}return 0;}}")).unwrap();
        let ir=cli("run",Some("speed"),&main);
        let ast=cli("run",Some("speed"),&fallback);
        assert_eq!(ir.status,ast.status,"{ir:?} {ast:?}");
        assert_eq!(ir.stdout,ast.stdout);
        assert_eq!(ir.stderr,ast.stderr);
        if let Some(value) = expected {
            assert!(ir.status.success(),"{ir:?}");
            assert_eq!(ir.stdout,format!("{value}\n").as_bytes());
        } else {
            assert_eq!(ir.status.code(),Some(1),"{ir:?}");
            assert!(String::from_utf8_lossy(&ir.stderr).contains(trap),"{ir:?}");
        }
    }
    let rendered = cli("emit-rust", None, &main);
    assert!(rendered.status.success(),"{rendered:?}");
    assert!(rust_body(&String::from_utf8(rendered.stdout).unwrap(), "dur_fn_6d61696e").contains("enum DurBlock"));
    let rejected = cli("check-deterministic", None, &main);
    assert!(!rejected.status.success(), "{rejected:?}");
    for (statement, expected) in [
        ("uint64 value=u(1);return i(value+1);","binary operator right operand"),
        ("return i(-u(1));","unary minus requires a signed number"),
        ("return i(u(1)>>1);","binary operator right operand"),
        ("uint64 value=u(1);return value;","return"),
    ] {
        fs::write(&main,format!("{prefix}int main(){{{statement}}}")).unwrap();
        let out=cli("check",None,&main);
        assert!(!out.status.success(),"{out:?}");
        assert!(String::from_utf8_lossy(&out.stderr).contains(expected),"{out:?}");
    }
}

#[test]
fn contextual_uint_literals_preserve_full_width_and_reject_bad_contexts() {
    let dir = Temp::new();
    let main = dir.0.join("uint_literals.dur");
    let source = r#"
        uint max() { return ((0xffff_ffff_ffff_ffff)); }
        uint[3] edges() { return [0, (0x8000000000000000), max()]; }
        int main() {
            uint low=0;
            uint64 limit=18_446_744_073_709_551_615;
            uint64[3] local=[(0),0b1, limit];
            uint64[3] received=edges();
            if (received[0]!=low || received[2]!=limit || local[2]!=max()) {return 1;}
            match(cast<int>(received[1])){
                Result::Ok(v)=>{return 2;}, Result::Err(e)=>{return 42;}
            }
        }
    "#;
    fs::write(&main,source).unwrap();
    let actual=cli("run",Some("speed"),&main);
    assert!(actual.status.success(),"{actual:?}");
    assert_eq!(actual.stdout,b"42\n");
    let code=cli("emit-rust",None,&main);
    assert!(code.status.success(),"{code:?}");
    let rendered=String::from_utf8(code.stdout).unwrap();
    assert!(rendered.contains("18446744073709551615u64"));
    assert!(rust_body(&rendered,"dur_fn_6d6178").contains("enum DurBlock"));

    fs::write(&main, "int main(){uint64 v=20+22;match(cast<int>(v)){Result::Ok(n)=>{return n;},Result::Err(_)=>{return 0;}}}").unwrap();
    let contextual=cli("run",Some("speed"),&main);
    assert!(contextual.status.success(),"{contextual:?}");
    assert_eq!(contextual.stdout,b"42\n");

    for (source,expected) in [
        ("int main(){uint64 v=18446744073709551616;return 0;}","integer literal out of uint64 range"),
        ("uint64 value(){return ((18446744073709551616));} int main(){return 0;}","integer literal out of uint64 range"),
        ("int main(){uint64[1] v=[18446744073709551616];return 0;}","integer literal out of uint64 range"),
        ("int main(){int v=18446744073709551615;return 0;}","integer literal out of int64 range"),
        ("int main(){auto v=9223372036854775808;return 0;}","integer literal out of int64 range"),
        ("int main(){uint64 v=-1;return 0;}","integer literal out of uint64 range"),
        ("int main(){int n=1;uint64 v=n+2;return 0;}","binary operator right operand"),
        ("int main(){uint64 v=1;v=2;return 0;}","immutable binding"),
    ] {
        fs::write(&main,source).unwrap();
        let rejected=cli("check",None,&main);
        assert!(!rejected.status.success(),"{rejected:?} {source}");
        assert!(String::from_utf8_lossy(&rejected.stderr).contains(expected),"{rejected:?} {source}");
    }
}

#[test]
fn grouping_preserves_standalone_procedure_calls_but_not_value_discard() {
    let dir = Temp::new();
    let src = dir.0.join("main.dur");
    fs::write(
        dir.0.join("helper.dur"),
        "module helper;pub void add(mut ref int x){*x=*x+1;}",
    ).unwrap();
    fs::write(
        &src,
        "module app scoped;import helper;int main(){mut int x=41;((helper.add(mut ref x)));return x;}",
    ).unwrap();
    let out = cli("run", None, &src);
    assert!(out.status.success(), "{out:?}");
    assert_eq!(out.stdout, b"42\n");

    for (body, reason) in [
        ("((value()));", "standalone procedure call"),
        ("(value() + 1);", "expected standalone function call"),
        ("(1,2);", "expected standalone function call"),
        ("(touch(42));", "argument"),
    ] {
        fs::write(&src, format!(
            "int value(){{return 42;}} void touch(bool b){{}} int main(){{{body}return 0;}}"
        )).unwrap();
        let bad = cli("check-json", None, &src);
        assert_eq!(bad.status.code(), Some(1), "{body}: {bad:?}");
        assert!(String::from_utf8_lossy(&bad.stdout).contains(reason), "{body}: {bad:?}");
    }
}
