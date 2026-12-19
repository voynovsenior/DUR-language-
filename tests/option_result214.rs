use std::{
    env, fs,
    path::PathBuf,
    process::Command,
    sync::atomic::{AtomicUsize, Ordering},
    time::{SystemTime, UNIX_EPOCH},
};

const DEMO: &str = include_str!("../examples/option-result214.dur");
static SEQUENCE: AtomicUsize = AtomicUsize::new(0);

struct Fixture(PathBuf);
impl Fixture {
    fn new() -> Self {
        let path = env::temp_dir().join(format!(
            "dur-option-result-{}-{}-{}",
            std::process::id(),
            SystemTime::now()
                .duration_since(UNIX_EPOCH)
                .unwrap()
                .as_nanos(),
            SEQUENCE.fetch_add(1, Ordering::Relaxed),
        ));
        fs::create_dir(&path).unwrap();
        Self(path)
    }
}
impl Drop for Fixture {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

#[test]
fn cli_checks_without_toolchain_and_runs_each_nested_branch() {
    let dir = Fixture::new();
    let entry = dir.0.join("main.dur");
    fs::write(&entry, DEMO).unwrap();
    let compiler = env!("CARGO_BIN_EXE_dur-next");
    let checked = Command::new(compiler)
        .arg("check-json")
        .arg(&entry)
        .env("PATH", "")
        .output()
        .unwrap();
    assert!(
        checked.status.success(),
        "{}",
        String::from_utf8_lossy(&checked.stdout)
    );
    let out = Command::new(compiler)
        .arg("run")
        .arg(&entry)
        .output()
        .unwrap();
    assert!(
        out.status.success(),
        "{}",
        String::from_utf8_lossy(&out.stderr)
    );
    assert_eq!(String::from_utf8_lossy(&out.stdout).trim(), "42");
}

#[test]
fn checks_exact_constructor_payloads_types_and_exhaustiveness() {
    for (source, expected) in [
        ("int main(){Option<int> x = Option<int>::Some(true); return 0;}", "type mismatch in payload"),
        ("int main(){Result<int,bool> x = Result<int,bool>::Err(3); return 0;}", "type mismatch in payload"),
        ("int main(){Option<int> x = Option<bool>::None; return 0;}", "type mismatch in initializer"),
        ("int main(){Option<int> x = Option<int>::None(1); return 0;}", "wrong payload arity"),
        ("int main(){Option<int> x = Option<int>::Some; return 0;}", "wrong payload arity"),
        ("int main(){Result<int,bool> x = Result<int,bool>::Some(1); return 0;}", "unknown variant"),
        ("int main(){match(Option<int>::None){Option::None=>{return 0;}}}", "non-exhaustive match"),
        ("int main(){match(Option<int>::None){Result::Err(e)=>{return 0;}}}", "wrong enum in match pattern"),
        ("int main(){match(Result<int,bool>::Ok(1)){Result::Ok(n)=>{return n;},Result::Ok(other)=>{return other;}}}", "duplicate match arm"),
        ("int main(){match(Option<int>::Some(1)){Option::Some=>{return 1;},Option::None=>{return 0;}}}", "wrong match payload arity"),
        ("int refuse(Result<own Bytes,ref Bytes> x){return 0;} int main(){return 0;}", "invalid Option/Result payload"),
        ("int main(){Option<Result<int,ref Bytes>> x = Option<Result<int,ref Bytes>>::None; return 0;}", "invalid Option/Result payload"),
        ("Option<U> wrap<T>(T x){return Option<U>::None;} int main(){return 0;}", "invalid Option/Result payload"),
        ("int Option(){ return 1; } int main(){return 0;}", "invalid or reserved name"),
        ("enum Result{ Success } int main(){return 0;}", "invalid or reserved name"),
        ("int main(){ Option<int> x = Option::None; return 0; }", "expected '<'"),
    ] {
        let err = durc::next::check(source).unwrap_err();
        assert!(err.contains(expected), "{source}: {err}");
    }
}

#[test]
fn supports_flat_copy_enums_and_bounds_nested_type_syntax() {
    durc::next::check(
        r#"
        enum Flag { Go, Stop }
        int main(){
            Option<Flag> item = Option<Flag>::Some(Flag::Go);
            Option<Flag> copied = item;
            match (copied) {
                Option::Some(flag) => {
                    match(flag) {
                        Flag::Go => { return 42; },
                        Flag::Stop => { return -1; },
                    }
                },
                Option::None => { return 0; },
            }
        }
    "#,
    )
    .unwrap();

    durc::next::check(
        r#"
        trait C {
            static int f(Self value) {
                Option<Self> choice = Option<Self>::Some(value);
                match (choice) {
                    Option::Some(found) => { return 42; },
                    Option::None => { return 0; },
                }
            }
        }
        impl C for int {}
        int main() { return C::int::f(1); }
    "#,
    )
    .unwrap();

    let nested = |n: usize| format!("{}bool{}", "Option<".repeat(n), ">".repeat(n));
    let make = |n| {
        format!(
            "int main(){{ {} x = {}::None; return 0; }}",
            nested(n),
            nested(n)
        )
    };
    durc::next::check(&make(16)).unwrap();
    assert!(durc::next::check(&make(17))
        .unwrap_err()
        .contains("nesting limit"));
}

#[test]
fn ownership_checks_constructor_payload_evaluation() {
    let src = r#"
        int main(){
            own Bytes owner = own_bytes(bytes_from_hex("2a"));
            own Bytes other = move owner;
            Option<Bytes> payload = Option<Bytes>::Some(borrow_bytes(ref owner));
            match (payload) {
                Option::Some(bytes) => { return bytes_get(bytes, 0); },
                Option::None => { return 0; },
            }
        }
    "#;
    assert!(durc::next::check(src).unwrap_err().contains("DUR-O001"));
}
