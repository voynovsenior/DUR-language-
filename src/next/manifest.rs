//! Small local-package entrypoint manifest. Metadata does not resolve or fetch
//! dependencies. Like the source loader, this is for a stable directory, not
//! a sandbox against concurrent changes to the filesystem.
use std::fs;
use std::io::Read;
use std::path::{Path, PathBuf};

const MANIFEST: &str = "dur.project";
const MAX_MANIFEST_BYTES: usize = 8192;

fn edge_space(s: &str) -> &str {
    s.trim_matches(|c: char| c.is_ascii_whitespace())
}

fn valid_name(s: &str) -> bool {
    (1..=64).contains(&s.len())
        && s.as_bytes()[0].is_ascii_alphabetic()
        && s.bytes()
            .all(|b| b.is_ascii_alphanumeric() || matches!(b, b'_' | b'-'))
}

fn valid_version(s: &str) -> bool {
    let mut parts = s.split('.');
    (0..3).all(|_| {
        parts.next().is_some_and(|p| {
            !p.is_empty()
                && (p.len() == 1 || !p.starts_with('0'))
                && p.bytes().all(|b| b.is_ascii_digit())
        })
    }) && parts.next().is_none()
}

fn valid_entry(s: &str) -> bool {
    let Some(stem) = s.strip_suffix(".dur") else {
        return false;
    };
    // ASCII and the basename cap keep this portable. In particular there are
    // no path separators, drive prefixes, stream names or trailing spaces.
    if !(1..=251).contains(&stem.len())
        || !stem
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || matches!(b, b'_' | b'-' | b'.'))
        || stem.starts_with('.')
        || stem.ends_with('.')
    {
        return false;
    }
    // Win32 checks the part before the first dot even if followed by an
    // extension. ASCII validation above also rules out superscript variants.
    let lead = stem
        .split('.')
        .next()
        .unwrap_or_default()
        .to_ascii_uppercase();
    !matches!(lead.as_str(), "CON" | "NUL" | "AUX" | "PRN")
        && !["COM", "LPT"].iter().any(|prefix| {
            lead.strip_prefix(prefix)
                .is_some_and(|suffix| suffix.len() == 1 && suffix.as_bytes()[0].is_ascii_digit())
        })
}

fn parse(s: &str) -> Result<&str, String> {
    let (mut name, mut version, mut entry) = (None, None, None);
    for (i, line) in s.lines().enumerate() {
        let line = edge_space(line);
        if line.is_empty() || line.starts_with('#') {
            continue;
        }
        let line_number = i + 1;
        let err = |cause| format!("line {line_number}: {cause}");
        let (key, value) = line
            .split_once('=')
            .ok_or_else(|| err("expected key = value"))?;
        let key = edge_space(key);
        let value = edge_space(value);
        let (slot, valid, expectation): (&mut Option<&str>, fn(&str) -> bool, &str) = match key {
            "name" => (&mut name, valid_name, "name must start with an ASCII letter and contain 1..64 ASCII letters, digits, '_' or '-'"),
            "version" => (&mut version, valid_version, "version must be X.Y.Z (decimal, no leading zeros, no suffixes)"),
            "entry" => (&mut entry, valid_entry, "entry must be one portable, non-device .dur filename in the package directory"),
            _ => return Err(err("unknown manifest field (expected name, version or entry)")),
        };
        if slot.is_some() {
            return Err(format!("line {line_number}: duplicate {key} field"));
        }
        if !valid(value) {
            return Err(err(expectation));
        }
        *slot = Some(value);
    }
    name.ok_or("missing name field")?;
    version.ok_or("missing version field")?;
    entry.ok_or_else(|| "missing entry field".into())
}

fn redirect(m: &fs::Metadata) -> bool {
    #[cfg(windows)]
    {
        use std::os::windows::fs::MetadataExt;
        // Reject reparse points, including directory junctions.
        m.file_attributes() & 0x400 != 0
    }
    #[cfg(not(windows))]
    {
        m.file_type().is_symlink()
    }
}

fn metadata(path: &Path) -> Result<fs::Metadata, String> {
    let meta = fs::symlink_metadata(path).map_err(|e| format!("{}: {e}", path.display()))?;
    if redirect(&meta) {
        return Err(format!(
            "{}: symlinks and reparse points are not package files",
            path.display()
        ));
    }
    Ok(meta)
}

fn direct_file(root: &Path, filename: &str) -> Result<PathBuf, String> {
    let path = root.join(filename);
    if !metadata(&path)?.is_file() {
        return Err(format!("{}: expected a regular file", path.display()));
    }
    let full = path
        .canonicalize()
        .map_err(|e| format!("{}: {e}", path.display()))?;
    if full.parent() != Some(root) {
        return Err(format!(
            "{}: file is not directly inside the package directory",
            path.display()
        ));
    }
    Ok(full)
}

