use std::{
    env, fs,
    path::{Path, PathBuf},
    process::{Command, Output},
    sync::atomic::{AtomicUsize, Ordering},
    time::{SystemTime, UNIX_EPOCH},
};

const DEMO: &str = include_str!("../examples/propagation214.dur");
static SEQUENCE: AtomicUsize = AtomicUsize::new(0);

struct Fixture(PathBuf);
impl Fixture {
    fn new() -> Self {
        let path = env::temp_dir().join(format!(
            "dur-try-{}-{}-{}",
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
    fn put(&self, name: &str, source: &str) -> PathBuf {
        let path = self.0.join(name);
        fs::write(&path, source).unwrap();
        path
    }
}
impl Drop for Fixture {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

fn command(verb: &str, entry: &Path) -> Command {
    let mut cli = Command::new(env!("CARGO_BIN_EXE_dur-next"));
    cli.arg(verb).arg(entry);
    cli
}

fn native_output(entry: &Path, expect: &str) {
    let out = command("run", entry).output().unwrap();
    assert!(
        out.status.success(),
        "{}",
        String::from_utf8_lossy(&out.stderr)
    );
    assert_eq!(String::from_utf8_lossy(&out.stdout).trim(), expect);
}

fn check_ok(out: Output) {
    assert!(
        out.status.success(),
        "{}",
        String::from_utf8_lossy(&out.stdout)
    );
}

#[test]
fn cli_checks_without_toolchain_and_propagates_both_families() {
    let dir = Fixture::new();
    let entry = dir.put("main.dur", DEMO);
    check_ok(
        command("check-json", &entry)
            .env("PATH", "")
            .output()
            .unwrap(),
    );
    native_output(&entry, "42");
}

#[test]
fn native_short_circuit_skips_later_operands_arguments_and_statements() {
    let dir = Fixture::new();
    let entry = dir.put(
        "main.dur",
        r#"
int combine(int a, int b, int c){ return a+b+c; }
Option<int> skip_rhs(Option<int> input){
    return Option<int>::Some(input? + 1 / 0);
}
Option<int> skip_args(Option<int> input){
    return Option<int>::Some(combine(1, input?, 1 / 0));
}
Option<int> skip_statements(Option<int> input){
    int value = input?;
    return Option<int>::Some(value / 0);
}
Option<bool> logical(bool gate, Option<bool> input){
    return Option<bool>::Some(gate || input?);
}
Option<int> negate(Option<Option<int>> input){
    return Option<int>::Some(-input??);
}
int main(){
    match(skip_rhs(Option<int>::None)){
        Option::Some(x)=>{return -1;},
        Option::None=>{},
    }
    match(skip_args(Option<int>::None)){
        Option::Some(x)=>{return -2;},
        Option::None=>{},
    }
    match(skip_statements(Option<int>::None)){
        Option::Some(x)=>{return -3;},
        Option::None=>{},
    }
    match(logical(true, Option<bool>::None)){
        Option::Some(x)=>{if(!x){return -4;}},
        Option::None=>{return -5;},
    }
    match(logical(false, Option<bool>::None)){
        Option::Some(x)=>{return -6;},
        Option::None=>{},
    }
    match(negate(Option<Option<int>>::Some(Option<int>::Some(-42)))){
        Option::Some(x)=>{return x;},
        Option::None=>{return -7;},
    }
}
"#,
    );
    native_output(&entry, "42");
}

#[test]
fn generic_and_scoped_propagation_infers_the_exact_error_type() {
    let dir = Fixture::new();
    dir.put(
        "sums.dur",
        r#"
module sums;
pub Result<T,E> replay<T,E>(Result<T,E> input) {
    T value = input?;
    return Result<T,E>::Ok(value);
}
pub Result<bool,E> test<E>(Result<int,E> input) {
    int value = replay(input)?;
    return Result<bool,E>::Ok(value > 0);
}
"#,
    );
    let entry = dir.put(
        "main.dur",
        r#"
module app scoped;
import sums;
int main() {
    match(sums.test(Result<int,bool>::Err(true))){
        Result::Ok(unexpected)=>{return -1;},
        Result::Err(value)=>{if(!value){return -2;}},
    }
    match(sums.test(Result<int,int>::Ok(42))){
        Result::Ok(value)=>{if(value){return 42;}},
        Result::Err(unexpected)=>{return -3;},
    }
    return -4;
}
"#,
    );
    check_ok(
        command("check-json", &entry)
            .env("PATH", "")
            .output()
            .unwrap(),
    );
    native_output(&entry, "42");
}

#[test]
fn rejects_wrong_return_contexts_errors_and_operand_types() {
    for (source, expected) in [
        ("int bad(Option<int> x){return x?;} int main(){return 0;}", "on Option requires an enclosing Option"),
        ("Option<int> bad(Result<int,bool> x){return Option<int>::Some(x?);} int main(){return 0;}", "on Result requires an enclosing Result"),
        ("Result<int,bool> bad(Option<int> x){return Result<int,bool>::Ok(x?);} int main(){return 0;}", "on Option requires"),
        ("Result<int,int> bad(Result<int,bool> x){return Result<int,int>::Ok(x?);} int main(){return 0;}", "Result error type"),
        ("Result<T,B> bad<T,A,B>(Result<T,A> x, B fallback){return Result<T,B>::Ok(x?);} int main(){return 0;}", "Result error type"),
        ("Option<int> bad(IntResult x){return Option<int>::Some(x?);} int main(){return 0;}", "requires a standard Option or Result operand"),
        ("Option<Bytes> bad(BytesResult x){return Option<Bytes>::Some(x?);} int main(){return 0;}", "requires a standard Option or Result operand"),
        ("enum Boxed {Some(int),None} Option<int> bad(Boxed x){return Option<int>::Some(x?);} int main(){return 0;}", "requires a standard Option or Result operand"),
        ("Option<int> bad(Option<int> x){int missing = x?;} int main(){return 0;}", "not all paths"),
        ("Option<int> bad(Option<int> x){return Option<int>::Some(x??);} int main(){return 0;}", "requires a standard Option or Result operand"),
        ("Option<bool> bad(Option<int> x){return Option<bool>::Some(x?);} int main(){return 0;}", "type mismatch in payload"),
    ] {
        let error = durc::next::check(source).unwrap_err();
        assert!(error.contains(expected), "{source}: {error}");
    }
    assert!(durc::next::check_deterministic(DEMO).is_err());
}

#[test]
fn checks_ownership_on_both_sides_of_the_early_return_split() {
    let prefix = r#"
int take(ref Bytes read, int value){ return bytes_len(borrow_bytes(read)) + value; }
Option<int> consume(own Bytes moved){ return Option<int>::Some(42); }
"#;
    let conflict_before_split = format!(
        "{prefix} {}",
        r#"
Option<int> bad(){
    own Bytes owner = own_bytes(bytes_from_hex("01"));
    return Option<int>::Some(take(ref owner, consume(move owner)?));
}
int main(){return 0;}
"#
    );
    let error = durc::next::check(&conflict_before_split).unwrap_err();
    assert!(error.contains("DUR-O002"), "{error}");

    let use_after_split = format!(
        "{prefix} {}",
        r#"
Option<int> bad(){
    own Bytes owner = own_bytes(bytes_from_hex("01"));
    int value = consume(move owner)?;
    return Option<int>::Some(take(ref owner, value));
}
int main(){return 0;}
"#
    );
    let error = durc::next::check(&use_after_split).unwrap_err();
    assert!(error.contains("DUR-O001"), "{error}");

    let accepted = format!(
        "{prefix} {}",
        r#"
Option<int> okay(Option<int> input){
    own Bytes owner = own_bytes(bytes_from_hex("01"));
    int value = take(ref owner, input?);
    int additional = consume(move owner)?;
    return Option<int>::Some(value + additional);
}
int main(){return 0;}
"#
    );
    durc::next::check(&accepted).unwrap();
}
