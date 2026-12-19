//! Rust bootstrap build policy, shared by direct rustc and Cargo host builds.
use std::{ffi::OsString, process::Command};

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(super) enum Profile {
    Default,
    Debug,
    Speed,
    Size,
}

impl Profile {
    pub(super) fn select(args: &[OsString]) -> Result<(Self, &[OsString]), &'static str> {
        if args.first().is_none_or(|a| a != "--profile") {
            return Ok((Self::Default, args));
        }
        let profile = match args.get(1).and_then(|a| a.to_str()) {
            Some("debug") => Self::Debug,
            Some("speed") => Self::Speed,
            Some("size") => Self::Size,
            _ => return Err("--profile requires one of: debug, speed, size"),
        };
        Ok((profile, &args[2..]))
    }

    fn level(self) -> &'static str {
        match self {
            Self::Default => "1",
            Self::Debug => "0",
            Self::Speed => "3",
            Self::Size => "s",
        }
    }

    pub(super) fn rustc(self, cmd: &mut Command) {
        cmd.arg("-C").arg(format!("opt-level={}", self.level()));
        cmd.args(["-C", "overflow-checks=yes"]);
        if self != Self::Default {
            // Debug information, not debug-only execution semantics.
            cmd.args(["-C", "debug-assertions=no"]);
            cmd.args([
                "-C",
                if self == Self::Debug {
                    "debuginfo=2"
                } else {
                    "debuginfo=0"
                },
            ]);
            cmd.args([
                "-C",
                if self == Self::Size {
                    "strip=symbols"
                } else {
                    "strip=none"
                },
            ]);
        }
    }

    pub(super) fn cargo(self, cmd: &mut Command) {
        cmd.env("CARGO_PROFILE_RELEASE_OPT_LEVEL", self.level())
            .env("CARGO_PROFILE_RELEASE_OVERFLOW_CHECKS", "true");
        if self != Self::Default {
            cmd.env("CARGO_PROFILE_RELEASE_DEBUG_ASSERTIONS", "false")
                .env(
                    "CARGO_PROFILE_RELEASE_DEBUG",
                    if self == Self::Debug { "2" } else { "0" },
                )
                .env(
                    "CARGO_PROFILE_RELEASE_STRIP",
                    if self == Self::Size {
                        "symbols"
                    } else {
                        "none"
                    },
                );
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::{collections::BTreeMap, ffi::OsStr};

    #[test]
    fn native_and_host_profiles_agree_and_never_disable_overflow_checks() {
        for (profile, opt) in [
            (Profile::Default, "1"),
            (Profile::Debug, "0"),
            (Profile::Speed, "3"),
            (Profile::Size, "s"),
        ] {
            let mut rustc = Command::new("rustc");
            profile.rustc(&mut rustc);
            let flags = rustc
                .get_args()
                .map(|s| s.to_str().unwrap())
                .collect::<Vec<_>>();
            assert!(flags
                .windows(2)
                .any(|s| s == ["-C", &format!("opt-level={opt}")]));
            assert!(flags.windows(2).any(|s| s == ["-C", "overflow-checks=yes"]));
            let mut cargo = Command::new("cargo");
            profile.cargo(&mut cargo);
            let envs = cargo.get_envs().collect::<BTreeMap<_, _>>();
            assert_eq!(
                envs[OsStr::new("CARGO_PROFILE_RELEASE_OPT_LEVEL")],
                Some(OsStr::new(opt))
            );
            assert_eq!(
                envs[OsStr::new("CARGO_PROFILE_RELEASE_OVERFLOW_CHECKS")],
                Some(OsStr::new("true"))
            );
        }
    }
}
