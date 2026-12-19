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
        let p = std::env::temp_dir().join(format!("dur-tuple-{}-{nonce}", std::process::id()));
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
fn tuples_preserve_grouping_nesting_and_evaluation_order() {
    let source = r#"
        int tick(mut ref int cursor){*cursor=*cursor+1;return *cursor;}
        Tuple<Tuple<bool,int>,char> pick(){return ((true,39),'x');}
        int main(){
            mut int cursor=0;
            auto counted=(tick(mut ref cursor),tick(mut ref cursor));
            Tuple<Tuple<bool,int>,char> selected=pick();
            Tuple<int> only=(42,);
            if(selected.0.0&&selected.1=='x'&&only.0==42&&counted.0==1&&counted.1==2&&cursor==2){
                return (selected.0.1)+counted.0+counted.1;
            }
            return 0;
        }
    "#;
    assert!(check(source).is_ok(), "{:?}", check(source));
    assert!(check_deterministic(source).is_err());
    let dir = Temp::new();
    let main = dir.0.join("main.dur");
    fs::write(&main, source).unwrap();
    let result = Command::new(env!("CARGO_BIN_EXE_dur-next"))
        .arg("run")
        .arg(&main)
        .output()
        .unwrap();
    assert!(result.status.success(), "{result:?}");
    assert_eq!(
        String::from_utf8_lossy(&result.stdout).replace("\r\n", "\n"),
        "42\n"
    );
    let good = "int main(){Tuple<int,bool> a=(40,true);Tuple<int,bool> b=a;if(b.1){return b.0+2;}return 0;}";
    assert!(check(good).is_ok(), "{:?}", check(good));
}

#[test]
fn tuple_arity_member_type_and_bounds_are_not_approximated() {
    for (input, message) in [
        (
            "int main(){Tuple<int,bool> a=(true,1);return 0;}",
            "initializer a",
        ),
        ("int main(){Tuple<int> a=(1);return 0;}", "initializer a"),
        ("int main(){Tuple<int> a=(1,);return a.1;}", "out of bounds"),
        ("int main(){Tuple<int> a=(1,);return a.8;}", "0 to 7"),
        (
            "int main(){int a=1;return a.0;}",
            "numeric projection requires a Tuple",
        ),
        (
            "int main(){auto a=(1,2,3,4,5,6,7,8,9);return 0;}",
            "exceeds 8",
        ),
        (
            "int main(){auto a=(own_bytes(bytes_from_utf8(\"x\")),true);return 0;}",
            "bounded Copy",
        ),
    ] {
        let error = check(input).unwrap_err();
        assert!(error.contains(message), "{error:?} lacked {message:?}");
    }
}
