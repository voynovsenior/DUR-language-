#![forbid(unsafe_code)]
use durc::next::genesis_project::typed_command;
use sha2::{Digest, Sha256};
use std::fs;
use std::path::Path;
#[path = "support/temp_dir.rs"]
mod temp;
fn p(s: &Path) -> &str {
    s.to_str().unwrap()
}
fn digest(bytes: &[u8]) -> String {
    format!("{:x}", Sha256::digest(bytes))
}
#[test]
fn import_source_uses_resolved_destination_and_keeps_source_unchanged() {
    let root = temp::reserve("typed-import-paths");
    for lang in ["rust", "go"] {
        let home = root.join(lang);
        let source = home.join("source");
        let outside = home.join("outside");
        fs::create_dir(&home).unwrap();
        fs::create_dir(&source).unwrap();
        fs::create_dir(&outside).unwrap();
        let (entry, module, manifest_name, entry_text, module_text, manifest_prefix) =
            if lang == "rust" {
                (
                    "lib.rs",
                    "alpha.rs",
                    "rust.import",
                    "include!(\"alpha.rs\");\npub fn main()->i64{return answer();}\n",
                    "pub fn answer()->i64{return 42i64;}\n",
                    "RUSTSOURCEPROJECT 1\nname authority-rust\nversion 0.1.0\ncrate durproject\n",
                )
            } else {
                (
                    "main.go",
                    "alpha.go",
                    "go.import",
                    "package durproject\nfunc main() int64 {return answer()}\n",
                    "package durproject\nfunc answer() int64 {return 42}\n",
                    "GOSOURCEPROJECT 1\nname authority-go\nversion 0.1.0\npackage durproject\n",
                )
            };
        fs::write(source.join(entry), entry_text).unwrap();
        fs::write(source.join(module), module_text).unwrap();
        let manifest = format!(
            "{manifest_prefix}entry {entry} {}\nmodule {module} {}\n",
            digest(entry_text.as_bytes()),
            digest(module_text.as_bytes())
        );
        fs::write(source.join(manifest_name), &manifest).unwrap();
        let pin = digest(manifest.as_bytes());
        let run = |src: &Path, dest: &Path| {
            typed_command(&[
                "project",
                "import-source",
                p(src),
                "--from",
                lang,
                "--manifest-sha256",
                &pin,
                "--into",
                p(dest),
            ])
        };
        let normal = outside.join("direct");
        let _receipt = run(&source, &normal).unwrap();
        assert!(run(&source, &source.join("inside")).is_err());
        assert!(!source.join("inside").exists());
        assert!(run(&source, &normal).is_err());
        #[cfg(unix)]
        {
            let alias = home.join("source-alias");
            std::os::unix::fs::symlink(&source, &alias).unwrap();
            assert!(run(&source, &alias.join("inside")).is_err());
            assert!(run(&alias, &outside.join("never")).is_err());
            assert!(!outside.join("never").exists());
            let outside_alias = home.join("outside-alias");
            std::os::unix::fs::symlink(&outside, &outside_alias).unwrap();
            assert_eq!(
                run(&source, &outside_alias.join("resolved")).unwrap(),
                _receipt
            );
            assert_eq!(
                fs::read(outside.join("resolved/dur.lock")).unwrap(),
                fs::read(normal.join("dur.lock")).unwrap()
            );
        }
        assert_eq!(fs::read_to_string(source.join(entry)).unwrap(), entry_text);
        assert_eq!(
            fs::read_to_string(source.join(module)).unwrap(),
            module_text
        );
        assert_eq!(
            fs::read_to_string(source.join(manifest_name)).unwrap(),
            manifest
        );
        assert_eq!(fs::read_dir(source).unwrap().count(), 3);
    }
    fs::remove_dir_all(root).unwrap();
}
