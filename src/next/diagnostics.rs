//! Dependency-free serialization of the stable check-json response.
//! Stages are assigned by the compiler, never inferred from message text.

use super::ast::TextRange;
use std::fmt::Write as _;
use std::sync::Arc;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(super) enum Stage {
    Project,
    Load,
    Type,
    Ownership,
    Profile,
    NativeIr,
}

impl Stage {
    const fn fields(self) -> (&'static str, &'static str) {
        match self {
            Self::Project => ("project", "DUR-E-PROJECT"),
            Self::Load => ("load", "DUR-E-LOAD"),
            Self::Type => ("type", "DUR-E-TYPE"),
            Self::Ownership => ("ownership", "DUR-E-OWNERSHIP"),
            Self::Profile => ("profile", "DUR-E-PROFILE"),
            Self::NativeIr => ("native-ir", "DUR-E-NATIVE-IR"),
        }
    }

    pub(super) fn failure(self, message: String) -> Failure {
        Failure {
            stage: self,
            message,
            locations: None,
            primary: None,
        }
    }
}

pub(super) struct PrimaryLocation {
    pub file: Arc<str>,
    pub range: TextRange,
}

pub(super) enum RelatedCause {
    LiveLoan,
    Move,
    Declaration,
}

pub(super) struct PairedLocations {
    pub file: Arc<str>,
    pub primary: TextRange,
    pub related: TextRange,
    pub cause: RelatedCause,
}

pub(super) struct Failure {
    stage: Stage,
    pub(super) message: String,
    pub(super) locations: Option<PairedLocations>,
    pub(super) primary: Option<PrimaryLocation>,
}

impl Failure {
    pub(super) fn human(mut self) -> String {
        if let Some(locations) = self.locations {
            let (access_label, cause_label) = match locations.cause {
                RelatedCause::LiveLoan => ("conflicting access", "live loan"),
                RelatedCause::Move => ("use after move", "value moved here"),
                RelatedCause::Declaration => ("use before initialization", "declared without a value"),
            };
            write!(
                self.message,
                "\n{}:{}..{}: {access_label}\n{}:{}..{}: {cause_label}",
                locations.file,
                locations.primary.start,
                locations.primary.end,
                locations.file,
                locations.related.start,
                locations.related.end,
            )
            .unwrap();
        }
        self.message
    }
}

/// Return one JSON document (without a line terminator) and whether checking passed.
pub(super) fn check_report(result: Result<(), Failure>) -> (String, bool) {
    match result {
        Ok(()) => success(),
        Err(failure) => error(
            &failure.message,
            Some(failure.stage),
            failure.locations.as_ref(),
            failure.primary.as_ref(),
        ),
    }
}

/// Render a caller-provided message without pretending it came from a DUR stage.
pub(super) fn legacy_report(result: Result<(), String>) -> (String, bool) {
    match result {
        Ok(()) => success(),
        Err(message) => error(&message, None, None, None),
    }
}

fn success() -> (String, bool) {
    (r#"{"ok":true,"diagnostic":null}"#.to_owned(), true)
}

fn error(
    message: &str,
    stage: Option<Stage>,
    locations: Option<&PairedLocations>,
    primary: Option<&PrimaryLocation>,
) -> (String, bool) {
    let mut out = String::from(r#"{"ok":false,"diagnostic":{"severity":"error","message":"#);
    append_json_string(&mut out, message);
    if let Some(stage) = stage {
        let (stage, code) = stage.fields();
        out.push_str(r#","stage":"#);
        append_json_string(&mut out, stage);
        out.push_str(r#","code":"#);
        append_json_string(&mut out, code);
    }
    if let Some(locs) = locations {
        out.push_str(r#","primary":"#);
        append_range(&mut out, &locs.file, locs.primary);
        out.push_str(r#","related":"#);
        append_range(&mut out, &locs.file, locs.related);
    } else if let Some(loc) = primary {
        out.push_str(r#","primary":"#);
        append_range(&mut out, &loc.file, loc.range);
    }
    out.push_str("}}");
    (out, false)
}

fn append_range(out: &mut String, file: &str, range: TextRange) {
    out.push_str(r#"{"file":"#);
    append_json_string(out, file);
    write!(out, r#","start":{},"end":{}}}"#, range.start, range.end).unwrap();
}

pub(super) fn append_json_string(out: &mut String, message: &str) {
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
    use super::{check_report, legacy_report, Stage};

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
            check_report(Err(Stage::Load.failure(String::new()))),
            (
                r#"{"ok":false,"diagnostic":{"severity":"error","message":"","stage":"load","code":"DUR-E-LOAD"}}"#.into(),
                false
            )
        );
    }

    #[test]
    fn controls_are_json_escapes_not_rust_debug_escapes() {
        let controls = (0u8..32).map(char::from).collect::<String>();
        let (doc, ok) = check_report(Err(Stage::Type.failure(controls)));
        assert!(!ok);
        assert_eq!(
            doc,
            concat!(
                r#"{"ok":false,"diagnostic":{"severity":"error","message":""#,
                r"\u0000\u0001\u0002\u0003\u0004\u0005\u0006\u0007\b\t\n\u000b\f\r\u000e\u000f",
                r"\u0010\u0011\u0012\u0013\u0014\u0015\u0016\u0017\u0018\u0019\u001a\u001b\u001c\u001d\u001e\u001f",
                r#"","stage":"type","code":"DUR-E-TYPE"}}"#
            )
        );
    }

    #[test]
    fn text_cannot_select_or_spoof_stage() {
        let (doc, ok) = check_report(Err(
            Stage::Project.failure(r#"DUR-E-OWNERSHIP","stage":"ownership"#.into())
        ));
        assert!(!ok);
        assert_eq!(
            doc,
            r#"{"ok":false,"diagnostic":{"severity":"error","message":"DUR-E-OWNERSHIP\",\"stage\":\"ownership","stage":"project","code":"DUR-E-PROJECT"}}"#,
        );
    }

    #[test]
    fn unicode_and_quotes_stay_data() {
        let msg = "путь: \"C:\\код\" / 🦀\u{0085}\u{2028}\u{2029}";
        let (doc, ok) = legacy_report(Err(msg.into()));
        assert!(!ok);
        assert_eq!(
            doc,
            r#"{"ok":false,"diagnostic":{"severity":"error","message":"путь: \"C:\\код\" / 🦀\u0085\u2028\u2029"}}"#
        );
    }
}
