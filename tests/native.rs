#[test]
fn native_roundtrip(){
 let dir=std::env::temp_dir().join(format!("dur-native-test-{}",std::process::id()));
 std::fs::create_dir(&dir).unwrap();
 let input=dir.join("input.dur");
 std::fs::write(&input,"int main(){int x=6;return x*7;}").unwrap();
 let output=dir.join("out");
 let status=std::process::Command::new(env!("CARGO_BIN_EXE_dur-native")).arg(&input).arg(&output).status().unwrap();
 assert!(status.success());
 let result=std::process::Command::new(output.join(if cfg!(windows){"program.exe"}else{"program"})).output().unwrap();
 assert!(result.status.success());
 assert_eq!(String::from_utf8(result.stdout).unwrap().trim(),"42");
 std::fs::remove_dir_all(dir).unwrap();
}
