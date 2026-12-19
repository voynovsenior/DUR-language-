#![forbid(unsafe_code)]

use std::{
    fmt::Write,
    fs,
    path::PathBuf,
    process::{Command, Output},
    sync::atomic::{AtomicU64, Ordering},
};

static NEXT: AtomicU64 = AtomicU64::new(0);
const PROFILES: [&str; 3] = ["debug", "speed", "size"];
const LIMIT: &[u8] = b"DUR: execution limit: statement and loop budget exhausted\n";

struct Fixture(PathBuf);
impl Fixture {
    fn new() -> Self {
        loop {
            let path = std::env::temp_dir().join(format!(
                "dur-shallow-sum-{}-{}",
                std::process::id(),
                NEXT.fetch_add(1, Ordering::Relaxed)
            ));
            match fs::create_dir(&path) {
                Ok(()) => return Self(path),
                Err(e) if e.kind() == std::io::ErrorKind::AlreadyExists => (),
                Err(e) => panic!("test directory: {e}"),
            }
        }
    }

    fn put(&self, name: &str, body: &str) {
        fs::write(self.0.join(name), body).unwrap();
    }

    fn cli(&self, arguments: &[&str], no_toolchain: bool) -> Output {
        let mut command = Command::new(env!("CARGO_BIN_EXE_dur-next"));
        command.current_dir(&self.0).args(arguments);
        if no_toolchain {
            let missing = self.0.join("no-toolchain");
            command
                .env("PATH", &missing)
                .env("CARGO", missing.join("cargo"))
                .env("RUSTC", missing.join("rustc"));
        }
        command.output().unwrap()
    }

    fn inspect(&self, file: &str) -> String {
        let out = self.cli(&["emit-rust", file], true);
        assert!(
            out.status.success() && out.stderr.is_empty(),
            "{file}: {out:?}"
        );
        String::from_utf8(out.stdout).unwrap()
    }

    fn execute(&self, file: &str, expected_stdout: &[u8], expected_stderr: &[u8]) {
        for profile in PROFILES {
            let bin = format!("{file}-{profile}.exe");
            let build = self.cli(&["build", "--profile", profile, file, &bin], false);
            assert!(build.status.success(), "{file} {profile}: {build:?}");
            let run = Command::new(self.0.join(bin)).output().unwrap();
            assert_eq!(
                run.status.code(),
                Some(i32::from(!expected_stderr.is_empty())),
                "{file} {profile}: {run:?}"
            );
            assert_eq!(run.stdout, expected_stdout, "{file} {profile}: {run:?}");
            assert_eq!(run.stderr, expected_stderr, "{file} {profile}: {run:?}");
        }
    }
}
impl Drop for Fixture {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

fn projects(source: &str, function: &str) -> bool {
    let encoded = function
        .bytes()
        .map(|byte| format!("{byte:02x}"))
        .collect::<String>();
    let marker = format!("fn dur_fn_{encoded}(");
    let (_, after) = source
        .split_once(&marker)
        .unwrap_or_else(|| panic!("{marker}"));
    let (body, _) = after.split_once("\n}\n").unwrap();
    body.contains("enum DurBlock")
}

#[test]
fn every_shallow_shape_and_tag_uses_verified_ir_and_agrees_with_checked_ast() {
    let d = Fixture::new();
    let atoms = [
        ("int", "-9223372036854775808"),
        ("bool", "false"),
        ("float64", "5e-324"),
    ];
    let mut code = String::new();
    let mut verify = Vec::new();
    let mut caller = String::from("int main(){ /* backend */");
    for (i, (kind, literal)) in atoms.iter().enumerate() {
        let option = format!("option_{i}");
        writeln!(
            &mut code,
            "int {option}(Option<{kind}> s){{ /* backend */
              match(s){{Option::None=>{{return 1;}},Option::Some(x)=>{{if(x=={literal}){{return 2;}}return 0;}}}}
            }}"
        ).unwrap();
        write!(
            &mut caller,
            "if({option}(Option<{kind}>::None)!=1){{return 0;}}if({option}(Option<{kind}>::Some({literal}))!=2){{return 0;}}"
        )
        .unwrap();
        verify.push(option);
        for (j, (err_kind, err_literal)) in atoms.iter().enumerate() {
            let result = format!("result_{i}_{j}");
            writeln!(
                &mut code,
                "int {result}(Result<{kind},{err_kind}> s){{ /* backend */
                  match(s){{
                    Result::Err(e)=>{{if(e=={err_literal}){{return 1;}}return 0;}},
                    Result::Ok(e)=>{{if(e=={literal}){{return 2;}}return 0;}},
                  }}
                }}"
            )
            .unwrap();
            write!(&mut caller,
                "if({result}(Result<{kind},{err_kind}>::Err({err_literal}))!=1){{return 0;}}if({result}(Result<{kind},{err_kind}>::Ok({literal}))!=2){{return 0;}}").unwrap();
            verify.push(result);
        }
    }
    // Observe both outcomes separately, including for a same-type pair:
    // accepting a tag swap cannot pass by producing the same total.
    verify.push("main".to_owned());
    code.push_str(&caller);
    code.push_str("return 42;}");
    for (file, renderer, backend) in [
        ("matrix-ir.dur", true, ""),
        (
            "matrix-ast.dur",
            false,
            "int marker=0;ref int fallback=ref marker;",
        ),
    ] {
        d.put(file, &code.replace("/* backend */", backend));
        let rendered = d.inspect(file);
        for function in &verify {
            assert_eq!(projects(&rendered, function), renderer, "{file} {function}");
        }
        d.execute(file, b"42\n", b"");
    }
}

