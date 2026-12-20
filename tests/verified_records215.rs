#![forbid(unsafe_code)]

use std::{
    fs,
    path::PathBuf,
    process::{Command, Output},
    sync::atomic::{AtomicU64, Ordering},
};

static NEXT: AtomicU64 = AtomicU64::new(0);

struct Fixture(PathBuf);
impl Fixture {
    fn new() -> Self {
        loop {
            let folder = std::env::temp_dir().join(format!(
                "dur-verified-records-{}-{}",
                std::process::id(),
                NEXT.fetch_add(1, Ordering::Relaxed)
            ));
            match fs::create_dir(&folder) {
                Ok(()) => return Self(folder),
                Err(e) if e.kind() == std::io::ErrorKind::AlreadyExists => (),
                Err(e) => panic!("fixture directory: {e}"),
            }
        }
    }

    fn put(&self, filename: &str, body: &str) {
        fs::write(self.0.join(filename), body).unwrap();
    }

    fn cli(&self, arguments: &[&str], no_toolchain: bool) -> Output {
        let mut cmd = Command::new(env!("CARGO_BIN_EXE_dur-next"));
        cmd.current_dir(&self.0).args(arguments);
        if no_toolchain {
            let absent = self.0.join("no-toolchain");
            cmd.env("PATH", &absent)
                .env("CARGO", absent.join("cargo"))
                .env("RUSTC", absent.join("rustc"));
        }
        cmd.output().unwrap()
    }

    fn render(&self) -> String {
        let output = self.cli(&["emit-rust", "main.dur"], true);
        assert!(output.status.success(), "{output:?}");
        assert!(output.stderr.is_empty(), "{output:?}");
        String::from_utf8(output.stdout).unwrap()
    }

