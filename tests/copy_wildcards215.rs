#![forbid(unsafe_code)]
use durc::next::{check, emit_rust};
use std::fs;
use std::path::PathBuf;
use std::process::Command;
use std::time::{SystemTime, UNIX_EPOCH};

struct Temp(PathBuf);
impl Temp {
    fn new() -> Self {
        let nonce = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap()
            .as_nanos();
        let p = std::env::temp_dir().join(format!("dur-patterns-{}-{nonce}", std::process::id()));
        fs::create_dir(&p).unwrap();
        Self(p)
    }
}
impl Drop for Temp {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

#[test]
fn nonbinding_wildcards_work_in_copy_enum_and_verified_scalar_sum_patterns() {
    let source = r#"
        enum V { Empty, Packed(int,bool,char), Other }
        int scalar(Option<int> x){
            match(x){Option::Some(_)=>{return 42;},Option::None=>{return 0;}}
        }
        int main(){
            int _=41;
            V value=V::Packed(1,true,'x');
            match(value){
                V::Packed(_,yes,_)=>{if(yes){return _+1;}return 0;},
                _=>{return scalar(Option<int>::None);}
            }
        }
    "#;
    assert!(check(source).is_ok(), "{:?}", check(source));
    let generated = emit_rust(source).unwrap();
    assert!(generated.contains("_, dur_"), "{generated}");
    let scalar = generated
        .split("fn dur_fn_7363616c6172(")
        .nth(1)
        .expect("scalar symbol");
    assert!(scalar
        .split("\n}")
        .next()
        .unwrap()
        .contains("enum DurBlock"));
    let dir = Temp::new();
    let main = dir.0.join("main.dur");
    let helper = dir.0.join("helper.dur");
    fs::write(&main, source).unwrap();
    let run = |p: &std::path::Path| {
        Command::new(env!("CARGO_BIN_EXE_dur-next"))
            .arg("run")
            .arg(p)
            .output()
            .unwrap()
    };
    let ordinary = run(&main);
    assert!(ordinary.status.success(), "{ordinary:?}");
    assert_eq!(
        String::from_utf8_lossy(&ordinary.stdout).replace("\r\n", "\n"),
        "42\n"
    );

    fs::write(&helper, "module helper;pub enum V { Empty, Extra }").unwrap();
    fs::write(&main,"module app scoped;import helper;int main(){helper.V v=helper.V::Extra;match(v){helper.V::Empty=>{return 0;},_=>{return 42;}}}").unwrap();
    let scoped = run(&main);
    assert!(scoped.status.success(), "{scoped:?}");
    assert_eq!(
        String::from_utf8_lossy(&scoped.stdout).replace("\r\n", "\n"),
        "42\n"
    );
}

#[test]
fn validates_binding_exhaustiveness_and_affine_discard() {
    for (input, message) in [
        (
            "int main(){match(Option<int>::None){_=>{return 0;},Option::None=>{return 42;}}}",
            "must be last",
        ),
        (
            "int main(){match(Option<int>::None){Option::None=>{return 42;},Option::Some(_)=>{return 0;},_=>{return 1;}}}",
            "follows exhaustive patterns",
        ),
        (
            "int main(){match(Option<int>::Some(1)){Option::Some(_)=>{return _;},_=>{return 0;}}}",
            "unknown variable: _",
        ),
        (
            "int main(){match(Option<own Bytes>::Some(own_bytes(bytes_from_utf8(\"x\")))){_=>{return 0;}}}",
            "wildcard match cannot discard",
        ),
        (
            "int main(){match(Option<own Bytes>::Some(own_bytes(bytes_from_utf8(\"x\")))){Option::Some(_)=>{return 0;},Option::None=>{return 0;}}}",
            "wildcard payload cannot discard",
        ),
    ] {
        let error = check(input).unwrap_err();
        assert!(error.contains(message), "{error:?} lacked {message:?}");
    }
}

#[test]
fn residual_copy_sum_cases_use_verified_payload_drops_and_preserve_joins() {
    let source = r#"
        int residual(Option<int> x){
            mut int result=0;
            match(x){Option::None=>{result=2;},_=>{result=40;}}
            return result;
        }
        int errors(Result<int,bool> x){
            match(x){Result::Ok(value)=>{return value;},_=>{return 2;}}
        }
        int main(){
            int a=residual(Option<int>::Some(1));
            int b=errors(Result<int,bool>::Err(true));
            return a+b+residual(Option<int>::None)-2;
        }
    "#;
    let generated = emit_rust(source).unwrap();
    for symbol in ["dur_fn_726573696475616c", "dur_fn_6572726f7273"] {
        let piece = generated
            .split_once(&format!("fn {symbol}("))
            .unwrap()
            .1
            .split("\n}")
            .next()
            .unwrap();
        assert!(piece.contains("enum DurBlock"), "{piece}");
        assert!(piece.contains("let _ = "), "{piece}");
    }
    let dir = Temp::new();
    let main = dir.0.join("main.dur");
    fs::write(&main, source).unwrap();
    let result = Command::new(env!("CARGO_BIN_EXE_dur-next"))
        .args(["run", "--profile", "speed"])
        .arg(&main)
        .output()
        .unwrap();
    assert!(result.status.success(), "{result:?}");
    assert_eq!(
        String::from_utf8_lossy(&result.stdout).replace("\r\n", "\n"),
        "42\n"
    );
}
