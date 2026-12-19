#![forbid(unsafe_code)]
use durc::next::{check, format_source};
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
        let p = std::env::temp_dir().join(format!("dur-format-{}-{nonce}", std::process::id()));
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
fn layout_preserves_crlf_comment_bytes_and_the_original_operator_tokens() {
    let source = concat!(
        "  /// docs  \t\r\n",
        "  int main(){    \r\n",
        "\t  /* keep {\r\n",
        "\t  spaces } \r\n",
        " */   \r\n",
        "  string literal=\"/*not docs*/ {\\\"}\";   \r\n",
        "  char escape='\\\'';   \r\n",
        "  if(((1<<5)|10)==42){ \r\n",
        "\treturn 42;   \r\n",
        "     } else {\r\n",
        "\treturn 0; // keep  \t\r\n",
        "      }\r\n",
        "    }",
    );
    let formatted = format_source(source).unwrap();
    let expected = concat!(
        "/// docs  \t\r\n",
        "int main(){\r\n",
        "    /* keep {\r\n",
        "\t  spaces } \r\n",
        " */   \r\n",
        "    string literal=\"/*not docs*/ {\\\"}\";\r\n",
        "    char escape='\\\'';\r\n",
        "    if(((1<<5)|10)==42){\r\n",
        "        return 42;\r\n",
        "    } else {\r\n",
        "        return 0; // keep  \t\r\n",
        "    }\r\n",
        "}",
    );
    assert_eq!(formatted, expected);
    assert!(check(source).is_ok(), "{:?}", check(source));
    assert!(check(&formatted).is_ok());
    assert_eq!(format_source(&formatted).unwrap(), formatted);
    assert_eq!(
        format_source("int main(){\n\n   \t\nreturn 42;\n}").unwrap(),
        "int main(){\n\n\n    return 42;\n}"
    );
    let runnable = " int main() {\n    mut int i=21;\n i<<=1;\n return i;  \n}\n";
    assert!(check(runnable).is_ok());
    assert!(check(&format_source(runnable).unwrap()).is_ok());
    assert!(format_source("int main(){/* not closed").is_err());
    assert!(
        format_source(&"{".repeat(65))
            .unwrap_err()
            .contains("brace nesting limit")
    );
}

#[test]
fn cli_formats_without_overwriting_and_check_mode_detects_changes() {
    let dir = Temp::new();
    let source = dir.0.join("main.dur");
    let original = "int main(){\n \t return 42;  \n  }\n";
    fs::write(&source, original).unwrap();
    let run = |verify: bool| {
        let mut command = Command::new(env!("CARGO_BIN_EXE_dur-next"));
        command.env("PATH", dir.0.join("not-installed")).arg("fmt");
        if verify {
            command.arg("--check");
        }
        command.arg(&source).output().unwrap()
    };
    let failed = run(true);
    assert!(!failed.status.success(), "{failed:?}");
    assert!(String::from_utf8_lossy(&failed.stderr).contains("formatting differs"));
    assert!(failed.stdout.is_empty());
    let shown = run(false);
    assert!(shown.status.success(), "{shown:?}");
    assert_eq!(shown.stdout, b"int main(){\n    return 42;\n}\n");
    assert_eq!(fs::read_to_string(&source).unwrap(), original);
    fs::write(&source, &shown.stdout).unwrap();
    let verified = run(true);
    assert!(verified.status.success(), "{verified:?}");
    assert!(verified.stdout.is_empty() && verified.stderr.is_empty());
}
