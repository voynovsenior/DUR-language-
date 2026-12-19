//! Dependency-free serialization of the stable check-json response.
//! Only the diagnostic message the checker actually returned is reported.

/// Return one JSON document (without a line terminator) and whether checking passed.
pub(super) fn check_report(result: Result<(), String>) -> (String, bool) {
    match result {
        Ok(()) => (r#"{"ok":true,"diagnostic":null}"#.to_owned(), true),
        Err(message) => {
            let mut out =
                String::from(r#"{"ok":false,"diagnostic":{"severity":"error","message":"#);
            append_json_string(&mut out, &message);
            out.push_str("}}");
            (out, false)
        }
    }
}

fn append_json_string(out: &mut String, message: &str) {
    const HEX: &[u8; 16] = b"0123456789abcdef";
    out.push('"');
    for ch in message.chars() {
        match ch {
            '"' => out.push_str(r#"\""#),
            '\\' => out.push_str(r"\\"),
            '\u{0008}' => out.push_str(r"\b"),
            '\u{000C}' => out.push_str(r"\f"),
            '\n' => out.push_str(r"\n"),
            '\r' => out.push_str(r"\r"),
            '\t' => out.push_str(r"\t"),
            '\u{0000}'..='\u{001f}' => {
                let b = ch as usize;
                out.push_str(r"\u00");
                out.push(HEX[b >> 4] as char);
                out.push(HEX[b & 0x0f] as char);
            }
            // Also preserve one visual line for consumers that split on Unicode separators.
            '\u{0085}' => out.push_str(r"\u0085"),
            '\u{2028}' => out.push_str(r"\u2028"),
            '\u{2029}' => out.push_str(r"\u2029"),
            _ => out.push(ch),
        }
    }
    out.push('"');
}

#[cfg(test)]
mod tests {
    use super::check_report;

    #[test]
    fn success_has_only_the_documented_fields() {
        assert_eq!(
            check_report(Ok(())),
            (r#"{"ok":true,"diagnostic":null}"#.into(), true)
        );
    }

    #[test]
    fn empty_error_is_not_success() {
        assert_eq!(
            check_report(Err(String::new())),
            (
                r#"{"ok":false,"diagnostic":{"severity":"error","message":""}}"#.into(),
                false
            )
        );
    }

    #[test]
    fn controls_are_json_escapes_not_rust_debug_escapes() {
        let controls = (0u8..32).map(char::from).collect::<String>();
        let (doc, ok) = check_report(Err(controls));
        assert!(!ok);
        assert_eq!(
            doc,
            concat!(
                r#"{"ok":false,"diagnostic":{"severity":"error","message":""#,
                r"\u0000\u0001\u0002\u0003\u0004\u0005\u0006\u0007\b\t\n\u000b\f\r\u000e\u000f",
                r"\u0010\u0011\u0012\u0013\u0014\u0015\u0016\u0017\u0018\u0019\u001a\u001b\u001c\u001d\u001e\u001f",
                r#""}}"#
            )
        );
    }

    #[test]
    fn unicode_and_quotes_stay_data() {
        let msg = "путь: \"C:\\код\" / 🦀\u{0085}\u{2028}\u{2029}";
        let (doc, ok) = check_report(Err(msg.into()));
        assert!(!ok);
        assert_eq!(
            doc,
            r#"{"ok":false,"diagnostic":{"severity":"error","message":"путь: \"C:\\код\" / 🦀\u0085\u2028\u2029"}}"#
        );
    }
}
