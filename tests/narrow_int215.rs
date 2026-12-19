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
        let p = std::env::temp_dir().join(format!("dur-width-{}-{nonce}", std::process::id()));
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
int widen(byte v){
    match(cast<int>(v)){
        Result::Ok(value)=>{return value;},Result::Err(e)=>{return -100;}
    }
}
int16 minimum(){return ((-32768));}
uint8[2] edge(){return [0,0xff];}
"#;

#[test]
fn narrow_values_keep_signedness_width_and_checked_casts_in_both_paths() {
    let dir = Temp::new();
    let main = dir.0.join("main.dur");
    let fallback = dir.0.join("fallback.dur");
    for (tail, expected, trap) in [
        (
            "uint8[2] e=edge();byte n=e[1];byte one=1;byte seal=127;if((n>>one)!=seal){return 0;}int16 low=minimum();int16 s=-1;int16 bits=15;if((s<<bits)!=low){return 0;}match(cast<uint8>(low)){Result::Ok(v)=>{return 0;},Result::Err(e)=>{return widen(seal)-85;}}",
            Some(42),
            "",
        ),
        (
            "uint32 max=4294967295;match(cast<int32>(max)){Result::Ok(v)=>{return 0;},Result::Err(e)=>{return 42;}}",
            Some(42),
            "",
        ),
        (
            "int32 n=-2147483648;int32 b=-1;match(cast<int>(n>>b)){Result::Ok(v)=>{return v;},Result::Err(e)=>{return 0;}}",
            None,
            "shift count out of range",
        ),
        (
            "mut byte n=255;byte b=1;n+=b;return widen(n);",
            None,
            "addition overflow",
        ),
        (
            "byte n=0;byte b=1;return widen(n-b);",
            None,
            "subtraction overflow",
        ),
        (
            "int8 n=-128;int8 m=-1;match(cast<int>(n/m)){Result::Ok(v)=>{return v;},Result::Err(e)=>{return 0;}}",
            None,
            "division overflow",
        ),
        (
            "mut uint8 n=128;byte b=1;n<<=b;return widen(n);",
            None,
            "left shift overflow",
        ),
        (
            "uint8 n=0;byte b=8;return widen(n>>b);",
            None,
            "shift count out of range",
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
        let ir = ctl(&main);
        let ast = ctl(&fallback);
        assert_eq!(ir.status, ast.status, "{tail} {ir:?} {ast:?}");
        assert_eq!(ir.stdout, ast.stdout);
        assert_eq!(ir.stderr, ast.stderr);
        if let Some(value) = expected {
            assert!(ir.status.success(), "{tail} {ir:?}");
            assert_eq!(
                String::from_utf8_lossy(&ir.stdout).replace("\r\n", "\n"),
                format!("{value}\n")
            );
        } else {
            assert_eq!(ir.status.code(), Some(1), "{tail} {ir:?}");
            assert!(
                String::from_utf8_lossy(&ir.stderr).contains(trap),
                "{tail} {ir:?}"
            );
        }
    }
}

#[test]
fn controls_narrow_contexts_and_leaves_existing_profile_admission_unchanged() {
    for (input, message) in [
        (
            "int main(){byte b=256;return 0;}",
            "integer literal out of uint8 range",
        ),
        (
            "int main(){byte b=-1;return 0;}",
            "integer literal out of uint8 range",
        ),
        (
            "int8 get(){return -129;}int main(){return 0;}",
            "integer literal out of int8 range",
        ),
        (
            "int main(){uint16[1] a=[65536];return 0;}",
            "integer literal out of uint16 range",
        ),
        ("int main(){int8 a=1;int b=a;return b;}", "initializer b"),
        (
            "int main(){byte a=1;byte b=-a;return 0;}",
            "unary minus requires a signed number",
        ),
    ] {
        let error = check(input).unwrap_err();
        assert!(error.contains(message), "{error:?} lacked {message:?}");
    }
    assert!(check("int main(){byte low=0;uint8 alias=low;return 0;}").is_ok());
    assert!(
        check_deterministic("int main(){byte low=0;return 0;}")
            .unwrap_err()
            .contains("binding type")
    );
}
