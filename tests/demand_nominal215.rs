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
        let p = std::env::temp_dir().join(format!("dur-demand-{}-{nonce}", std::process::id()));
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
fn materializes_only_explicitly_referenced_nominal_instances() {
    let source = r#"
        struct Unused<T,U>{T a; U b;}
        struct Pair<T,U>{T a; U b;}
        enum Reply<T,U>{One(T), Two(U)}
        int main(){
            Pair<int,bool> p=Pair<int64,bool>{a:42,b:true};
            if(p.b){return p.a;}
            return 0;
        }
    "#;
    let generated = emit_rust(source).unwrap();
    let records = generated
        .lines()
        .filter(|line| line.starts_with("struct dur_ty_"))
        .count();
    let enums = generated
        .lines()
        .filter(|line| line.starts_with("enum dur_ty_"))
        .count();
    assert_eq!((records, enums), (1, 0), "{generated}");
    let error = check("struct Broken<T,U>{T a;} int main(){return 0;}").unwrap_err();
    assert!(
        error.contains("unused generic record type parameter"),
        "{error:?}"
    );
}

#[test]
fn unsigned_and_character_nominal_instances_work_across_scoped_modules() {
    let dir = Temp::new();
    let main = dir.0.join("main.dur");
    let api = dir.0.join("api.dur");
    fs::write(
        &api,
        r#"
        module api;
        pub struct Pair<T,U>{T value;U flag;}
        pub enum Value<T,U>{First(T), Second(U)}
        pub Pair<uint,char> packet(){
            uint number=42;
            return Pair<uint64,char>{value:number,flag:'*'};
        }
    "#,
    )
    .unwrap();
    fs::write(
        &main,
        r#"
        module app scoped;import api;
        int main(){
            api.Pair<uint64,char> data=api.packet();
            api.Value<uint,char> cell=api.Value<uint64,char>::Second(data.flag);
            match(cell){
                api.Value<uint,char>::First(value)=>{return -1;},
                api.Value<uint64,char>::Second(c)=>{return char_code_point(c);}
            }
        }
    "#,
    )
    .unwrap();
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
    let base =
        "struct Box<T>{T item;}int main(){uint n=42;Box<uint64> cell=Box<uint>{item:n};return 0;}";
    assert!(check(base).is_ok(), "{:?}", check(base));
    let bad =
        "struct Box<T>{T item;}int main(){uint n=42;Box<char> cell=Box<uint>{item:n};return 0;}";
    assert!(check(bad).unwrap_err().contains("type mismatch"));
}
