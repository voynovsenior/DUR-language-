#![forbid(unsafe_code)]

use std::{
    fs,
    path::PathBuf,
    process::{Command, Output},
    sync::atomic::{AtomicUsize, Ordering},
};

static NEXT: AtomicUsize = AtomicUsize::new(0);

struct Project(PathBuf);
impl Project {
    fn new() -> Self {
        let path = std::env::temp_dir().join(format!(
            "dur215-supertraits-{}-{}",
            std::process::id(),
            NEXT.fetch_add(1, Ordering::Relaxed)
        ));
        fs::create_dir(&path).unwrap();
        Self(path)
    }
    fn put(&self, name: &str, source: &str) {
        fs::write(self.0.join(name), source).unwrap();
    }
    fn cli(&self, operation: &str, tools: bool) -> Output {
        let mut cmd = Command::new(env!("CARGO_BIN_EXE_dur-next"));
        cmd.arg(operation).arg(self.0.join("main.dur"));
        if !tools {
            cmd.env("PATH", self.0.join("no-tools"));
        }
        cmd.output().unwrap()
    }
    fn check(&self, expected: &str) {
        let out = self.cli("check", false);
        if expected == "OK" {
            assert!(out.status.success(), "{out:?}");
            assert_eq!(out.stdout, b"OK\n");
        } else {
            assert!(!out.status.success(), "{out:?}");
            let diagnostic = String::from_utf8_lossy(&out.stderr);
            assert!(diagnostic.contains(expected), "{expected}: {diagnostic}");
        }
    }
}
impl Drop for Project {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

#[test]
fn conjunction_and_diamond_hierarchy_agree_with_native_emission() {
    let dir = Project::new();
    dir.put(
        "main.dur",
        r#"
          trait A { static int one(Self x) { return 1; } }
          trait B {}
          trait L: A + B {}
          trait R: A {}
          trait Both: L + R {}
          impl Both for int {}
          impl L for int64 {}
          impl R for int {}
          impl B for int {}
          impl A for int {}
          T keep<T: A + B>(Option<T> x, T fallback) {
              match (x) {
                  Option::Some(n) => { return n; },
                  Option::None => { return fallback; }
              }
          }
          T relay<T: Both>(T x) { return keep(Option<T>::Some(x), x); }
          int main() { return relay(41) + A::int::one(5); }
        "#,
    );
    dir.check("OK");
    let run = dir.cli("run", true);
    assert!(run.status.success(), "{run:?}");
    assert_eq!(run.stdout, b"42\n");
}

#[test]
fn incomplete_obligations_and_trait_coherence_are_rejected_without_toolchain() {
    let dir = Project::new();
    for (program, expected) in [
        ("trait A{} trait B{} impl A for int{} T keep<T:A+B>(T x){return x;} int main(){return keep(5);}", "does not satisfy marker trait B"),
        ("trait A{} trait B{} T keep<T:A+B>(T x){return x;} T relay<T:A>(T x){return keep(x);} int main(){return 0;}", "does not satisfy marker trait B"),
        ("trait A{} trait B:A{} impl A for bool{} impl B for int{} int main(){return 0;}", "requires explicit impl of supertrait A"),
        ("trait A{} trait B:A+A{} int main(){return 0;}", "duplicate direct supertrait A"),
        ("trait A{} T keep<T:A+A>(T x){return x;} int main(){return 0;}", "duplicate marker bound A"),
        ("trait A:Missing{} int main(){return 0;}", "unknown supertrait Missing"),
        ("trait A:A{} int main(){return 0;}", "cyclic supertrait requirements"),
        ("trait A:B{} trait B:C{} trait C:A{} int main(){return 0;}", "cyclic supertrait requirements"),
        ("trait A{} trait B:A{} impl A for int{} impl B for int{} impl B for int64{} int main(){return 0;}", "duplicate marker impl B"),
        ("trait Base {static int id(Self x){return 5;}} trait Child:Base{} impl Base for int{} impl Child for int{} int main(){return Child::int::id(5);}", "unknown function"),
        ("trait A{} trait B{} T keep<T:A+B>(T x){return x+1;} int main(){return 0;}", "binary operator right operand"),
    ] {
        dir.put("main.dur", program);
        dir.check(expected);
    }
}

#[test]
fn scoped_obligations_keep_resolved_identities_and_enforce_privacy() {
    let dir = Project::new();
    dir.put("base.dur", "module base; pub trait Mark{}");
    dir.put("shadow.dur", "module shadow; pub trait Mark{}");
    dir.put(
        "app.dur",
        "module app; import base; pub trait Child: base.Mark{}",
    );
    dir.put(
        "main.dur",
        "module root scoped; import base; import app; import shadow;
         impl app.Child for int{} impl base.Mark for int64{} impl shadow.Mark for bool{}
         T keep<T:base.Mark>(T x){return x;}
         T relay<T:app.Child>(T x){return keep(x);}
         int main(){return relay(42);}",
    );
    dir.check("OK");
    let run = dir.cli("run", true);
    assert!(run.status.success(), "{run:?}");
    assert_eq!(run.stdout, b"42\n");

    dir.put(
        "main.dur",
        "module root scoped; import base; import app; import shadow;
         impl app.Child for int{} impl shadow.Mark for int64{}
         int main(){return 0;}",
    );
    dir.check("requires explicit impl of supertrait");

    dir.put(
        "app.dur",
        "module app; trait Hidden{} pub trait Child: Hidden{}",
    );
    dir.check("public declaration exposes private trait 'Hidden'");

    dir.put("app.dur", "module app; pub trait Child: base.Mark{}");
    dir.check("not directly imported");
}

#[test]
fn bounded_hierarchy_includes_exact_depth_and_fanout_edges() {
    let dir = Project::new();
    let chain = |depth: usize| {
        let mut p = "trait Root{}\n".to_owned();
        for i in 0..depth {
            let parent = if i == 0 {
                "Root".to_owned()
            } else {
                format!("T{}", i - 1)
            };
            p.push_str(&format!("trait T{i}:{parent}{{}}\n"));
        }
        p + "int main(){return 0;}"
    };
    dir.put("main.dur", &chain(16));
    dir.check("OK");
    dir.put("main.dur", &chain(17));
    dir.check("exceeds depth 16");

    for last_group in [0, 1] {
        let mut p = String::new();
        for group in 0..8 {
            let count = if group == 7 { last_group } else { 8 };
            let leaves = (0..count)
                .map(|leaf| format!("X{group}_{leaf}"))
                .collect::<Vec<_>>();
            for leaf in &leaves {
                p.push_str(&format!("trait {leaf}{{}}\n"));
            }
            let parents = if leaves.is_empty() {
                String::new()
            } else {
                format!(":{}", leaves.join("+"))
            };
            p.push_str(&format!("trait G{group}{parents}{{}}\n"));
        }
        p.push_str("trait Ancestors:G0+G1+G2+G3+G4+G5+G6+G7{} int main(){return 0;}");
        dir.put("main.dur", &p);
        dir.check(if last_group == 0 {
            "OK"
        } else {
            "64 distinct ancestors"
        });
    }

    let tags = (0..9)
        .map(|i| format!("trait A{i}{{}}"))
        .collect::<String>();
    for count in [8, 9] {
        let bounds = (0..count)
            .map(|i| format!("A{i}"))
            .collect::<Vec<_>>()
            .join("+");
        dir.put(
            "main.dur",
            &format!("{tags} trait A:{bounds}{{}} int main(){{return 0;}}"),
        );
        dir.check(if count == 8 {
            "OK"
        } else {
            "maximum 8 direct supertraits"
        });
        dir.put(
            "main.dur",
            &format!("{tags} T keep<T:{bounds}>(T x){{return x;}} int main(){{return 0;}}"),
        );
        dir.check(if count == 8 {
            "OK"
        } else {
            "maximum 8 bounds per type parameter"
        });
    }
}
