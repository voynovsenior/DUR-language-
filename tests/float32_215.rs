#![forbid(unsafe_code)]
use durc::next::{check, check_deterministic};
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
        let p = std::env::temp_dir().join(format!("dur-f32-{}-{nonce}", std::process::id()));
        fs::create_dir(&p).unwrap();
        Self(p)
    }
}
impl Drop for Temp {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

const HELPERS: &str = r#"
float32 midpoint_above(){return ((1.0000000596046448));}
float64 wide(float32 x){
    match(cast<float64>(x)){
        Result::Ok(value)=>{return value;},Result::Err(e)=>{return 0.0;}
    }
}
int as_int(float32 x){
    match(cast<int>(x)){
        Result::Ok(value)=>{return value;},Result::Err(e)=>{return 0;}
    }
}
"#;

#[test]
fn float32_literals_and_conversions_keep_exact_rounding_and_native_lowering() {
    let dir = Temp::new();
    let main = dir.0.join("main.dur");
    let fallback = dir.0.join("fallback.dur");
    for (tail, expected, trap) in [
        (
            "float32[3] vals=[-0.0,1.0,midpoint_above()];if(wide(vals[2])!=1.00000011920928955078125){return 1;}float32 n=42.75;return as_int(n);",
            Some(42),
            "",
        ),
        (
            "match(cast<float32>(16777217)){Result::Ok(value)=>{return 0;},Result::Err(e)=>{return 42;}}",
            Some(42),
            "",
        ),
        (
            "match(cast<float32>(1.00000011920928955078125)){Result::Ok(v)=>{if(v==midpoint_above()){return 42;}return 0;},Result::Err(e)=>{return 0;}}",
            Some(42),
            "",
        ),
        (
            "float32 large=3.4028234663852886e38;float32 two=2.0;return as_int(large*two);",
            None,
            "multiplication overflow",
        ),
        (
            "float32 n=1.0;float32 zero=-0.0;return as_int(n/zero);",
            None,
            "division by zero",
        ),
        (
            "float32 n=0.0;float32 zero=0.0;return as_int(n%zero);",
            None,
            "remainder by zero",
        ),
    ] {
        fs::write(&main, format!("{HELPERS}int main(){{{tail}}}")).unwrap();
        fs::write(&fallback,format!("{HELPERS} struct Guard{{bool ok;Option<Option<int>> ast_only;}} int main(){{if((Guard{{ok:true,ast_only:Option<Option<int>>::None}}).ok){{{tail}}}return 0;}}")).unwrap();
        let ctl = |f: &std::path::Path| {
            Command::new(env!("CARGO_BIN_EXE_dur-next"))
                .args(["run", "--profile", "speed"])
                .arg(f)
                .output()
                .unwrap()
        };
        let verified = ctl(&main);
        let ast = ctl(&fallback);
        assert_eq!(verified.status, ast.status, "{tail} {verified:?} {ast:?}");
        assert_eq!(verified.stdout, ast.stdout);
        assert_eq!(verified.stderr, ast.stderr);
        if let Some(value) = expected {
            assert!(verified.status.success(), "{tail} {verified:?}");
            assert_eq!(
                String::from_utf8_lossy(&verified.stdout).replace("\r\n", "\n"),
                format!("{value}\n")
            );
        } else {
            assert_eq!(verified.status.code(), Some(1), "{tail} {verified:?}");
            assert!(
                String::from_utf8_lossy(&verified.stderr).contains(trap),
                "{tail} {verified:?}"
            );
        }
    }
    let render = Command::new(env!("CARGO_BIN_EXE_dur-next"))
        .arg("emit-rust")
        .arg(&main)
        .output()
        .unwrap();
    let rendered = String::from_utf8(render.stdout).unwrap();
    assert!(render.status.success(), "{rendered}");
    assert!(
        rendered.contains("f32::from_bits(0x3f800001u32)"),
        "{rendered}"
    );
}

#[test]
fn float32_rejects_nonfinite_contexts_and_unrequested_promotion() {
    for (input, message) in [
        (
            "int main(){float32 x=4.0e38;return 0;}",
            "float32 literal must be finite",
        ),
        (
            "int main(){float32[1] xx=[-4.0e38];return 0;}",
            "float32 literal must be finite",
        ),
        (
            "int main(){float32 s=1.0;float64 t=2.0;float64 u=s+t;return 0;}",
            "binary operator right operand",
        ),
        ("int main(){float32 s=1;return 0;}", "initializer s"),
    ] {
        let error = check(input).unwrap_err();
        assert!(error.contains(message), "{error:?} lacked {message:?}");
    }
    assert!(
        check_deterministic("int main(){float32 s=1.0;return 0;}")
            .unwrap_err()
            .contains("binding type")
    );
}
