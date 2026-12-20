#![forbid(unsafe_code)]

#[path = "support/temp_dir.rs"]
mod temp_dir;
use durc::next::{check, format_source};
use std::fs;
use std::path::PathBuf;
use std::process::Command;

struct Temp(PathBuf);
impl Temp {
    fn new() -> Self {
        Self(temp_dir::reserve("dur-format"))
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

#[test]
fn scoped_headers_bodies_and_formatter_share_exact_comment_boundaries() {
    let dir = Temp::new();
    let source = dir.0.join("main.dur");
    fs::create_dir(dir.0.join("lib")).unwrap();
    fs::write(
        dir.0.join("lib/math.dur"),
        "module/* imported */lib.math;pub int value(){return 21;}",
    )
    .unwrap();
    fs::write(
        dir.0.join("dur.project"),
        "name=comment_probe\nversion=1.0.0\nentry=main.dur\n",
    )
    .unwrap();
    let program = concat!(
        "  /// лексика  \t\r\n",
        "// still comment\rimport ignored;\u{2028}still ignored\r\n",
        "  module/**/app /* outer /* not nested */ scoped; \r\n",
        "  import lib/* dot */.// split on LF, not CR\rignored\r\n",
        "      math;   \r\n",
        "  int main(){\r\n",
        "    mut int n=lib.math.value(); \r\n",
        "    n/* not an operator */<<=1;\r\n",
        "    char slash='/'; string literal=\"/*not docs*/  \";\r\n",
        "    return n;   \r\n",
        "  }  \r\n",
        "  /// EOF docs  \t"
    );
    let formatted = format_source(program).unwrap();
    assert!(formatted.contains("// split on LF, not CR\rignored\r\n"));
    assert!(formatted.contains("/* outer /* not nested */"));
    assert!(formatted.contains("\"/*not docs*/  \""));
    assert!(formatted.ends_with("/// EOF docs  \t"));
    assert_eq!(format_source(&formatted).unwrap(), formatted);
    let check = |args: &[&str]| {
        Command::new(env!("CARGO_BIN_EXE_dur-next"))
            .current_dir(&dir.0)
            .env("PATH", dir.0.join("empty-tools"))
            .args(args)
            .output()
            .unwrap()
    };
    for text in [program, &formatted] {
        fs::write(&source, text).unwrap();
        for args in [
            &["check-json", "main.dur"][..],
            &["package", "check-json", "."][..],
        ] {
            let out = check(args);
            assert!(out.status.success(), "{out:?}");
            assert_eq!(
                out.stdout, b"{\"ok\":true,\"diagnostic\":null}\n",
                "{out:?}"
            );
            assert!(out.stderr.is_empty(), "{out:?}");
        }
    }

    for text in [
        "/// предисловие\r\n/* EOF",
        "module app;\r\nimport lib./* EOF",
        "int main(){\r\n    char c='я'; /* EOF",
    ] {
        let start = text.find("/*").unwrap();
        let fmt_error = format_source(text).unwrap_err();
        assert_eq!(
            fmt_error,
            format!("byte {start}: unterminated block comment")
        );
        fs::write(&source, text).unwrap();
        for args in [
            &["check-json", "main.dur"][..],
            &["package", "check-json", "."][..],
        ] {
            let out = check(args);
            assert_eq!(out.status.code(), Some(1), "{out:?}");
            assert!(out.stderr.is_empty(), "{out:?}");
            let json = String::from_utf8(out.stdout).unwrap();
            assert!(json.contains(&format!("main.dur: {fmt_error}")), "{json}");
            assert!(
                json.contains(&format!(
                    r#""file":"main.dur","start":{start},"end":{}"#,
                    start + 1
                )),
                "{json}"
            );
        }
    }
}