/// Resolve the checked local entry path used by the normal DUR project loader.
pub(super) fn entry(directory: &Path) -> Result<PathBuf, String> {
    if directory.as_os_str().is_empty() {
        return Err("expected a package directory".into());
    }
    // Strip redundant terminal separators and dots before inspecting the final
    // path node. Parents may be system links (e.g. /var on macOS); the
    // canonical directory explicitly selected by the caller is the boundary.
    let directory: PathBuf = directory.components().collect();
    if !metadata(&directory)?.is_dir() {
        return Err(format!(
            "{}: expected a package directory",
            directory.display()
        ));
    }
    let root = directory
        .canonicalize()
        .map_err(|e| format!("{}: {e}", directory.display()))?;
    let manifest = direct_file(&root, MANIFEST)?;
    let fail = |e: &dyn std::fmt::Display| format!("{}: {e}", manifest.display());
    let file = fs::File::open(&manifest).map_err(|e| fail(&e))?;
    let info = file.metadata().map_err(|e| fail(&e))?;
    if !info.is_file() {
        return Err(fail(&"expected a regular file"));
    }
    if info.len() > MAX_MANIFEST_BYTES as u64 {
        return Err(fail(&format_args!(
            "manifest size limit ({MAX_MANIFEST_BYTES} bytes)"
        )));
    }
    let mut bytes = Vec::new();
    file.take(MAX_MANIFEST_BYTES as u64 + 1)
        .read_to_end(&mut bytes)
        .map_err(|e| fail(&e))?;
    if bytes.len() > MAX_MANIFEST_BYTES {
        return Err(fail(&format_args!(
            "manifest size limit ({MAX_MANIFEST_BYTES} bytes)"
        )));
    }
    let text = std::str::from_utf8(&bytes)
        .map_err(|e| fail(&format_args!("byte {}: invalid UTF-8", e.valid_up_to())))?;
    let name = parse(text).map_err(|e| fail(&e))?;
    direct_file(&root, name).map_err(|e| fail(&format_args!("entry: {e}")))
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::sync::atomic::{AtomicU64, Ordering};

    const VALID: &str = "# demo\r\n\r\n name = Demo_2-Unit\r\nversion = 1.0.0\nentry = main.dur\n";
    static NONCE: AtomicU64 = AtomicU64::new(0);

    struct Fixture(PathBuf);
    impl Fixture {
        fn new() -> Self {
            loop {
                let folder = std::env::temp_dir().join(format!(
                    "dur-manifest-test-{}-{}",
                    std::process::id(),
                    NONCE.fetch_add(1, Ordering::Relaxed)
                ));
                match fs::create_dir(&folder) {
                    Ok(()) => return Self(folder),
                    Err(e) if e.kind() == std::io::ErrorKind::AlreadyExists => (),
                    Err(e) => panic!("test folder: {e}"),
                }
            }
        }
        fn write(&self, name: &str, data: impl AsRef<[u8]>) {
            fs::write(self.0.join(name), data).unwrap();
        }
    }
    impl Drop for Fixture {
        fn drop(&mut self) {
            let _ = fs::remove_dir_all(&self.0);
        }
    }

    #[test]
    fn exact_metadata_and_regular_entry_resolve() {
        let f = Fixture::new();
        f.write(MANIFEST, VALID);
        f.write("main.dur", "int main() { return 3; }");
        assert_eq!(parse(VALID).unwrap(), "main.dur");
        assert_eq!(
            entry(&f.0).unwrap(),
            f.0.join("main.dur").canonicalize().unwrap()
        );
        assert_eq!(entry(&f.0.join(".")).unwrap(), entry(&f.0).unwrap());
    }

    #[test]
    fn rejects_bad_fields_and_missing_or_duplicate_keys() {
        for (src, message) in [
            ("name = aa", "missing version"),
            ("name = aa\nversion = 1.2.3", "missing entry"),
            ("version = 1.2.3\nentry = main.dur", "missing name"),
            (
                "# name=shadow\nversion = 1.2.3\nentry = main.dur",
                "missing name",
            ),
            ("name = x\nname = y", "line 2: duplicate name"),
            ("version=1.2.3\nversion=2.3.4", "line 2: duplicate version"),
            ("entry=a.dur\nentry=b.dur", "line 2: duplicate entry"),
            ("registry = local", "unknown manifest field"),
            ("name x", "expected key"),
            ("NAME=x", "unknown manifest field"),
            ("name=x # inline", "name must start"),
            ("name=demo=other", "name must start"),
            ("name=β", "name must start"),
            ("name = -demo", "name must start"),
            ("name = 14demo", "name must start"),
        ] {
            let found = parse(src).unwrap_err();
            assert!(found.contains(message), "{src:?}: {found}");
        }
        assert!(!valid_name(&"a".repeat(65)));
        assert!(valid_name(&"a".repeat(64)));
    }

    #[test]
    fn strict_semver_core_has_no_implicit_coercion() {
        for v in ["0.0.0", "1.20.300", "18446744073709551616.0.8"] {
            assert!(valid_version(v), "{v}");
        }
        for v in [
            "",
            "1",
            "1.2",
            "1.2.3.4",
            ".1.2",
            "1..2",
            "1.2.",
            "01.2.3",
            "1.00.3",
            "1.2.03",
            "+1.2.3",
            "-1.0.0",
            "1.2.3-rc",
            "1.2.3+build",
            "1.2.٣",
            "１.2.3",
            "1 .2.3",
            " 1.2.3",
            "1.2.3\0",
            "v1.2.3",
            "1_0.2.3",
        ] {
            assert!(!valid_version(v), "{v:?}");
        }
    }

    #[test]
    fn rejects_unportable_and_nonlocal_entry_names() {
        for valid in ["main.dur", "One_1-next.dur", "main.experimental.dur"] {
            assert!(valid_entry(valid), "{valid}");
        }
        for invalid in [
            ".dur",
            ".hidden.dur",
            "trailing..dur",
            "main.DUR",
            "a.txt",
            "a.dur ",
            "a.dur.exe",
            "../main.dur",
            "src/main.dur",
            "./main.dur",
            "/main.dur",
            "src\\main.dur",
            "C:main.dur",
            "C:\\main.dur",
            "a:stream.dur",
            "\\\\machine\\main.dur",
            "a\0.dur",
            "a?.dur",
            "aux.dur",
            "CON.dur",
            "prn.temp.dur",
            "NuL.dur",
            "COM1.main.dur",
            "lpt9.dur",
            "COM¹.dur",
            "入口.dur",
            "no space.dur",
            "https://local/a.dur",
            "\"main.dur\"",
            "*",
            "x%2fy.dur",
        ] {
            assert!(!valid_entry(invalid), "{invalid:?}");
        }
    }

    #[test]
    fn filesystem_errors_and_invalid_utf8_do_not_fall_back() {
        let f = Fixture::new();
        assert!(entry(&f.0).unwrap_err().contains(MANIFEST));
        f.write(MANIFEST, VALID);
        assert!(entry(&f.0).unwrap_err().contains("main.dur"));
        fs::create_dir(f.0.join("main.dur")).unwrap();
        assert!(entry(&f.0).unwrap_err().contains("regular file"));
        f.write(MANIFEST, b"# \xff");
        assert!(entry(&f.0).unwrap_err().contains("byte 2: invalid UTF-8"));
        f.write(MANIFEST, "");
        assert!(entry(&f.0).unwrap_err().contains("missing name"));
        f.write(MANIFEST, vec![b'x'; MAX_MANIFEST_BYTES + 1]);
        assert!(entry(&f.0).unwrap_err().contains("manifest size limit"));
        f.write(
            MANIFEST,
            format!(
                "{VALID}#{}",
                "x".repeat(MAX_MANIFEST_BYTES - VALID.len() - 1)
            ),
        );
        assert!(entry(&f.0).unwrap_err().contains("regular file")); // Manifest accepted at the exact limit.
        f.write(MANIFEST, "name=demo\nversion=0.1.0\nentry=../other.dur\n");
        assert!(entry(&f.0).unwrap_err().contains("one portable"));
    }

    #[cfg(unix)]
    #[test]
    fn symlinked_directory_manifest_and_entry_are_rejected() {
        use std::os::unix::fs::symlink;
        let f = Fixture::new();
        let other = Fixture::new();
        other.write(MANIFEST, VALID);
        other.write("main.dur", "int main() { return 0; }");
        symlink(&other.0, f.0.join("package")).unwrap();
        assert!(entry(&f.0.join("package"))
            .unwrap_err()
            .contains("symlinks"));
        assert!(entry(&f.0.join("package/."))
            .unwrap_err()
            .contains("symlinks"));
        symlink(other.0.join(MANIFEST), f.0.join(MANIFEST)).unwrap();
        assert!(entry(&f.0).unwrap_err().contains("symlinks"));
        fs::remove_file(f.0.join(MANIFEST)).unwrap();
        f.write(MANIFEST, VALID);
        symlink(other.0.join("main.dur"), f.0.join("main.dur")).unwrap();
        assert!(entry(&f.0).unwrap_err().contains("symlinks"));
    }
}