    fn native_42_in_all_profiles(&self) {
        for profile in ["debug", "speed", "size"] {
            let out = self.cli(&["run", "--profile", profile, "main.dur"], false);
            assert!(out.status.success(), "{profile}: {out:?}");
            assert_eq!(out.stdout, b"42\n", "{profile}: {out:?}");
            assert!(out.stderr.is_empty(), "{profile}: {out:?}");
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
        .unwrap_or_else(|| panic!("missing marker {marker}"));
    let (body, _) = after.split_once("\n}\n").unwrap();
    body.contains("enum DurBlock")
}

#[test]
fn nested_and_mixed_aggregate_sums_select_at_512_fall_back_at_513() {
    let d = Fixture::new();
    let fields = (0..32).map(|i| format!("int f{i};")).collect::<String>();
    let initializers = (0..32)
        .map(|i| format!("f{i}:1"))
        .collect::<Vec<_>>()
        .join(",");
    let array = std::iter::repeat_n("1", 32).collect::<Vec<_>>().join(",");
    let nested = std::iter::repeat_n("v.child.f0", 7)
        .collect::<Vec<_>>()
        .join("+");
    let mixed = std::iter::repeat_n("(v.f0 + items[0])", 7)
        .collect::<Vec<_>>()
        .join("+");
    let program = format!(
        "struct Outer{{ Leaf child; }}
        struct Leaf{{ {fields} }}
        struct One{{ int leaf; }}
        int child_exact(Outer v, Leaf unused) {{return {nested};}}
        int child_one_over(Outer v, Leaf unused, One one) {{return {nested};}}
        int mixed_exact(Leaf v, int[32] items) {{return {mixed};}}
        int mixed_one_over(Leaf v, int[32] items, One one) {{return {mixed};}}
        int main(){{
            Leaf unit=Leaf{{{initializers}}};
            Outer v=Outer{{child:unit}};
            One one=One{{leaf:0}};
            int[32] items=[{array}];
            return child_exact(v,unit)+child_one_over(v,unit,one)+
                mixed_exact(unit,items)+mixed_one_over(unit,items,one);
        }}"
    );
    d.put("main.dur", &program);
    let rendered = d.render();
    // Child: 64 parameter cells + 7 * (32 parent read + 32 child
    // projection). Mixed: 64 parameters + 7 * (32 record + 32 array read).
    // An additional one-cell record parameter changes each total to 513.
    assert!(projects(&rendered, "child_exact"));
    assert!(!projects(&rendered, "child_one_over"));
    assert!(projects(&rendered, "mixed_exact"));
    assert!(!projects(&rendered, "mixed_one_over"));
    let plan = d.cli(&["plan-native-json", "main.dur"], true);
    assert!(plan.status.success(), "{plan:?}");
    assert!(plan.stderr.is_empty(), "{plan:?}");
    let json = String::from_utf8(plan.stdout).unwrap();
    for family in ["child", "mixed"] {
        assert!(
            json.contains(&format!(
                r#"{{"name":"{family}_exact","lowering":"verified-ir","reason":null}}"#
            )),
            "{json}"
        );
        assert!(json.contains(&format!(
            r#"{{"name":"{family}_one_over","lowering":"checked-ast","reason":"aggregate-projection-limit"}}"#
        )), "{json}");
    }
    d.native_42_in_all_profiles();
}

#[test]
fn checked_ast_provider_returns_exact_nested_nominal_values_into_ir_consumers() {
    let d = Fixture::new();
    d.put(
        "main.dur",
        r#"
struct Outer { Inner item; }
struct Inner { int n; }
Outer from_ast(int input) {
    ref int hold=ref input;
    return Outer{item:Inner{n:*hold}};
}
int decode(Inner n, bool choose) {
    if(choose){return n.n;}
    return 0;
}
int main(){return decode(from_ast(42).item,true||false);}
"#,
    );
    let rendered = d.render();
    assert!(!projects(&rendered, "from_ast"));
    assert!(projects(&rendered, "decode"));
    assert!(projects(&rendered, "main"));
    d.native_42_in_all_profiles();
}

#[test]
fn checked_source_and_packages_do_not_extend_explicit_deterministic_support() {
    let d = Fixture::new();
    d.put(
        "dur.project",
        "name=verified_records\nversion=1.0.0\nentry=main.dur\n",
    );
    d.put(
        "main.dur",
        "struct Outer{Part inner;} struct Part{int n;} int main(){return Outer{inner:Part{n:42}}.inner.n;}",
    );
    let ordinary = d.cli(&["check-json", "main.dur"], true);
    assert!(ordinary.status.success(), "{ordinary:?}");
    assert_eq!(ordinary.stdout, b"{\"ok\":true,\"diagnostic\":null}\n");
    assert!(ordinary.stderr.is_empty(), "{ordinary:?}");
    let name = if cfg!(windows) { "proof.exe" } else { "proof" };
    for commands in [
        vec!["check-deterministic", "main.dur"],
        vec!["emit-rust-deterministic", "main.dur"],
        vec!["build-deterministic", "main.dur", name],
        vec!["package", "check-deterministic", "."],
        vec!["package", "build-deterministic", ".", name],
    ] {
        let actual = d.cli(&commands, true);
        assert_eq!(actual.status.code(), Some(1), "{commands:?}: {actual:?}");
        assert!(actual.stdout.is_empty(), "{commands:?}: {actual:?}");
        assert_eq!(
            actual.stderr,
            b"DUR Next: deterministic profile: struct declarations are not allowed\n",
            "{commands:?}: {actual:?}"
        );
        assert!(!d.0.join(name).exists(), "{commands:?}");
    }
}

fn force_ast(source: &str) -> String {
    // The sentinel is a scalar reference statement, not an ordinary
    // scalar/Copy-value shape that this suite is gradually admitting.
    source.replace("/* backend */", "int guard=1; ref int ast_only=ref guard;")
}

fn compare_profiles(
    actual: &Fixture,
    reference: &Fixture,
    status: i32,
    stdout: &[u8],
    stderr: &[u8],
) {
    for profile in ["debug", "speed", "size"] {
        let primary = actual.cli(&["run", "--profile", profile, "main.dur"], false);
        let oracle = reference.cli(&["run", "--profile", profile, "main.dur"], false);
        assert_eq!(
            primary.status.code(),
            Some(status),
            "{profile}: {primary:?}"
        );
        assert_eq!(primary.status, oracle.status, "{profile}: {oracle:?}");
        assert_eq!(primary.stdout, stdout, "{profile}: {primary:?}");
        assert_eq!(primary.stdout, oracle.stdout, "{profile}");
        let mut messages = stderr.to_vec();
        if status != 0 {
            messages.extend_from_slice(b"DUR Next: program failed (exit status: 1)\n");
        }
        assert_eq!(primary.stderr, messages, "{profile}: {primary:?}");
        assert_eq!(primary.stderr, oracle.stderr, "{profile}");
    }
}

#[test]
fn shallow_sums_keep_copy_isolation_and_scope_across_both_native_emitters() {
    let a = Fixture::new();
    let b = Fixture::new();
    let program = r#"
struct Packet { Option<bool> flags; Result<int,float64> result; }
Packet make(bool flag) {
    /* backend */
    return Packet{flags:Option<bool>::Some(flag),result:Result<int,float64>::Ok(20)};
}
Result<int,float64> relay(Packet data, bool choose) {
    /* backend */
    match (data.flags) {
        Option::Some(flag) => {
            if (choose && !flag) { return data.result; }
        },
        Option::None => {},
    }
    return Result<int,float64>::Err(5e-324);
}
int code(Result<int,float64> input, int bias) {
    /* backend */
    match (input) {
        Result::Err(fraction) => {
            if (fraction == 5e-324) { return bias + 2; }
            return 0;
        },
        Result::Ok(value) => { return value; },
    }
}
int main() {
    /* backend */
    mut Packet current = make(false);
    Packet copy = current;
    current = Packet{flags:Option<bool>::None,result:current.result};
    int total = code(relay(copy,true),0) + code(relay(current,true),0);
    match (Option<int>::Some(total)) {
        Option::None => { return 0; },
        Option::Some(total) => {
            mut int i=0;
            while (i<2) {
                i+=1;
                match (Option<float64>::Some(0.0)) {
                    Option::Some(fraction) => { if (i==1 && fraction==0.0) { continue; } },
                    Option::None => {return 1;},
                }
                break;
            }
            return total + i * 10;
        },
    }
}
"#;
    a.put("main.dur", program);
    b.put("main.dur", &force_ast(program));
    let actual = a.render();
    let reference = b.render();
    for function in ["make", "relay", "code", "main"] {
        assert!(projects(&actual, function), "{function}");
        assert!(!projects(&reference, function), "{function}");
    }
    assert!(actual.contains("::std::result::Result::Err(dur_payload) => DurBlock::"));
    assert!(actual.contains("::std::option::Option::None => DurBlock::"));
    compare_profiles(&a, &b, 0, b"42\n", b"");
}

#[test]
fn shallow_sums_preserve_constructor_and_selected_arm_traps() {
    let a = Fixture::new();
    let b = Fixture::new();
    for (argument, trap) in [
        ("1 / 0", "DUR: arithmetic trap: division by zero\n"),
        ("41", "DUR: arithmetic trap: multiplication overflow\n"),
    ] {
        let program = format!(
            r#"
int main() {{
    /* backend */
    match (Option<int>::Some({argument})) {{
        Option::None => {{ return 1 % 0; }},
        Option::Some(value) => {{ return 9223372036854775807 * value; }},
    }}
}}
"#
        );
        a.put("main.dur", &program);
        b.put("main.dur", &force_ast(&program));
        assert!(projects(&a.render(), "main"));
        assert!(!projects(&b.render(), "main"));
        compare_profiles(&a, &b, 1, b"", trap.as_bytes());
    }
}

#[test]
fn shallow_sum_match_and_payload_binding_keep_exact_fuel() {
    let a = Fixture::new();
    let b = Fixture::new();
    for (tail, status, expected, stderr) in [
        ("return value;", 0, &b"499997\n"[..], &b""[..]),
        (
            "{return value;}",
            1,
            &b""[..],
            &b"DUR: execution limit: statement and loop budget exhausted\n"[..],
        ),
    ] {
        let program = format!(
            r#"
int main() {{
    /* backend */
    mut int n=0;
    while(n<499997){{n+=1;}}
    match(Option<int>::Some(n)){{Option::None=>{{return 0;}},Option::Some(value)=>{{{tail}}},}}
}}
"#
        );
        // Keep the AST witness unmetered: a nested Option record does not
        // change the condition count or arithmetic path.
        let reference = format!(
            "struct Guard{{bool ok;Option<Option<int>> ast_only;}} {}",
            program.replace(
                "n<499997",
                "(Guard{ok:true,ast_only:Option<Option<int>>::None}).ok && n<499997"
            )
        );
        a.put("main.dur", &program);
        b.put("main.dur", &reference);
        assert!(projects(&a.render(), "main"));
        assert!(!projects(&b.render(), "main"));
        compare_profiles(&a, &b, status, expected, stderr);
    }
}

#[test]
fn shallow_sums_stay_out_of_deterministic_and_linked_provider_profiles() {
    let dir = Fixture::new();
    dir.put(
        "math.duri",
        "DUR-PURE-SCALAR-INTERFACE-1\nlib.math\nint answer int bool\n",
    );
    dir.put(
        "dur.project",
        "name=verified_sums\nversion=1.0.0\nentry=main.dur\n",
    );

    for (body, diagnostic) in [
        ("Option<int> value=Option<int>::Some(42);match(value){Option::Some(n)=>{return n;},Option::None=>{return 0;}}", "binding type"),
        ("match(Option<int>::Some(42)){Option::Some(n)=>{return n;},Option::None=>{return 0;}}", "unsupported statement"),
    ] {
        dir.put("main.dur", &format!("int main(){{{body}}}"));
        assert!(projects(&dir.render(), "main"));
        for args in [
            &["check-deterministic", "main.dur"][..],
            &["emit-rust-deterministic", "main.dur"][..],
            &["package", "check-deterministic", "."][..],
        ] {
            let out = dir.cli(args, true);
            assert_eq!(out.status.code(), Some(1), "{args:?}: {out:?}");
            assert!(out.stdout.is_empty(), "{out:?}");
            assert!(String::from_utf8_lossy(&out.stderr).contains(diagnostic), "{out:?}");
        }
    }

    dir.put(
        "main.dur",
        "module app scoped; import lib.math; pure int main(){Option<int> v=Option<int>::Some(lib.math.answer(41,true));match(v){Option::Some(x)=>{return x;},Option::None=>{return 0;}}}",
    );
    let checked = dir.cli(
        &[
            "check-with-interfaces",
            "main.dur",
            "math.duri",
            "math.duri",
        ],
        true,
    );
    assert!(checked.status.success(), "{checked:?}");
    let linked = dir.cli(
        &[
            "emit-provider-consumer",
            "main.dur",
            "math.duri",
            "proof",
            "consumer",
        ],
        true,
    );
    assert_eq!(linked.status.code(), Some(1), "{linked:?}");
    assert!(linked.stdout.is_empty(), "{linked:?}");
    assert!(
        String::from_utf8_lossy(&linked.stderr).contains("binding type"),
        "{linked:?}"
    );
    assert!(!dir.0.join("consumer").exists());
    dir.put(
        "provider.dur",
        "module lib.math; pub pure int answer(int n,bool yes){Option<int> v=Option<int>::Some(n);match(v){Option::Some(x)=>{return x;},Option::None=>{return 0;}}}",
    );
    let source = dir.cli(&["emit-interface", "provider.dur"], true);
    assert_eq!(source.status.code(), Some(1), "{source:?}");
    assert!(source.stdout.is_empty(), "{source:?}");
    assert!(
        String::from_utf8_lossy(&source.stderr).contains("binding type"),
        "{source:?}"
    );
}

#[test]
fn nested_sums_stay_on_ast_while_shallow_propagation_verifies() {
    let d = Fixture::new();
    d.put(
        "main.dur",
        r#"
Option<int> empty(){return Option<int>::None;}
Option<int> tries(Option<int> maybe){int n=maybe?;return Option<int>::Some(n);}
int nested(Option<Option<int>> x){
    match(x){Option::Some(y)=>{match(y){Option::Some(n)=>{return n;},Option::None=>{return 0;}}},
    Option::None=>{return 0;}}
}
int main(){
    match(tries(empty())){Option::Some(n)=>{return n;},Option::None=>{return nested(Option<Option<int>>::Some(Option<int>::Some(42)));}}
}
"#,
    );
    let rendered = d.render();
    assert!(projects(&rendered, "empty"));
    assert!(projects(&rendered, "tries"));
    assert!(!projects(&rendered, "nested"));
    assert!(!projects(&rendered, "main"));
    d.native_42_in_all_profiles();
}

#[test]
fn frontend_still_rejects_nonexhaustive_duplicate_wrong_or_escaping_payloads() {
    let d = Fixture::new();
    for (statement, diagnostic) in [
        ("match (v){Option::Some(x)=>{return x;}}return 0;", "non-exhaustive match"),
        ("match (v){Option::Some(x)=>{return x;},Option::Some(y)=>{return y;},Option::None=>{return 0;}}", "duplicate match arm"),
        ("match (v){Option::Some=>{return 2;},Option::None=>{return 0;}}", "wrong match payload arity"),
        ("match (v){Result::Ok(x)=>{return x;},Option::None=>{return 0;}}", "wrong enum in match pattern"),
        ("match (v){Option::Some(x)=>{},Option::None=>{}}return x;", "unknown"),
    ] {
        d.put("main.dur", &format!("int main(){{Option<int> v=Option<int>::Some(42);{statement}}}"));
        let checked = d.cli(&["check-json", "main.dur"], true);
        let emitted = d.cli(&["emit-rust", "main.dur"], true);
        for (out, message) in [
            (&checked, String::from_utf8_lossy(&checked.stdout)),
            (&emitted, String::from_utf8_lossy(&emitted.stderr)),
        ] {
            assert_eq!(out.status.code(), Some(1), "{out:?}");
            assert!(message.contains(diagnostic), "expected {diagnostic}: {out:?}");
        }
    }
}

#[test]
fn shallow_sum_record_materialization_counts_at_the_exact_projection_limit() {
    let dir = Fixture::new();
    let constructors = (0..85)
        .map(|i| format!("Wrapper p{i}=Wrapper{{tag:Option<int>::None}};"))
        .collect::<String>();
    let program = format!(
        "struct Wrapper{{Option<int> tag;}}
        int exact(Option<int> unused){{{constructors} return 21;}}
        int over(Option<int> unused,Option<int> extra){{{constructors} return 21;}}
        int main(){{return exact(Option<int>::None)+over(Option<int>::None,Option<int>::None);}}"
    );
    dir.put("main.dur", &program);
    let rendered = dir.render();
    // An Option uses two cells; each of the 85 declarations accounts for
    // the sum constructor, record constructor, and its initialized local.
    // The unused parameters take the sums from 510 to 512 and 514.
    assert!(projects(&rendered, "exact"));
    assert!(!projects(&rendered, "over"));
    assert!(projects(&rendered, "main"));
    dir.native_42_in_all_profiles();
}

#[test]
fn verified_propagation_preserves_error_identity_argument_prefix_and_short_circuit() {
    let a = Fixture::new();
    let b = Fixture::new();
    let program = r#"
struct Packet{Result<int,float64> value;}
int combine(int a,int b,int c){/* backend */return a+b+c;}
float64 either(int a,int b){/* backend */return 1.0;}
Result<bool,float64> relay(Packet p,bool live){
    /* backend */
    if (!live || p.value? > 0) {return Result<bool,float64>::Ok(true);}
    return Result<bool,float64>::Ok(false);
}
Option<float64> widen(Option<int> v){
    /* backend */
    return Option<float64>::Some(either(v?,1 / 0));
}
Option<int> sum(Option<int> v){
    /* backend */
    return Option<int>::Some(combine(1,v?,2));
}
int main(){
    /* backend */
    Packet error=Packet{value:Result<int,float64>::Err(5e-324)};
    match(relay(error,false)){
        Result::Ok(value)=>{if(!value){return 1;}},
        Result::Err(wrong)=>{return 2;},
    }
    match(relay(error,true)){
        Result::Ok(wrong)=>{return 3;},
        Result::Err(exact)=>{if(exact != 5e-324){return 4;}},
    }
    match(widen(Option<int>::None)){
        Option::Some(wrong)=>{return 5;},
        Option::None=>{},
    }
    match(sum(Option<int>::Some(39))){
        Option::Some(value)=>{return value;},
        Option::None=>{return 6;},
    }
}
"#;
    a.put("main.dur", program);
    b.put("main.dur", &force_ast(program));
    let actual = a.render();
    let reference = b.render();
    for function in ["either", "combine", "relay", "widen", "sum", "main"] {
        assert!(projects(&actual, function), "{function}");
        assert!(!projects(&reference, function), "{function}");
    }
    assert!(actual.contains(
        "::std::result::Result::Err(dur_error) => return ::std::result::Result::Err(dur_error)"
    ));
    assert!(actual.contains("::std::option::Option::None => return ::std::option::Option::None"));
    compare_profiles(&a, &b, 0, b"42\n", b"");
}

#[test]
fn propagation_inside_composed_compound_write_precedes_rhs_and_never_completes_aborted_assignment()
{
    let a = Fixture::new();
    let b = Fixture::new();
    for (position, payload, divisor, status, stdout, stderr) in [
        ("None", "Some(39)", 0, 0, &b"42\n"[..], &b""[..]),
        (
            "Some(2)",
            "None",
            0,
            1,
            &b""[..],
            &b"DUR: execution trap: index out of bounds\n"[..],
        ),
        ("Some(1)", "None", 0, 0, &b"42\n"[..], &b""[..]),
        ("Some(1)", "Some(39)", 1, 0, &b"42\n"[..], &b""[..]),
        (
            "Some(1)",
            "Some(39)",
            0,
            1,
            &b""[..],
            &b"DUR: arithmetic trap: division by zero\n"[..],
        ),
    ] {
        let program = format!(
            r#"
struct Outer{{Inner leaf;}}
struct Inner{{int[2] values;}}
Option<int> mutate(Option<int> pos,Option<int> rhs,int divisor){{
    /* backend */
    mut Outer out=Outer{{leaf:Inner{{values:[1,2]}}}};
    Outer previous=out;
    out.leaf.values[pos?] += rhs? + 1 / divisor;
    if(previous.leaf.values[1]!=2){{return Option<int>::Some(0);}}
    return Option<int>::Some(out.leaf.values[1]);
}}
int main(){{
    /* backend */
    match(mutate(Option<int>::{position},Option<int>::{payload},{divisor})){{
        Option::Some(n)=>{{return n;}},
        Option::None=>{{return 42;}},
    }}
}}
"#
        );
        a.put("main.dur", &program);
        b.put("main.dur", &force_ast(&program));
        assert!(projects(&a.render(), "mutate"));
        assert!(!projects(&b.render(), "mutate"));
        compare_profiles(&a, &b, status, stdout, stderr);
    }
}

#[test]
fn verified_propagation_success_and_failure_preserve_exact_fuel() {
    let a = Fixture::new();
    let b = Fixture::new();
    for (input, value) in [("None", &b"42\n"[..]), ("Some(0)", &b"499996\n"[..])] {
        for (tail, status, stderr) in [
            ("return Option<int>::Some(v?+n);", 0, &b""[..]),
            (
                "{return Option<int>::Some(v?+n);}",
                1,
                &b"DUR: execution limit: statement and loop budget exhausted\n"[..],
            ),
        ] {
            let program = format!(
                r#"
Option<int> walk(Option<int> v){{
    mut int n=0;
    while(n<499996){{n+=1;}}
    {tail}
}}
int main(){{
    match(walk(Option<int>::{input})){{Option::None=>{{return 42;}},Option::Some(x)=>{{return x;}}}}
}}
"#
            );
            let reference = format!(
                "struct Guard{{bool ok;Option<Option<int>> ast_only;}} {}",
                program.replace(
                    "n<499996",
                    "(Guard{ok:true,ast_only:Option<Option<int>>::None}).ok && n<499996"
                )
            );
            a.put("main.dur", &program);
            b.put("main.dur", &reference);
            assert!(projects(&a.render(), "walk"));
            assert!(!projects(&b.render(), "walk"));
            compare_profiles(
                &a,
                &b,
                status,
                if status == 0 { value } else { b"" },
                stderr,
            );
        }
    }
}

#[test]
fn propagation_includes_implicit_residual_at_exact_projection_limit() {
    let dir = Fixture::new();
    let locals = (0..126)
        .map(|i| format!("Option<int> local{i}=Option<int>::None;"))
        .collect::<String>();
    let program = format!(
        r#"
Option<int> exact(Option<int> x){{{locals} return Option<int>::Some(x?+1);}}
Option<int> over(Option<int> x,Option<int> unused){{{locals} return Option<int>::Some(x?+1);}}
int main(){{
    match(exact(Option<int>::Some(20))){{
        Option::None=>{{return 1;}},
        Option::Some(a)=>{{
            match(over(Option<int>::Some(20),Option<int>::None)){{
                Option::Some(b)=>{{return a+b;}},
                Option::None=>{{return 2;}},
            }}
        }},
    }}
}}
"#
    );
    dir.put("main.dur", &program);
    let rendered = dir.render();
    // 126 calls to the sum constructor and storing their locals: 504 cells.
    // Read x, parameter x, implicit failure and explicit success: add 8.
    assert!(projects(&rendered, "exact"));
    assert!(!projects(&rendered, "over"));
    assert!(projects(&rendered, "main"));
    dir.native_42_in_all_profiles();
}

#[test]
fn written_order_wins_over_layout_in_nested_copy_record_literals() {
    let a = Fixture::new();
    let b = Fixture::new();

    let evaluation_sites = [
        (
            "division",
            "7 / divisor",
            "DUR: arithmetic trap: division by zero\n",
        ),
        (
            "overflow",
            "increment + 9223372036854775807",
            "DUR: arithmetic trap: addition overflow\n",
        ),
        (
            "bounds",
            "items[index]",
            "DUR: execution trap: index out of bounds\n",
        ),
    ];
    // Both text order and physical field order vary independently:
    // Pair is declared overflow-before-division; the outer field may
    // be evaluated before entering the pair, or after both inner fields.
    for (inner, outer) in [
        ([0, 1], true),
        ([1, 0], true),
        ([0, 1], false),
        ([1, 0], false),
    ] {
        let field = |number: usize| {
            let (name, value, _) = evaluation_sites[number];
            format!("{name}:{value}")
        };
        let pair = format!("pair:Pair{{{},{}}}", field(inner[0]), field(inner[1]));
        let fields = if outer {
            format!("{},{pair}", field(2))
        } else {
            format!("{pair},{}", field(2))
        };
        let program = format!(
            r#"
struct Parcel {{ int bounds; Pair pair; }}
struct Pair {{ int overflow; int division; }}
Parcel pack(int divisor, int increment, int index) {{
    /* backend */
    int[1] items = [35];
    return Parcel{{{fields}}};
}}
int main() {{
    /* backend */
    Parcel value = pack(0, 1, 1);
    return value.pair.division + value.bounds;
}}
"#,
        );
        let expected = evaluation_sites[if outer { 2 } else { inner[0] }].2;
        a.put("main.dur", &program);
        b.put("main.dur", &force_ast(&program));
        assert!(projects(&a.render(), "pack"));
        assert!(!projects(&b.render(), "pack"));
        compare_profiles(&a, &b, 1, b"", expected.as_bytes());

        // Safe inputs make the same constructor reach field use. The
        // permuted stores must retain names as well as evaluation order.
        let safe = program.replace("pack(0, 1, 1)", "pack(1, 0, 0)");
        a.put("main.dur", &safe);
        b.put("main.dur", &force_ast(&safe));
        compare_profiles(&a, &b, 0, b"42\n", b"");
    }
}
