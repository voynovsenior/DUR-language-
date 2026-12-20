#![forbid(unsafe_code)]

// Option<Option<int>> guards deliberately use a shape outside shallow
// verified sums, and do not add statement/runtime charges.

use std::{
    fs,
    path::{Path, PathBuf},
    process::{Command, Output},
    sync::atomic::{AtomicU64, Ordering},
};

static NEXT: AtomicU64 = AtomicU64::new(0);

struct Fixture(PathBuf);
impl Fixture {
    fn new() -> Self {
        loop {
            let path = std::env::temp_dir().join(format!(
                "dur-fixed-array-proof-{}-{}",
                std::process::id(),
                NEXT.fetch_add(1, Ordering::Relaxed)
            ));
            match fs::create_dir(&path) {
                Ok(()) => return Self(path),
                Err(e) if e.kind() == std::io::ErrorKind::AlreadyExists => (),
                Err(e) => panic!("create fixture: {e}"),
            }
        }
    }

    fn put(&self, name: &str, body: &str) {
        fs::write(self.0.join(name), body).unwrap();
    }

    fn cli(&self, args: &[&str], no_toolchain: bool) -> Output {
        let mut command = Command::new(env!("CARGO_BIN_EXE_dur-next"));
        command.current_dir(&self.0).args(args);
        if no_toolchain {
            let missing = self.0.join("no-toolchain");
            command
                .env("PATH", &missing)
                .env("CARGO", missing.join("cargo"))
                .env("RUSTC", missing.join("rustc"));
        }
        command.output().unwrap()
    }

