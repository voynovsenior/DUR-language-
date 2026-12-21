#![forbid(unsafe_code)]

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
                "dur-scoped-project-{}-{}",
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

    fn put(&self, name: &str, data: &str) -> PathBuf {
        let path = self.0.join(name);
        fs::create_dir_all(path.parent().unwrap()).unwrap();
        fs::write(&path, data).unwrap();
        path
    }

    fn entry(&self, source: &str) -> PathBuf {
        self.put("main.dur", source)
    }

    fn check(&self, source: &str) -> Output {
        cli("check", &self.entry(source))
    }

    fn rejects(&self, source: &str, reason: &str) {
        let output = self.check(source);
        assert_eq!(output.status.code(), Some(1), "{output:?}");
        assert!(output.stdout.is_empty(), "{output:?}");
        let stderr = String::from_utf8_lossy(&output.stderr).replace('\\', "/");
        assert!(stderr.contains(reason), "{stderr:?} lacked {reason:?}");
    }
}

impl Drop for Fixture {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

fn cli(command: &str, entry: &Path) -> Output {
    Command::new(env!("CARGO_BIN_EXE_dur-next"))
        .args([command.as_ref(), entry.as_os_str()])
        .output()
        .unwrap()
}

#[test]
fn cli_compiles_and_runs_private_helpers_and_same_names_in_different_modules() {
    let f = Fixture::new();
    let entry = f.entry(
        "module app scoped; import lib.left; import lib.right;
         int helper() { return 1; }
         int main() {
             int helper = helper();
             int lib = 0;
             return lib.left.value() + lib.right.value() + helper + lib;
         }",
    );
    f.put(
        "lib/left.dur",
        "module lib.left; pub int value(){ return helper(); } int helper(){ return 20; }",
    );
    f.put(
        "lib/right.dur",
        "module lib.right; int helper(){ return 21; } pub int value(){ return helper(); }",
    );
    let checked = cli("check", &entry);
    assert!(checked.status.success(), "{checked:?}");
    assert_eq!(checked.stdout, b"OK\n");

    let out = cli("run", &entry);
    assert!(out.status.success(), "{out:?}");
    assert_eq!(out.stdout, b"42\n");
    let deterministic = cli("check-deterministic", &entry);
    assert!(deterministic.status.success(), "{deterministic:?}");
}

#[test]
fn scoped_function_modifiers_are_unordered_but_unique() {
    let f = Fixture::new();
    let main = "module app scoped; import lib.sum; int main() { return lib.sum.answer(); }";
    for (private, public) in [
        ("pure", "pub pure"),
        ("private pure", "pure pub"),
        ("pure private", "pub pure"),
    ] {
        f.put("lib/sum.dur", &format!(
            "module lib.sum; {private} int helper() {{ return 42; }} {public} int answer() {{ return helper(); }}"
        ));
        let entry = f.entry(main);
        assert!(cli("check", &entry).status.success());
        let output = cli("run", &entry);
        assert!(output.status.success(), "{output:?}");
        assert_eq!(output.stdout, b"42\n");
        f.rejects("module app scoped; import lib.sum; int main() { return lib.sum.helper(); }",
                  "function 'lib.sum.helper' is private");
    }
    for mods in ["pub private", "private pub", "pub pure pub", "private private"] {
        f.rejects(&format!("module app scoped; {mods} int x() {{ return 1; }} int main() {{ return 0; }}"),
                  "duplicate or conflicting visibility modifier");
    }
    f.rejects("module app scoped; pure pure int main(){ return 0; }", "duplicate pure modifier");
    f.rejects("module app scoped; pure struct S { int x; } int main(){ return 0; }",
              "pure modifier requires a function");
    f.rejects(
        r#"module app scoped; pure private int hidden(){ return print_text("x"); } int main(){return 0;}"#,
        "console output (print_text)",
    );
    let entry = f.entry("module app scoped; private int main(){ return 0; }");
    assert!(cli("check", &entry).status.success());
    assert!(!f.check("private int main(){ return 42; }").status.success());
}

#[test]
fn both_exported_purity_spellings_check_unused_imported_call_graphs() {
    let f = Fixture::new();
    let main = "module app scoped; import lib.fx; int main(){return 0;}";
    for (prefix, allowed) in [("pub", true), ("pub pure", false), ("pure pub", false)] {
        f.put("lib/fx.dur", &format!(
            r#"module lib.fx; int helper(){{return print_text("x");}} {prefix} int exposed(){{return helper();}}"#
        ));
        if allowed {
            let output = f.check(main);
            assert!(output.status.success(), "{output:?}");
            assert_eq!(output.stdout, b"OK\n");
        } else {
            f.rejects(main, "console output (print_text)");
        }
    }
}

#[test]
fn rejects_private_unqualified_and_guessed_internal_calls() {
    let f = Fixture::new();
    f.put(
        "lib/math.dur",
        "module lib.math; pub int answer() { return helper(); } int helper() { return 42; }",
    );
    for (call, expected) in [
        ("lib.math.helper()", "function 'lib.math.helper' is private"),
        ("answer()", "unknown local function 'answer'"),
        (
            "__dur_module_6c69622e6d617468_68656c706572()",
            "unknown local function",
        ),
        ("lib.math.unknown()", "has no function 'unknown'"),
        ("math.answer()", "module 'math' is not directly imported"),
    ] {
        f.rejects(
            &format!("module app scoped; import lib.math; int main() {{ return {call}; }}"),
            expected,
        );
    }
    let entry = f.entry("module app scoped; import lib.math; int ugly() { if (false) { return lib.math.helper(); } return 0; } int main(){ return 0; }");
    for command in ["check", "emit-rust", "run"] {
        let output = cli(command, &entry);
        assert_eq!(output.status.code(), Some(1));
        assert!(String::from_utf8_lossy(&output.stderr)
            .contains("function 'lib.math.helper' is private"));
    }
}

#[test]
fn rejects_transitive_and_sibling_imports_without_a_direct_edge() {
    let f = Fixture::new();
    f.put(
        "lib/base.dur",
        "module lib.base; pub int value() { return 42; }",
    );
    f.put(
        "lib/front.dur",
        "module lib.front; import lib.base; pub int value() { return lib.base.value(); }",
    );
    f.rejects(
        "module app scoped; import lib.front; int main() { return lib.base.value(); }",
        "module 'lib.base' is not directly imported",
    );
    assert!(f
        .check("module app scoped; import lib.front; int main() { return lib.front.value(); }")
        .status
        .success());
    f.put(
        "lib/front.dur",
        "module lib.front; pub int value() { return lib.base.value(); }",
    );
    f.rejects(
        "module app scoped; import lib.front; import lib.base; int main() { return lib.front.value(); }",
        "lib/front.dur: value: module 'lib.base' is not directly imported",
    );
}

#[test]
fn deferred_owner_binds_immediately_and_only_in_its_lexical_block() {
    let f = Fixture::new();
    let prelude = "module app scoped; import lib.peer; int answer(){return 21;}";
    f.put("lib/peer.dur", "module lib.peer; pub int answer(){return 21;}");
    let entry = f.entry(&format!(
        "{prelude} int main(){{mut own Bytes answer;return answer();}}"
    ));
    for command in ["check", "emit-rust", "run"] {
        let out = cli(command, &entry);
        assert_eq!(out.status.code(), Some(1), "{command}: {out:?}");
        assert!(String::from_utf8_lossy(&out.stderr).contains("local binding is not callable: answer"), "{out:?}");
    }
    for (name, reason) in [
        ("__dur_module_reserved", "binding name reserved"),
        ("Marker", "binding shadows type name"),
    ] {
        f.rejects(&format!("{prelude} struct Marker {{int tag;}} int main(){{mut own Bytes {name};return 0;}}"), reason);
    }
    f.rejects(&format!("{prelude} int main(){{mut own Bytes token; mut own Bytes token; return 0;}}"), "duplicate local or parameter: token");
    f.rejects(&format!(r#"{prelude} int main(){{mut own Bytes answer=own_bytes(bytes_from_hex("01")); return answer();}}"#), "local binding is not callable: answer");
    let entry = f.entry(&format!(
        "{prelude} int main(){{mut int n=0; {{mut own Bytes answer; n=lib.peer.answer();}} return n+answer();}}"
    ));
    let out = cli("run", &entry);
    assert!(out.status.success(), "{out:?}");
    assert_eq!(out.stdout, b"42\n");
}

#[test]
fn retains_lexical_shadowing_and_requires_unambiguous_scoped_modules() {
    let f = Fixture::new();
    for body in [
        "int main() { int id = 1; return id(); }",
        "int inside(int id) { return id(); } int main() { return inside(0); }",
        "int main() { if (true) { int id = 1; return id(); } return 42; }",
    ] {
        f.rejects(
            &format!("module app scoped; int id() {{ return 42; }} {body}"),
            "local binding is not callable: id",
        );
    }
    f.rejects(
        "module app scoped; int main() { int __dur_module_dead = 1; return 42; }",
        "binding name reserved",
    );
    f.rejects(
        "module app scoped; int value(){ return 1; } int value(){ return 2; } int main(){ return value(); }",
        "duplicate function 'value'",
    );
    f.rejects(
        "module app scoped; pub int main(){ return 0; }",
        "only the entry module may define main, without pub",
    );
    f.rejects(
        "module app scoped; pub int print_text(){ return 0; } int main(){ return 42; }",
        "function name reserved by runtime",
    );
    f.rejects(
        "module app scoped; import int.sub; int main(){ return 0; }",
        "reserved identifier in scoped module path",
    );
    f.put("lib.dur", "int helper() { return 42; }");
    f.rejects(
        "module app scoped; import lib; int main(){ return 0; }",
        "scoped imports require a matching module declaration",
    );
    f.put("lib.dur", "module different; int helper() { return 42; }");
    f.rejects(
        "module app scoped; import lib; int main(){ return 0; }",
        "does not match import 'lib'",
    );
    f.put("app.dur", "module app; int helper() { return 42; }");
    f.rejects(
        "module app scoped; import app; int main(){ return 0; }",
        "duplicate module 'app'",
    );
}

#[test]
fn refuses_scoped_c_export_and_keeps_flat_modules() {
    let f = Fixture::new();
    f.put("lib.dur", "int helper() { return 42; }");
    let entry = f.entry("module app; import lib; int main() { return helper(); }");
    assert!(cli("check", &entry).status.success());
    f.put("lib.dur", "module lib scoped; int helper() { return 42; }");
    f.rejects(
        "module app; import lib; int main(){ return 0; }",
        "only the entry module can declare scoped mode",
    );
    let entry = f.entry("module app scoped; int main() { return 42; }");
    let dest = f.0.join("c-lib");
    let output = Command::new(env!("CARGO_BIN_EXE_dur-next"))
        .arg("build-c")
        .arg(entry)
        .arg("probe")
        .arg(&dest)
        .output()
        .unwrap();
    assert_eq!(output.status.code(), Some(1));
    assert!(!dest.exists());
    // Only the supported host reaches the scoped-project admission check.
    let expected = if cfg!(any(
        all(
            target_os = "linux",
            target_arch = "x86_64",
            target_env = "gnu"
        ),
        all(
            target_os = "macos",
            any(target_arch = "aarch64", target_arch = "x86_64")
        ),
        all(
            target_os = "windows",
            target_arch = "x86_64",
            target_env = "msvc"
        )
    )) {
        "build-c does not support scoped modules"
    } else {
        "C ABI v1 currently targets Linux x86_64 GNU, macOS ARM64/x86_64, and Windows x64 MSVC"
    };
    let stderr = String::from_utf8_lossy(&output.stderr);
    assert!(stderr.contains(expected), "{stderr}");
}

const SCOPED_TRAITS: &str = r#"
module lib.rank;
pub trait Scored {
    static int base(Self n);
    static int score(Self n) {
        Self local = n;
        return Scored::Self::base(local) + private_bonus();
    }
}
int private_bonus() { return 2; }
trait Hidden {
    static int value(Self n) { return 0; }
}
impl Hidden for int {}
T preserve<T: Hidden>(T x) { return x; }
pub int check_hidden() { return preserve(Hidden::int::value(0)); }
"#;

#[test]
fn scoped_trait_bounds_impls_and_default_bodies_execute_natively() {
    let f = Fixture::new();
    f.put("lib/rank.dur", SCOPED_TRAITS);
    f.put(
        "lib/local.dur",
        r#"
        module lib.local;
        pub trait Scored { static int score(Self n) { return 99; } }
        impl Scored for int {}
    "#,
    );
    let entry = f.entry(
        r#"
        module app scoped;
        import lib.rank;
        import lib.local;
        impl lib.rank.Scored for int {
            static int base(int n) { return n; }
        }
        pub T preserve<T: lib.rank.Scored>(T x) { return x; }
        int private_bonus() { return 500; }
        int main() {
            if (lib.local.Scored::int::score(0) == 99) {
                return lib.rank.Scored::int::score(preserve(40)) + lib.rank.check_hidden();
            }
            return 0;
        }
    "#,
    );
    let checked = cli("check", &entry);
    assert!(checked.status.success(), "{checked:?}");
    let execution = cli("run", &entry);
    assert!(execution.status.success(), "{execution:?}");
    assert_eq!(execution.stdout, b"42\n");
}

#[test]
fn scoped_traits_reject_private_guessed_unqualified_and_transitive_names() {
    let f = Fixture::new();
    f.put("lib/rank.dur", SCOPED_TRAITS);
    f.put(
        "relay.dur",
        "module relay; import lib.rank; pub int value(){ return 42; }",
    );
    for (source, reason) in [
        ("import lib.rank; int main() { return lib.rank.Hidden::int::value(42); }", "trait 'lib.rank.Hidden' is private"),
        ("import lib.rank; int main() { return __dur_module_6c69622e72616e6b_48696464656e::int::value(42); }", "unknown local trait '__dur_module_"),
        ("import lib.rank; T f<T: lib.rank.Hidden>(T x) { return x; } int main(){ return 42; }", "trait 'lib.rank.Hidden' is private"),
        ("import lib.rank; impl lib.rank.Hidden for bool {} int main(){ return 42; }", "trait 'lib.rank.Hidden' is private"),
        ("import lib.rank; T f<T: Scored>(T x) { return x; } int main(){ return 42; }", "unknown local trait 'Scored'"),
        ("import relay; T f<T: lib.rank.Scored>(T x) { return x; } int main(){ return 42; }", "module 'lib.rank' is not directly imported"),
        ("import relay; impl lib.rank.Scored for int {} int main(){ return 42; }", "module 'lib.rank' is not directly imported"),
        ("import relay; int main(){ return lib.rank.Scored::int::score(42); }", "module 'lib.rank' is not directly imported"),
    ] {
        f.rejects(&format!("module app scoped; {source}"), reason);
    }
    let entry = f.entry(
        "module app scoped; import lib.rank; int main(){ return lib.rank.Hidden::int::value(0); }",
    );
    let emission = cli("emit-rust", &entry);
    assert_eq!(emission.status.code(), Some(1));
    assert!(emission.stdout.is_empty(), "{emission:?}");
}

#[test]
fn scoped_trait_exports_fail_closed_and_impl_coherence_is_preserved() {
    let f = Fixture::new();
    f.put(
        "lib/rank.dur",
        &format!("{SCOPED_TRAITS}\npub T leaks<T: Hidden>(T x) {{ return x; }}"),
    );
    f.rejects(
        "module app scoped; import lib.rank; int main(){ return 42; }",
        "public declaration exposes private trait 'Hidden'",
    );
    f.rejects(
        "module app scoped; trait Hidden {} pub impl Hidden for int {} int main(){ return 42; }",
        "trait implementations cannot be declared pub",
    );
    f.rejects(
        "module app scoped; trait Label {} struct Label { int x; } int main(){ return 42; }",
        "duplicate declaration 'Label'",
    );
    f.rejects(
        "module app scoped; trait Label {} T f<Label>(Label x){ return x; } int main(){ return 42; }",
        "type parameter Label shadows a type",
    );
    f.rejects(
        "module app scoped; trait Label {} int main(){ int Label = 1; return 42; }",
        "binding shadows type name: Label",
    );
    f.put(
        "lib/rank.dur",
        "module lib.rank; pub trait Scored {} impl Scored for int {}",
    );
    f.rejects(
        "module app scoped; import lib.rank; impl lib.rank.Scored for int {} int main(){ return 42; }",
        "duplicate marker impl",
    );
}

#[test]
fn flat_trait_projects_keep_their_unchanged_behavior() {
    let f = Fixture::new();
    f.put(
        "lib.dur",
        "trait Read { static int value(Self v){ return 42; } }",
    );
    let entry = f.entry(
        "module app; import lib; impl Read for int {} int main(){ return Read::int::value(0); }",
    );
    let execution = cli("run", &entry);
    assert!(execution.status.success(), "{execution:?}");
    assert_eq!(execution.stdout, b"42\n");
}

#[test]
fn scoped_trait_parameter_names_are_checked_independently_of_inheritance() {
    let f = Fixture::new();
    for name in ["main", "Option", "Result"] {
        for (body, implementation) in [
            (";", ""),
            (" { return 7; }", "impl lib.Rank for int {}"),
            (
                " { return 7; }",
                "impl lib.Rank for int { static int rank(int value) { return value; } }",
            ),
        ] {
            f.put(
                "lib.dur",
                &format!("module lib; pub trait Rank {{ static int rank(Self {name}){body} }}"),
            );
            f.rejects(
                &format!(
                    "module app scoped; import lib; {implementation} int main() {{ return 42; }}"
                ),
                &format!("invalid or reserved name: {name}"),
            );
        }
    }
}

#[test]
fn scoped_trait_signatures_apply_module_binding_rules_even_without_defaults() {
    let f = Fixture::new();
    let main = "module app scoped; import lib; int main(){return 42;}";
    for (name, reason) in [
        ("Marker", "binding shadows type name: Marker"),
        ("__dur_module_reserved", "binding name reserved for scoped module lowering"),
    ] {
        for body in [";", "{return 0;}"] {
            for params in [format!("Self {name}"), format!("Self x, int {name}")] {
                f.put("lib.dur", &format!(
                    "module lib; struct Marker {{int tag;}} pub trait Rank {{static int rank({params}){body}}}"
                ));
                f.rejects(main, reason);
            }
        }
    }
    // A type in the importing module does not reserve a parameter in lib.
    f.put("lib.dur", "module lib; pub trait Rank {static int rank(Self Marker);}");
    let out = cli("run", &f.entry(
        "module app scoped; import lib; struct Marker {int tag;} impl lib.Rank for int {static int rank(int value){return value;}} int main(){return lib.Rank::int::rank(42);}"
    ));
    assert!(out.status.success(), "{out:?}");
    assert_eq!(out.stdout, b"42\n");
}

#[test]
fn scoped_nested_bound_uses_trait_identity_across_forwarding_and_aliases() {
    let f = Fixture::new();
    f.put(
        "rank.dur",
        r#"
        module rank;
        pub trait Ready { static int answer(Self n) { return bonus() + n; } }
        int bonus() { return 2; }
        pub Option<Result<T,E>> keep<T:Ready,E>(Option<Result<T,E>> x){return x;}
    "#,
    );
    f.put(
        "other.dur",
        "module other; pub trait Ready {} impl Ready for bool {}",
    );
    let source = r#"
        module app scoped; import rank; import other;
        impl rank.Ready for int64 {}
        int bonus(){return 100;}
        Option<Result<V,F>> relay<F,V:rank.Ready>(Option<Result<V,F>> x){return rank.keep(x);}
        int main(){
            Option<Result<int,bool>> v=relay(Option<Result<int,bool>>::Some(Result<int,bool>::Ok(40)));
            match(v){
                Option::Some(r)=>{match(r){
                    Result::Ok(n)=>{return rank.Ready::int::answer(n);},
                    Result::Err(e)=>{return 0;},
                }},
                Option::None=>{return 0;},
            }
        }
    "#;
    let entry = f.entry(source);
    let checked = Command::new(env!("CARGO_BIN_EXE_dur-next"))
        .env("PATH", "")
        .arg("check")
        .arg(&entry)
        .output()
        .unwrap();
    assert!(checked.status.success(), "{checked:?}");
    let out = cli("run", &entry);
    assert!(out.status.success(), "{out:?}");
    assert_eq!(out.stdout, b"42\n");
    f.rejects(
        &source.replace("V:rank.Ready", "V:other.Ready"),
        "does not satisfy marker trait",
    );
    f.rejects(
        &source.replace(
            "impl rank.Ready for int64 {}",
            "impl rank.Ready for int64 {} impl rank.Ready for int {}",
        ),
        "duplicate marker impl",
    );
}

#[test]
fn deeply_scoped_type_initializer_is_not_a_field_assignment() {
    let f = Fixture::new();
    let path = "one.two.three.four.five.six.seven.eight.nine";
    f.put(
        &format!("{}.dur", path.replace('.', "/")),
        &format!("module {path}; pub struct Cell {{ int value; }}"),
    );
    let out = f.check(&format!(
        "module app scoped; import {path}; int main() {{ {path}.Cell c={path}.Cell{{value:42}}; return c.value; }}"
    ));
    assert!(out.status.success(), "{out:?}");
}
