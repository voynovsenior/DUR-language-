//! Host selection and compiler-provided native link arguments for C ABI v1.

pub(super) fn host_target() -> Option<&'static str> {
    match (std::env::consts::OS, std::env::consts::ARCH) {
        ("linux", "x86_64") if cfg!(target_env = "gnu") => Some("x86_64-unknown-linux-gnu"),
        ("macos", "aarch64") => Some("aarch64-apple-darwin"),
        ("macos", "x86_64") => Some("x86_64-apple-darwin"),
        _ => None,
    }
}

/// The rustc book documents the `native-static-libs:` diagnostic emitted by
/// `--print=native-static-libs`. Preserve the exact argument order (including
/// duplicates). Only unquoted, whitespace-delimited tokens are supported by
/// this profile: never guess how a surprising compiler string should be parsed.
pub(super) fn link_response(stderr: &str) -> Result<String, &'static str> {
    let mut notes = stderr.lines().filter_map(|line| {
        let line = line.trim();
        line.strip_prefix("note: ")
            .unwrap_or(line)
            .strip_prefix("native-static-libs:")
    });
    let flags = notes
        .next()
        .ok_or("rustc did not report native-static-libs")?;
    if notes.next().is_some() {
        return Err("rustc reported multiple native-static-libs lists");
    }
    let mut args = flags.split_ascii_whitespace().peekable();
    if args.peek().is_none() {
        return Err("rustc reported an empty native-static-libs list");
    }
    let mut response = String::new();
    for arg in args {
        if !arg.bytes().all(|b| {
            b.is_ascii_alphanumeric() || matches!(b, b'-' | b'_' | b'.' | b'/' | b',' | b'+' | b'=')
        }) {
            return Err("rustc reported an unsupported native linker argument");
        }
        response.push_str(arg);
        response.push('\n');
    }
    Ok(response)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn ordered_link_arguments_include_framework_names_and_repeated_libraries() {
        assert_eq!(
            link_response("note: preceding diagnostic\nnote: native-static-libs: -lSystem -framework CoreFoundation -lSystem\n"),
            Ok("-lSystem\n-framework\nCoreFoundation\n-lSystem\n".to_owned()),
        );
        assert_eq!(
            link_response("native-static-libs: -lgcc_s -lpthread -lc\r\n"),
            Ok("-lgcc_s\n-lpthread\n-lc\n".to_owned()),
        );
    }

    #[test]
    fn does_not_guess_missing_ambiguous_or_nested_response_arguments() {
        for report in [
            "",
            "note: native-static-libs:",
            "note: native-static-libs: -lc\nnote: native-static-libs: -lm",
            "note: native-static-libs: @nested-file",
            "note: native-static-libs: -L\"path with space\" -lc",
        ] {
            assert!(link_response(report).is_err(), "{report}");
        }
    }
}
