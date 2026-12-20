#![forbid(unsafe_code)]
#[path = "support/temp_dir.rs"]
mod temp_dir;
use durc::next::{check, check_deterministic};
use std::fs;
use std::process::Command;

#[test]
fn utf8_text_composition_uses_scalar_offsets_and_enforces_the_byte_budget() {
    let good = r#"
        int main(){
            string left="A🦀";
            string text=text_concat(left,"e\u{301}");
            if(!text_starts_with(text,left)||!text_ends_with(text,"\u{301}")){return 0;}
            match(text_find(text,"é")){Option::Some(_)=>{return 0;},Option::None=>{}}
            match(text_find(text,"e\u{301}")){
                Option::Some(offset)=>{return 40+offset;},
                Option::None=>{return 0;}
            }
        }
    "#;
    let limit = r#"
        int main(){
            mut string value="x";
            for(int i in 0..21){value=text_concat(value,value);}
            return text_len(value);
        }
    "#;
    let work_limit = r#"
        int main(){
            mut string value="x";
            for(int i in 0..20){value=text_concat(value,value);}
            for(int i in 0..40){if(!text_starts_with(value,"x")){return 0;}}
            return text_len(value);
        }
    "#;
    assert!(check_deterministic(good).is_err());
    let dir = temp_dir::reserve("dur-text-compose");
    let mut cases = Vec::new();
    let mut command = Command::new(env!("CARGO_BIN_EXE_dur-next"));
    command.args(["build-batch", "--profile", "speed"]);
    for (name, source, code, stdout, stderr) in [
        ("good", good, 0, "42\n", ""),
        ("limit", limit, 1, "", "DUR runtime error: value exceeds 1 MiB\n"),
        ("work", work_limit, 1, "", "DUR runtime error: text operation byte budget\n"),
    ] {
        assert!(check(source).is_ok(), "{:?}", check(source));
        let input = dir.join(format!("{name}.dur"));
        let output = dir.join(if cfg!(windows) { format!("{name}.exe") } else { name.into() });
        fs::write(&input, source).unwrap();
        command.arg(&input).arg(&output);
        cases.push((output, code, stdout, stderr));
    }
    let built = command.output().unwrap();
    assert!(built.status.success() && built.stderr.is_empty(), "{built:?}");
    for (output, code, stdout, stderr) in cases {
        let run = Command::new(output).output().unwrap();
        assert_eq!(run.status.code(), Some(code), "{run:?}");
        assert_eq!(String::from_utf8_lossy(&run.stdout).replace("\r\n", "\n"), stdout);
        assert_eq!(String::from_utf8_lossy(&run.stderr).replace("\r\n", "\n"), stderr);
    }
    fs::remove_dir_all(dir).unwrap();
}
