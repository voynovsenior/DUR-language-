//! Host selection and compiler-provided native link arguments for C ABI v1.

#[derive(Clone, Copy, PartialEq, Eq)]
pub(super) enum Target {
    LinuxX64Gnu,
    MacArm64,
    MacX64,
    WindowsX64Msvc,
}

impl Target {
    pub(super) fn host() -> Option<Self> {
        match (std::env::consts::OS, std::env::consts::ARCH) {
            ("linux", "x86_64") if cfg!(target_env = "gnu") => Some(Self::LinuxX64Gnu),
            ("macos", "aarch64") => Some(Self::MacArm64),
            ("macos", "x86_64") => Some(Self::MacX64),
            ("windows", "x86_64") if cfg!(target_env = "msvc") => Some(Self::WindowsX64Msvc),
            _ => None,
        }
    }

    pub(super) fn triple(self) -> &'static str {
        match self {
            Self::LinuxX64Gnu => "x86_64-unknown-linux-gnu",
            Self::MacArm64 => "aarch64-apple-darwin",
            Self::MacX64 => "x86_64-apple-darwin",
            Self::WindowsX64Msvc => "x86_64-pc-windows-msvc",
        }
    }

    pub(super) fn archive(self, stem: &str) -> String {
        match self {
            Self::WindowsX64Msvc => format!("{stem}.lib"),
            _ => format!("lib{stem}.a"),
        }
    }

    fn accepts_link_arg(self, arg: &str) -> bool {
        if self == Self::WindowsX64Msvc {
            // The pinned rustc reports bare SDK libraries and the dynamic
            // CRT directive. No switches, filesystem paths or nested files.
            return arg.eq_ignore_ascii_case("/defaultlib:msvcrt")
                || arg.rsplit_once('.').is_some_and(|(stem, suffix)| {
                    suffix.eq_ignore_ascii_case("lib")
                        && stem
                            .as_bytes()
                            .first()
                            .is_some_and(u8::is_ascii_alphanumeric)
                        && stem
                            .bytes()
                            .all(|b| b.is_ascii_alphanumeric() || matches!(b, b'_' | b'-'))
                });
        }
        arg.bytes().all(|b| {
            b.is_ascii_alphanumeric() || matches!(b, b'-' | b'_' | b'.' | b'/' | b',' | b'+' | b'=')
        })
    }
}

/// The rustc book documents the `native-static-libs:` diagnostic emitted by
/// `--print=native-static-libs`. Preserve the exact argument order (including
/// duplicates). Only unquoted, whitespace-delimited tokens are supported by
/// this profile: never guess how a surprising compiler string should be parsed.
pub(super) fn link_response(target: Target, stderr: &str) -> Result<String, &'static str> {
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
        if !target.accepts_link_arg(arg) {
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
            link_response(Target::MacArm64, "note: preceding diagnostic\nnote: native-static-libs: -lSystem -framework CoreFoundation -lSystem\n"),
            Ok("-lSystem\n-framework\nCoreFoundation\n-lSystem\n".to_owned()),
        );
        assert_eq!(
            link_response(
                Target::LinuxX64Gnu,
                "native-static-libs: -lgcc_s -lpthread -lc\r\n"
            ),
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
            assert!(
                link_response(Target::LinuxX64Gnu, report).is_err(),
                "{report}"
            );
        }
    }
    #[test]
    fn windows_supports_only_bare_native_libraries_and_the_dynamic_crt() {
        let target = Target::WindowsX64Msvc;
        assert_eq!(target.triple(), "x86_64-pc-windows-msvc");
        assert_eq!(target.archive("dur_abi_v1_demo"), "dur_abi_v1_demo.lib");
        let text = concat!(
            "note: native-static-libs: kernel32.lib ntdll.lib userenv.lib ",
            "ws2_32.lib dbghelp.lib synchronization.lib /defaultlib:msvcrt\r\n"
        );
        assert_eq!(
            link_response(target, text).unwrap(),
            "kernel32.lib\nntdll.lib\nuserenv.lib\nws2_32.lib\ndbghelp.lib\nsynchronization.lib\n/defaultlib:msvcrt\n"
        );
        for arg in [
            "@nested.rsp",
            r"/libpath:C:\sdk",
            "/defaultlib:libcmt",
            "/nodefaultlib",
            "/out:extra.exe",
            "../kernel32.lib",
            "-kernel32.lib",
            "\"kernel32.lib\"",
            r"C:\sdk\kernel32.lib",
        ] {
            assert!(
                link_response(target, &format!("native-static-libs: {arg}")).is_err(),
                "{arg}"
            );
        }
    }
}
