#![forbid(unsafe_code)]
#[path = "support/temp_dir.rs"]
mod temp_dir;

use std::{fs, process::Command};

#[test]
fn cli_reports_actual_move_or_deferred_declaration_on_a_reachable_path() {
    let dir = temp_dir::reserve("dur-absence-origin");
    let file = dir.join("main.dur");
    let pre = "/* тест 🦀 */\r\nint take(own Bytes v){return 42;}\r\n";
    for (body, primary, related, code, label) in [
        ("mut own Bytes x=own_bytes(bytes_from_hex(\"2a\"));if(stop){int n=take(move x);}return take(move x);", "move x", "move x", "DUR-O001", "value moved here"),
        ("mut own Bytes x;if(stop){x=own_bytes(bytes_from_hex(\"2a\"));}return take(move x);", "move x", "x;", "DUR-O006", "declared without a value"),
        // The first move is killed by reinitialization. Only the later move is a cause.
        ("mut own Bytes x=own_bytes(bytes_from_hex(\"2a\"));int n=take(move x);x=own_bytes(bytes_from_hex(\"2a\"));int m=take(move  x);return take(move x);", "move x", "move  x", "DUR-O001", "value moved here"),
    ] {
        let source = format!("{pre} int choose(bool stop){{{body}}} int main(){{return choose(false);}}");
        fs::write(&file, &source).unwrap();
        let cli = |verb| Command::new(env!("CARGO_BIN_EXE_dur-next")).arg(verb).arg(&file).env("PATH", &dir).output().unwrap();
        let json = cli("check-json");
        let text = String::from_utf8(json.stdout).unwrap();
        assert_eq!(json.status.code(), Some(1), "{text}");
        assert!(text.contains(code), "{text}");
        let a = source.rfind(primary).unwrap();
        let b = source.find(related).unwrap();
        for (role, start, end) in [("primary", a, a+primary.len()), ("related", b, b+related.trim_end_matches(';').len())] {
            assert!(text.contains(&format!(r#""{role}":{{"file":"main.dur","start":{start},"end":{end}}}"#)), "{text}");
        }
        let plain = cli("check");
        assert_eq!(plain.status.code(), Some(1));
        assert!(String::from_utf8(plain.stderr).unwrap().contains(label));
    }
    fs::remove_dir_all(dir).unwrap();
}
