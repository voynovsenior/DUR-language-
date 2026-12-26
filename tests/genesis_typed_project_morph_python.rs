#![forbid(unsafe_code)]
use durc::next::genesis_project::typed_command;
use sha2::{Digest, Sha256};
use std::fs;
#[path = "support/temp_dir.rs"]
mod temp;
fn p(s: &std::path::Path) -> &str {
    s.to_str().unwrap()
}
fn digest(bytes: &[u8]) -> String {
    format!("{:x}", Sha256::digest(bytes))
}
#[test]
fn python_project_explicit_link_and_exact_regeneration() {
    let root = temp::reserve("typed-python-project");
    let source = root.join("source");
    let out = root.join("exported");
    fs::create_dir(&source).unwrap();
    fs::write(source.join("dur.project"),"DURPROJECT 3\nname cross-python\nversion 1.2.3\nprofile typed\nentry main.dur\nmodule lib.dur\nmodule ops.dur\n").unwrap();
    fs::write(
        source.join("main.dur"),
        "int main(){return add_from_ops(20,22);}",
    )
    .unwrap();
    fs::write(source.join("lib.dur"),"int add_from_ops(int a,int b){return sum_ops(a,b);} int bit_base(int a,int b){return a^b;}").unwrap();
    fs::write(
        source.join("ops.dur"),
        "int sum_ops(int a,int b){return a+b;} int call_back(int a,int b){return bit_base(a,b);}",
    )
    .unwrap();
    typed_command(&["project", "lock", p(&source)]).unwrap();
    typed_command(&["project", "build", p(&source)]).unwrap();
    let pin = digest(&fs::read(source.join("dur.lock")).unwrap());
    let export = |dest: &std::path::Path| {
        typed_command(&[
            "project",
            "convert",
            p(&source),
            "--to",
            "python",
            "--lock-sha256",
            &pin,
            "--into",
            p(dest),
        ])
    };
    let verify = || {
        typed_command(&[
            "project",
            "verify-morph",
            p(&source),
            "--to",
            "python",
            "--lock-sha256",
            &pin,
            "--target-dir",
            p(&out),
        ])
    };
    let receipt = export(&out).unwrap();
    assert!(receipt.contains("\"target\":\"python\""));
    let link = fs::read_to_string(out.join("dur_project_link.py")).unwrap();
    assert!(link.contains("from unit_01_lib import dur_fn_add_5ffrom_5fops"));
    assert!(link.contains("from unit_02_ops import dur_fn_call_5fback"));
    let lib = fs::read_to_string(out.join("unit_01_lib.py")).unwrap();
    assert!(
        lib.contains("import dur_project_link as dur_link")
            && lib.contains("dur_link.dur_fn_sum_5fops(")
    );
    assert!(verify().unwrap().contains("\"verified\":true"));
    assert!(export(&out).is_err());
    assert!(export(&source.join("inside")).is_err());
    assert!(!source.join("inside").exists());
    fs::write(out.join("unit_01_lib.py"), lib + "# altered\n").unwrap();
    assert!(verify().is_err());
    fs::remove_dir_all(root).unwrap();
}
