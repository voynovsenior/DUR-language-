use std::{
    env, fs,
    path::PathBuf,
    process::Command,
    sync::atomic::{AtomicUsize, Ordering},
    time::{SystemTime, UNIX_EPOCH},
};

const DEMO: &str = include_str!("../examples/generic-option-result214.dur");
static SEQUENCE: AtomicUsize = AtomicUsize::new(0);

struct Fixture(PathBuf);
impl Fixture {
    fn new() -> Self {
        let path = env::temp_dir().join(format!(
            "dur-generic-sums-{}-{}-{}",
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
fn scoped_cli_exports_generic_signatures_and_runs_nested_specializations() {
    let dir = Fixture::new();
    let (api, main) = DEMO.split_once("int main()").unwrap();
    let api = api
        .replace("Result<A, B> forward", "pub Result<A, B> forward")
        .replace("Option<T> wrap", "pub Option<T> wrap")
        .replace("T unwrap_or", "pub T unwrap_or")
        .replace("Result<B, A> flip", "pub Result<B, A> flip");
    fs::write(dir.0.join("sums.dur"), format!("module sums;\n{api}")).unwrap();

    let entry = dir.0.join("main.dur");
    let main = main
        .replace("forward(", "sums.forward(")
        .replace("flip(", "sums.flip(")
        .replace("unwrap_or(", "sums.unwrap_or(")
        .replace("wrap(", "sums.wrap(");
    fs::write(
        &entry,
        format!("module app scoped; import sums;\nint main(){main}"),
    )
    .unwrap();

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
fn enforces_exact_parameter_shapes_inference_domains_and_opaque_types() {
    for (source, expected) in [
        ("Option<T> wrap<T>(T v){return Option<int>::Some(1);} int main(){return 0;}", "type mismatch"),
        ("Option<T> none<T>(int n){return Option<T>::None;} int main(){return 0;}", "cannot infer type parameter T"),
        ("Option<T> keep<T>(Option<T> a, Option<T> b){return a;} int main(){Option<int> n=keep(Option<int>::None, Option<bool>::None); return 0;}", "type mismatch"),
        ("Option<T> keep<T>(Option<T> a, Option<T> b){return a;} Option<A> wrong<A,B>(Option<A> a, Option<B> b){return keep(a,b);} int main(){return 0;}", "type mismatch"),
        ("bool present<T>(Option<T> x){return true;} int main(){if(present(Result<int,bool>::Ok(1))){return 1;}return 0;}", "type mismatch"),
        ("bool present<T>(Option<T> x){return true;} int main(){if(present(Option<Option<int>>::None)){return 1;}return 0;}", "generic argument"),
        ("T id<T>(T value){return value;} int main(){Option<int> x=id(Option<int>::None);return 0;}", "generic argument"),
        ("enum E {Z} bool present<T>(Option<T> x){return true;} int main(){if(present(Option<E>::None)){return 1;}return 0;}", "generic argument"),
        ("Option<Missing> invalid<T>(T x){return Option<Missing>::None;} int main(){return 0;}", "invalid Option/Result payload"),
        ("T bad<T>(Option<T> x, T other){match(x){Option::Some(v)=>{return v+other;},Option::None=>{return other;}}}int main(){return 0;}", "expected int or float64"),
        ("bool present<T>(Option<T> x){return present(x);} int main(){return 0;}", "recursive call cycle"),
        ("trait Ready{} impl Ready for int{} bool present<T:Ready>(Option<T> x){return true;}int main(){if(present(Option<bool>::None)){return 1;}return 0;}", "does not satisfy marker trait"),
    ] {
        let error = durc::next::check(source).unwrap_err();
        assert!(error.contains(expected), "{source}: {error}");
    }
}

#[test]
fn infers_both_leaves_from_one_nested_input_and_retains_marker_proof() {
    durc::next::check(r#"
        trait Ready {}
        impl Ready for int {}
        Option<Result<E,T>> flip<T:Ready,E>(Option<Result<T,E>> x){
            match(x){
                Option::Some(value)=>{
                    match(value){
                        Result::Ok(payload)=>{return Option<Result<E,T>>::Some(Result<E,T>::Err(payload));},
                        Result::Err(payload)=>{return Option<Result<E,T>>::Some(Result<E,T>::Ok(payload));}
                    }
                },
                Option::None=>{return Option<Result<E,T>>::None;}
            }
        }
        Option<Result<E,T>> relay<T:Ready,E>(Option<Result<T,E>> x){ return flip(x); }
        int main(){
            Option<Result<bool,int>> output = relay(Option<Result<int,bool>>::None);
            return 0;
        }
    "#).unwrap();
}