#[test]
fn projected_sums_call_results_and_carried_operands_hit_512_and_fall_back_at_513() {
    let d = Fixture::new();
    let mut body = "mut int total=0;".to_owned();
    for _ in 0..100 {
        body.push_str("total+=get(e.tag);");
    }
    for _ in 0..50 {
        body.push_str("total+=get(build());");
    }
    body.push_str("return total+gate(e.tag,yes||false);");
    let program = format!(
        "struct Envelope{{Option<int> tag;}} struct One{{int cell;}}
         Option<int> build(){{int seed=1;ref int use_ast=ref seed;return Option<int>::Some(*use_ast);}}
         int get(Option<int> v){{match(v){{Option::Some(x)=>{{return x;}},Option::None=>{{return 0;}}}}}}
         int gate(Option<int> v,bool g){{if(g){{return get(v);}}return 0;}}
         int exact(Envelope e,bool yes){{{body}}}
         int fallback(Envelope e,bool yes,One extra){{{body}}}
         int main(){{Envelope e=Envelope{{tag:Option<int>::Some(1)}};if(exact(e,true)!=151){{return 0;}}if(fallback(e,false,One{{cell:0}})!=150){{return 0;}}return 42;}}"
    );
    d.put("main.dur", &program);
    let rendered = d.inspect("main.dur");
    // 2 parameter cells + 100 * (2 record read + 2 projection)
    // + 50 * 2 call results + (2 read + 2 projection + 3 * 2 carried
    // through the right, skipped and join blocks) = 512. The exact same
    // body with one extra One parameter consumes 513.
    for function in ["exact", "get", "gate", "main"] {
        assert!(projects(&rendered, function), "{function}");
    }
    for function in ["fallback", "build"] {
        assert!(!projects(&rendered, function), "{function}");
    }
    // Read exact and fallback independently: true gives 151, false 150.
    d.execute("main.dur", b"42\n", b"");
}

#[test]
fn scrutinee_and_payload_evaluate_once_within_exact_statement_fuel() {
    let d = Fixture::new();
    for (number, tail, expected, stderr) in [
        (0, "return n;", &b"499994\n"[..], &b""[..]),
        (1, "{return n;}", &b""[..], LIMIT),
    ] {
        for (forced, gate, condition) in [
            (false, "bool gate=seed;", "gate"),
            (true, "ref bool gate=ref seed;", "*gate"),
        ] {
            let file = format!("fuel-{number}-{forced}.dur");
            d.put(
                &file,
                &format!(
                    "int payload(int input){{return input;}}
                     Result<int,bool> source(int n){{return Result<int,bool>::Ok(payload(n));}}
                     int main(){{bool seed=true;{gate}mut int n=0;
                       while({condition} && n<499994){{n+=1;}}
                       match(source(n)){{Result::Err(e)=>{{return 0;}},Result::Ok(n)=>{{{tail}}},}}
                     }}"
                ),
            );
            let rendered = d.inspect(&file);
            assert_eq!(projects(&rendered, "main"), !forced);
            assert!(projects(&rendered, "source") && projects(&rendered, "payload"));
            // Entry + three bindings + while statement + 499,995 tests
            // + 499,994 increments + match + (entry + return) per call
            // + final return = 1,000,000. Repeating either call or charging
            // a dispatch/payload tick would lose the exact success case.
            d.execute(&file, expected, stderr);
        }
    }
}
