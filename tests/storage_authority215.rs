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
        let p = std::env::temp_dir().join(format!("dur-authority-{}-{nonce}", std::process::id()));
        fs::create_dir(&p).unwrap();
        Self(p)
    }
}
impl Drop for Temp {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

const SOURCE: &str = r#"
struct Reader{StorageReadCap authority;}
BytesResult read(Reader reader, string key){return storage_read_with(reader.authority,key);}
int main(){
    match(storage_read_cap()){
        Option::None=>{return 8;},
        Option::Some(cap)=>{
            Reader reader=Reader{authority:cap};
            BytesResult good=read(reader,"allowed");
            BytesResult absent=read(reader,"missing");
            if(!bytes_result_ok(good) || bytes_result_ok(absent)){return 5;}
            return bytes_get(bytes_result_or(good,bytes_from_utf8("")),0);
        }
    }
}
"#;

#[test]
fn configured_host_issues_an_opaque_explicit_read_authority() {
    assert!(check(SOURCE).is_ok(), "{:?}", check(SOURCE));
    assert!(check_deterministic(SOURCE).is_err());
    let dir = Temp::new();
    let fixture = dir.0.join("main.dur");
    let store = dir.0.join("store");
    fs::create_dir(&store).unwrap();
    fs::write(store.join("allowed"), [42]).unwrap();
    fs::write(&fixture, SOURCE).unwrap();
    for (enabled, stdout) in [(false, b"8\n".as_slice()), (true, b"42\n".as_slice())] {
        let mut command = Command::new(env!("CARGO_BIN_EXE_dur-next"));
        command
            .env_remove("DUR_STORAGE_ROOT")
            .env_remove("DUR_NET_ADDR")
            .arg("run")
            .arg(&fixture);
        if enabled {
            command.env("DUR_STORAGE_ROOT", &store);
        }
        let result = command.output().unwrap();
        assert!(result.status.success(), "{result:?}");
        assert_eq!(result.stdout, stdout);
        assert!(result.stderr.is_empty(), "{result:?}");
    }
    assert_eq!(fs::read(store.join("allowed")).unwrap(), [42]);
    assert!(!store.join("missing").exists());
}

#[test]
fn authority_is_neither_a_serializable_value_nor_a_pure_operation() {
    for (source, expected) in [
        (
            "int main(){StorageReadCap cap=0;return 0;}",
            "initializer cap",
        ),
        (
            "int main(){StorageReadCap cap=StorageReadCap{};return 0;}",
            "expected expression",
        ),
        (
            "int main(){BytesResult x=storage_read_with(bytes_from_utf8(\"payload\"),\"allowed\");return 0;}",
            "storage_read_with argument 1",
        ),
        (
            "pure Option<StorageReadCap> grant(){return storage_read_cap();}int main(){return 0;}",
            "storage authority acquisition",
        ),
        (
            "BytesResult read(StorageReadCap cap){return storage_read_with(cap,\"allowed\");}pure BytesResult indirect(StorageReadCap cap){return read(cap);}int main(){return 0;}",
            "storage read",
        ),
    ] {
        let error = check(source).unwrap_err();
        assert!(
            error.contains(expected),
            "{error:?} did not identify {expected:?}"
        );
    }
}