    fn rust(&self, name: &str) -> String {
        let out = self.cli(&["emit-rust", name], true);
        assert!(out.status.success(), "{out:?}");
        assert!(out.stderr.is_empty(), "{out:?}");
        String::from_utf8(out.stdout).unwrap()
    }
}
impl Drop for Fixture {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

fn projects(rust: &str, function: &str) -> bool {
    let encoded = function
        .bytes()
        .map(|byte| format!("{byte:02x}"))
        .collect::<String>();
    let marker = format!("fn dur_fn_{encoded}(");
    let (_, after) = rust
        .split_once(&marker)
        .unwrap_or_else(|| panic!("missing marker {marker}"));
    let (body, _) = after.split_once("\n}\n").unwrap();
    body.contains("enum DurBlock")
}

#[test]
fn arrays_are_denied_by_deterministic_entry_points_even_without_a_toolchain() {
    let d = Fixture::new();
    d.put(
        "dur.project",
        "name=fixed_array_probe\nversion=1.0.0\nentry=main.dur\n",
    );
    let binary = if cfg!(windows) {
        "result.exe"
    } else {
        "result"
    };
    for (source, reason) in [
        (
            "int unused(int[1] a){return a[0];} int main(){return 42;}",
            "unused: parameter type must use int or bool, found Array(Int, 1)",
        ),
        (
            "int[1] unused(){return [42];} int main(){return 42;}",
            "unused: return type must use int or bool, found Array(Int, 1)",
        ),
        (
            "int main(){if(false){int[1] a=[42];return a[0];}return 42;}",
            "main: binding type must use int or bool, found Array(Int, 1)",
        ),
        (
            "int main(){return [42][0];}",
            "main: unsupported expression; only int and bool values are allowed",
        ),
    ] {
        d.put("main.dur", source);
        let ordinary = d.cli(&["check-json", "main.dur"], true);
        assert!(ordinary.status.success(), "{ordinary:?}");
        assert_eq!(ordinary.stdout, b"{\"ok\":true,\"diagnostic\":null}\n");
        assert!(ordinary.stderr.is_empty(), "{ordinary:?}");
        for args in [
            vec!["check-deterministic", "main.dur"],
            vec!["emit-rust-deterministic", "main.dur"],
            vec!["build-deterministic", "main.dur", binary],
            vec!["package", "check-deterministic", "."],
            vec!["package", "build-deterministic", ".", binary],
        ] {
            let out = d.cli(&args, true);
            assert_eq!(out.status.code(), Some(1), "{args:?}: {out:?}");
            assert!(out.stdout.is_empty(), "{args:?}: {out:?}");
            let diagnostic = format!("DUR Next: deterministic profile: {reason}\n");
            assert_eq!(out.stderr, diagnostic.as_bytes(), "{args:?}");
            assert!(!d.0.join(Path::new(binary)).exists(), "{args:?}");
        }
    }
}

fn equivalent(d: &Fixture, profile: &str, code: i32, stdout: &[u8], trap: Option<&str>) {
    let ir = d.cli(&["run", "--profile", profile, "main.dur"], false);
    let ast = d.cli(&["run", "--profile", profile, "reference.dur"], false);
    assert_eq!(ir.status.code(), Some(code), "{ir:?}");
    assert_eq!(ir.status, ast.status, "{ir:?} / {ast:?}");
    assert_eq!(ir.stdout, stdout, "{ir:?}");
    assert_eq!(ir.stdout, ast.stdout, "{ir:?} / {ast:?}");
    assert_eq!(ir.stderr, ast.stderr, "{ir:?} / {ast:?}");
    if let Some(trap) = trap {
        assert_eq!(
            String::from_utf8_lossy(&ir.stderr).lines().next(),
            Some(trap)
        );
    } else {
        assert!(ir.stderr.is_empty(), "{ir:?}");
    }
}

#[test]
fn array_values_and_first_traps_match_checked_ast_across_profiles() {
    let d = Fixture::new();
    for (expression, trap) in [
        ("[20,22][0] + [20,22][1]", None),
        (
            "[1 / 0, 0][9223372036854775807 + 1]",
            Some("DUR: arithmetic trap: division by zero"),
        ),
        (
            "[42, 1 / 0][0]",
            Some("DUR: arithmetic trap: division by zero"),
        ),
        (
            "[1, 0][9223372036854775807 + 1]",
            Some("DUR: arithmetic trap: addition overflow"),
        ),
        (
            "[1, 0][-1]",
            Some("DUR: execution trap: index out of bounds"),
        ),
        (
            "[1, 0][2]",
            Some("DUR: execution trap: index out of bounds"),
        ),
    ] {
        // Preserve the same conditional statement/ticks while supplying an
        // ordinary record expression that cannot enter the array IR renderer.
        d.put(
            "main.dur",
            &format!("int main(){{if(true){{return {expression};}}return 0;}}"),
        );
        d.put(
            "reference.dur",
            &format!(
                "struct Guard{{bool ok; Option<Option<int>> ast_only;}} int main(){{if((Guard{{ok:true, ast_only:Option<Option<int>>::None}}).ok){{return {expression};}}return 0;}}"
            ),
        );
        assert!(projects(&d.rust("main.dur"), "main"));
        assert!(!projects(&d.rust("reference.dur"), "main"));
        for profile in ["debug", "speed", "size"] {
            equivalent(
                &d,
                profile,
                i32::from(trap.is_some()),
                if trap.is_some() { b"" } else { b"42\n" },
                trap,
            );
        }
    }
}

#[test]
fn array_values_do_not_change_the_statement_fuel_boundary() {
    let d = Fixture::new();
    for (tail, code, stdout, trap) in [
        ("{return [n][0];}", 0, &b"499997\n"[..], None),
        (
            "{{return [n][0];}}",
            1,
            &b""[..],
            Some("DUR: execution limit: statement and loop budget exhausted"),
        ),
    ] {
        let source = format!("int main(){{mut int n=0;while(n<499997){{n+=1;}}{tail}}}");
        d.put("main.dur", &source);
        d.put(
            "reference.dur",
            &format!(
                "struct Guard{{bool ok; Option<Option<int>> ast_only;}} {}",
                source.replace(
                    "n<499997",
                    "(Guard{ok:true, ast_only:Option<Option<int>>::None}).ok && n<499997"
                ),
            ),
        );
        assert!(projects(&d.rust("main.dur"), "main"));
        assert!(!projects(&d.rust("reference.dur"), "main"));
        equivalent(&d, "speed", code, stdout, trap);
    }
}

fn terms(value: &str, n: usize) -> String {
    std::iter::repeat_n(value, n).collect::<Vec<_>>().join("+")
}

#[test]
fn projection_budget_accounts_for_literals_calls_and_branch_stack_values() {
    let d = Fixture::new();
    let array = format!(
        "[{}]",
        std::iter::repeat_n("1", 64).collect::<Vec<_>>().join(",")
    );
    let literal = format!("{array}[0]");
    let source = format!(
        "int[64] input(){{return {array};}}
         int pick(int[64] x,bool yes){{if(yes){{return x[0];}}return 0;}}
         int literal_exact(){{return {};}}
         int literal_fallback(){{return {};}}
         int call_exact(){{return {};}}
         int call_fallback(){{return {};}}
         int stack_exact(int[64] a){{return pick(a,true||false)+{};}}
         int stack_fallback(int[64] a){{return pick(a,true||false)+{};}}
         int modified(){{mut int[1] a=[0];a[0]=1;return a[0];}}
         int main(){{return literal_exact()+literal_fallback()+call_exact()+call_fallback()
             +stack_exact(input())+stack_fallback(input())+modified();}}",
        terms(&literal, 8),
        terms(&literal, 9),
        terms("input()[0]", 8),
        terms("input()[0]", 9),
        terms("a[0]", 3),
        terms("a[0]", 4),
    );
    d.put("main.dur", &source);
    let generated = d.rust("main.dur");
    // Literal/result only: 8 * 64. Stack: parameter, argument read,
    // RHS entry, skipped entry, join entry, and 3 additional reads: 8 * 64.
    for name in [
        "literal_exact",
        "call_exact",
        "stack_exact",
        "input",
        "pick",
        "modified",
        "main",
    ] {
        assert!(projects(&generated, name), "{name}");
    }
    for name in ["literal_fallback", "call_fallback", "stack_fallback"] {
        assert!(!projects(&generated, name), "{name}");
    }
    let planned = d.cli(&["plan-native-json", "main.dur"], true);
    assert!(planned.status.success(), "{planned:?}");
    assert!(planned.stderr.is_empty(), "{planned:?}");
    let report = String::from_utf8(planned.stdout).unwrap();
    for (name, lowering, reason) in [
        ("literal_exact", "verified-ir", "null"),
        (
            "literal_fallback",
            "checked-ast",
            "\"aggregate-projection-limit\"",
        ),
        ("call_exact", "verified-ir", "null"),
        (
            "call_fallback",
            "checked-ast",
            "\"aggregate-projection-limit\"",
        ),
        ("stack_exact", "verified-ir", "null"),
        (
            "stack_fallback",
            "checked-ast",
            "\"aggregate-projection-limit\"",
        ),
    ] {
        let expected = format!(r#"{{"name":"{name}","lowering":"{lowering}","reason":{reason}}}"#);
        assert!(report.contains(&expected), "{expected} in {report}");
    }
    for profile in ["debug", "speed", "size"] {
        let out = d.cli(&["run", "--profile", profile, "main.dur"], false);
        assert!(out.status.success(), "{out:?}");
        assert_eq!(out.stdout, b"44\n", "{out:?}");
        assert!(out.stderr.is_empty(), "{out:?}");
    }
}

#[test]
fn projected_array_mutation_agrees_with_ast_for_values_and_bounds_priority() {
    let d = Fixture::new();
    let declaration = "struct Outer{Inner child;} struct Inner{int[2] values;}";
    let initial = "mut Outer r=Outer{child:Inner{values:[20,22]}}; Outer saved=r;";
    for (mutation, code, stdout, trap) in [
        (
            "r.child.values[0]+=r.child.values[1];",
            0,
            &b"42
"[..],
            None,
        ),
        (
            "r.child.values[-1]=1/0;",
            1,
            &b""[..],
            Some("DUR: execution trap: index out of bounds"),
        ),
        (
            "r.child.values[2]+=1/0;",
            1,
            &b""[..],
            Some("DUR: execution trap: index out of bounds"),
        ),
    ] {
        let tail = format!("{initial}{mutation} if (saved.child.values[0]==20) {{return r.child.values[0];}} return 0;");
        d.put("main.dur", &format!("{declaration} int main(){{{tail}}}"));
        d.put("reference.dur", &format!(
            "{declaration} struct Guard{{bool ok;Option<Option<int>> ast_only;}} int main(){{if((Guard{{ok:true,ast_only:Option<Option<int>>::None}}).ok){{{tail}}}return 0;}}"
        ));
        assert!(projects(&d.rust("main.dur"), "main"));
        assert!(!projects(&d.rust("reference.dur"), "main"));
        for profile in ["debug", "speed", "size"] {
            equivalent(&d, profile, code, stdout, trap);
        }
    }
}

#[test]
fn recoverable_array_lookup_uses_verified_options_and_preserves_operand_order() {
    let dir = Fixture::new();
    dir.put("scalar.dur", "Option<int> pick(int index){auto data=[0,41]; int found=array_get(data,index)?;return Option<int>::Some(found+1);}
                           int main(){match(pick(-1)){Option::Some(x)=>{return -1;},Option::None=>{}}
                           match(array_get([0,41],9223372036854775807)){Option::Some(x)=>{return -2;},Option::None=>{}}
                           match(pick(1)){Option::Some(x)=>{return x;},Option::None=>{return -3;}}}");
    let rendered = dir.rust("scalar.dur");
    assert!(projects(&rendered, "pick"));
    assert!(projects(&rendered, "main"));
    for profile in ["debug", "speed", "size"] {
        let out = dir.cli(&["run", "--profile", profile, "scalar.dur"], false);
        assert!(out.status.success(), "{out:?}");
        assert_eq!(out.stdout, b"42\n");
    }
    let rejected = dir.cli(&["check-deterministic", "scalar.dur"], true);
    assert_eq!(rejected.status.code(), Some(1));

    dir.put("effects.dur", "int[2] sample(mut ref int trace){*trace=*trace*10+1;return [0,42];}
                           int position(mut ref int trace){*trace=*trace*10+2;return 1;}
                           int main(){mut int trace=0; auto value=array_get(sample(mut ref trace),position(mut ref trace));
                             if(trace!=12){return -1;}
                             match(value){Option::Some(x)=>{return x;},Option::None=>{return -2;}}}");
    let out = dir.cli(&["run", "effects.dur"], false);
    assert!(out.status.success(), "{out:?}");
    assert_eq!(out.stdout, b"42\n");
}

#[test]
fn character_scalars_remain_distinct_and_round_trip_through_verified_sums() {
    let dir = Fixture::new();
    dir.put(
        "chars.dur",
        r#"
          char choose(bool flag){if(flag){return '🙂';}return '\u{10ffff}';}
          int main(){
             auto input=[choose(true),'\u{E9}','\0','\'', '\"', '\\'];
             if (input[0] != '\u{1f642}' || input[2] != '\u{0}' ||
                 input[3] != '\u{27}' || input[4] != '\u{22}' || input[5] != '\u{5c}'){return -1;}
             if (char_code_point(choose(false)) != 1114111){return -2;}
             match(array_get(input,1)){Option::Some(x)=>{return char_code_point(x)-191;},
                                       Option::None=>{return -3;}}
          }
    "#,
    );
    let rendered = dir.rust("chars.dur");
    assert!(projects(&rendered, "choose"));
    assert!(projects(&rendered, "main"));
    for profile in ["debug", "speed", "size"] {
        let out = dir.cli(&["run", "--profile", profile, "chars.dur"], false);
        assert!(out.status.success(), "{out:?}");
        assert_eq!(out.stdout, b"42\n");
    }
    assert_eq!(
        dir.cli(&["check-deterministic", "chars.dur"], true)
            .status
            .code(),
        Some(1)
    );

    for (fragment, reason) in [
        ("''", "character literal needs one scalar"),
        ("'ab'", "expected closing quote after one Unicode scalar"),
        ("'é'", "expected closing quote after one Unicode scalar"),
        (r"'\u{d800}'", "Unicode escape is not a scalar value"),
        (r"'\u{110000}'", "Unicode escape is not a scalar value"),
    ] {
        dir.put(
            "bad.dur",
            &format!("int main(){{return char_code_point({fragment});}}"),
        );
        let out = dir.cli(&["check-json", "bad.dur"], true);
        assert_eq!(out.status.code(), Some(1), "{out:?}");
        assert!(
            String::from_utf8_lossy(&out.stdout).contains(reason),
            "{out:?}"
        );
    }
}

#[test]
fn every_ordinary_fixed_array_item_preserves_exact_values_in_both_renderers() {
    let d = Fixture::new();
    let mut verified = String::new();
    let mut fallback = String::from("struct Guard{bool ok;Option<Option<int>> ast_only;}");
    let test_values = [
        ("int", "-9223372036854775808", "9223372036854775807"),
        ("int8", "-128", "127"),
        ("int16", "-32768", "32767"),
        ("int32", "-2147483648", "2147483647"),
        (
            "int128",
            "-170141183460469231731687303715884105728",
            "170141183460469231731687303715884105727",
        ),
        ("uint8", "0", "255"),
        ("uint16", "0", "65535"),
        ("uint32", "0", "4294967295"),
        ("uint64", "0", "18446744073709551615"),
        ("uint128", "0", "340282366920938463463374607431768211455"),
        (
            "uint256",
            "0",
            "115792089237316195423570985008687907853269984665640564039457584007913129639935",
        ),
        ("float32", "-1.5", "2.5"),
        ("float64", "-1.5", "2.5"),
        ("bool", "true", "false"),
        ("char", "'x'", "'я'"),
    ];
    let mut names = Vec::new();
    for (item, first, last) in test_values {
        let name = format!("probe_{item}");
        names.push(name.clone());
        let body = format!(
            "{item} first={first};{item} last={last};mut {item}[2] a=[first,last];{item}[2] saved=a;\
            a[0]=last;\
            match(array_get(a,0)){{Option::None=>{{return 0;}},Option::Some(x)=>{{\
                if(x!=last || saved[0]!=first || a[1]!=last){{return 0;}}\
            }}}}\
            match(array_get(saved,-1)){{Option::Some(_) =>{{return 0;}},Option::None=>{{return 1;}}}}"
        );
        verified.push_str(&format!("int {name}(){{if(true){{{body}}}return 0;}}"));
        fallback.push_str(&format!(
            "int {name}(){{if((Guard{{ok:true,ast_only:Option<Option<int>>::None}}).ok){{{body}}}return 0;}}"
        ));
    }
    let trailer = format!(
        "int main(){{return {};}}",
        names
            .iter()
            .map(|name| format!("{name}()"))
            .collect::<Vec<_>>()
            .join("+")
    );
    verified.push_str(&trailer);
    fallback.push_str(&trailer);
    d.put("main.dur", &verified);
    d.put("reference.dur", &fallback);
    let ir = d.rust("main.dur");
    let ast = d.rust("reference.dur");
    for name in &names {
        assert!(projects(&ir, name), "{name} did not select verified IR");
        assert!(!projects(&ast, name), "{name} did not force checked AST");
    }
    for profile in ["debug", "speed", "size"] {
        // Both independently emitted binaries run; only their pinned build
        // dependencies are shared within the compiler's private batch.
        let out = d.cli(
            &[
                "run-batch",
                "--profile",
                profile,
                "main.dur",
                "reference.dur",
            ],
            false,
        );
        assert!(out.status.success(), "{profile}: {out:?}");
        assert_eq!(out.stdout, b"15\n15\n", "{profile}: {out:?}");
        assert!(out.stderr.is_empty(), "{profile}: {out:?}");
    }
}

#[test]
fn indexed_mutation_permission_belongs_to_the_declared_array_not_its_type() {
    let d = Fixture::new();
    let source = "int main(){int[1] fixed=[2];mut int[1] edit=[39];edit[0]=40;edit[0]+=fixed[0];return edit[0];}";
    d.put("main.dur", source);
    assert!(projects(&d.rust("main.dur"), "main"));
    let native = d.cli(&["run", "main.dur"], false);
    assert!(native.status.success(), "{native:?}");
    assert_eq!(native.stdout, b"42\n");
    for illegal in ["fixed[0]=40", "fixed[0]+=40"] {
        d.put("main.dur", &source.replace("edit[0]=40", illegal));
        for operation in ["check", "emit-rust"] {
            let out = d.cli(&[operation, "main.dur"], true);
            assert!(!out.status.success(), "{operation}: {out:?}");
            assert!(
                String::from_utf8_lossy(&out.stderr)
                    .contains("assignment to immutable binding: fixed"),
                "{out:?}"
            );
        }
    }
}
