#![forbid(unsafe_code)]

#[path = "support/temp_dir.rs"]
mod temp_dir;

use std::{fs, path::PathBuf, process::Command};

struct Fixture(PathBuf);

impl Drop for Fixture {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

#[test]
fn scoped_modifiers_preserve_private_resolution_and_propagation_order() {
    let dir = Fixture(temp_dir::reserve("dur-scoped-propagation-order"));
    fs::create_dir(dir.0.join("lib")).unwrap();
    let main = dir.0.join("main.dur");
    let lib = dir.0.join("lib/math.dur");
    let entry = r#"module app scoped;
import lib.math;
int adjust(int x){return -7;}
int main(){
    match(lib.math.choose(Option<int>::None,Option<int>::Some(80),0)){
        Option::Some(n)=>{return -21;}, _=>{}
    }
    match(lib.math.choose(Option<int>::Some(40),Option<int>::None,0)){
        Option::Some(n)=>{return -22;}, _=>{}
    }
    match(lib.math.choose(Option<int>::Some(-5),Option<int>::Some(41),1)){
        Option::Some(n)=>{return n;}, _=>{return -23;}
    }
}
"#;
    let helper = "private /* comment */ pure int adjust(int x){return x+1;}";
    let modifiers = "pure /* comment */ pub";
    let library = format!(
        r#"module lib.math;
{helper}
{modifiers} Option<int> choose(Option<int> a, Option<int> b, int divisor) {{
    match(array_get([a?,b?],1/divisor)){{
        Option::Some(n)=>{{return Option<int>::Some(adjust(n));}},
        _=>{{return Option<int>::Some(-100);}}
    }}
}}
"#
    );
    fs::write(&main, entry).unwrap();
    fs::write(&lib, &library).unwrap();
    let cli = |verb: &str| {
        Command::new(env!("CARGO_BIN_EXE_dur-next"))
            .arg(verb)
            .arg(&main)
            .output()
            .unwrap()
    };

    let checked = cli("check-json");
    assert_eq!(checked.status.code(), Some(0), "{checked:?}");
    assert_eq!(checked.stdout, b"{\"ok\":true,\"diagnostic\":null}\n");
    assert!(checked.stderr.is_empty(), "{checked:?}");

    let plan = cli("plan-native-json");
    assert_eq!(plan.status.code(), Some(0), "{plan:?}");
    assert!(plan.stderr.is_empty(), "{plan:?}");
    let json = std::str::from_utf8(&plan.stdout).unwrap();
    assert!(
        json.contains(
            r#""name":"__dur_module_6c69622e6d617468_63686f6f7365","lowering":"verified-ir","reason":null"#
        ),
        "{json}"
    );

    // A missing value at either array position must bypass the index's
    // division-by-zero. The successful path must call the library helper.
    let run = cli("run");
    assert_eq!(run.status.code(), Some(0), "{run:?}");
    assert_eq!(run.stdout, b"42\n");
    assert!(run.stderr.is_empty(), "{run:?}");

    let reject = |file: &str, message: &str| {
        let out = cli("check-json");
        assert_eq!(out.status.code(), Some(1), "{out:?}");
        assert!(out.stderr.is_empty(), "{out:?}");
        let json = std::str::from_utf8(&out.stdout).unwrap();
        assert!(json.starts_with(r#"{"ok":false,"diagnostic":"#), "{json}");
        assert!(json.contains(r#""code":"DUR-E-LOAD""#), "{json}");
        assert!(json.contains(&format!(r#""primary":{{"file":"{file}","#)), "{json}");
        assert!(json.contains(message), "{json}");
    };
    fs::write(&main, entry.replace("return n;", "return lib.math.adjust(n);")).unwrap();
    reject("main.dur", "function 'lib.math.adjust' is private");
    fs::write(&main, entry).unwrap();

    for (from, to, reason) in [
        (modifiers, "pure pub private", "duplicate or conflicting visibility modifier"),
        (modifiers, "pure pub pure", "duplicate pure modifier"),
        (
            helper,
            "pure private struct Dummy { int x; } int adjust(int x){return x+1;}",
            "pure and explicit private modifiers require a function",
        ),
    ] {
        fs::write(&lib, library.replace(from, to)).unwrap();
        reject("lib/math.dur", reason);
    }
}
