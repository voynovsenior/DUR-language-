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
            "dur215-pure-{}-{}",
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
    fn verify(&self, cmd: &str, result: bool, message: &str) {
        let out = self.cli(cmd, false);
        assert_eq!(out.status.success(), result, "{cmd}: {out:?}");
        let mut text = String::from_utf8_lossy(&out.stdout).into_owned();
        text.push_str(&String::from_utf8_lossy(&out.stderr));
        assert!(text.contains(message), "{cmd}: expected {message}: {text}");
    }
}
impl Drop for Project {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

#[test]
fn public_contract_is_inferred_through_unannotated_recursive_helpers_and_runs() {
    let dir = Project::new();
    dir.put("lib.dur", "module lib; int f(int n){if(n==0){return 21;}return g(n-1);} int g(int n){return f(n);} pub pure int answer(){return g(2)+21;}");
    dir.put(
        "main.dur",
        "module app scoped; import lib; pure int main(){return lib.answer();}",
    );
    dir.verify("check", true, "OK");
    let run = dir.cli("run", true);
    assert!(run.status.success(), "{run:?}");
    assert_eq!(run.stdout, b"42\n");
    dir.put("lib.dur", "module lib; int f(int n){if(n==0){return print_text(\"x\");}return g(n-1);} int g(int n){return f(n);} pub pure int answer(){return g(2)+21;}");
    dir.verify("check", false, "console output (print_text)");
    dir.verify("emit-rust", false, "console output (print_text)");
    dir.verify("check-json", false, "DUR-E-TYPE");
}

#[test]
fn uncalled_contracts_cover_dead_branches_generic_calls_and_inherited_static_defaults() {
    let dir = Project::new();
    dir.put("main.dur", "trait X { static int go(Self x){return X::Self::leaf(x);} static int leaf(Self x); } impl X for int{static int leaf(int x){return indirect(x);}} int indirect<T>(T x){if(false && store_exists(\"unused\")){return 1;}return 0;} pure int dead(){return X::int::go(4);} int main(){return 0;}");
    dir.verify("check", false, "storage inspection (store_exists)");
    dir.verify("check-json", false, "indirect");
}

#[test]
fn classify_every_external_primitive_and_exclusive_boundary() {
    let dir = Project::new();
    for (body, why) in [
        ("return print_text(\"x\");", "console output (print_text)"),
        ("return bytes_len(store_read(\"k\"));", "storage read (store_read)"),
        ("if (store_exists(\"k\")){return 1;}return 0;", "storage inspection (store_exists)"),
        ("if (store_write_new(\"k\",bytes_from_hex(\"\"))){return 1;}return 0;", "storage write (store_write_new)"),
        ("return bytes_result_code(try_store_read(\"k\"));", "storage read (try_store_read)"),
        ("return bytes_len(tcp_exchange(bytes_from_hex(\"\")));", "network I/O (tcp_exchange)"),
        ("return bytes_result_code(try_tcp_exchange(bytes_from_hex(\"\")));", "network I/O (try_tcp_exchange)"),
        ("mut own Bytes b=own_bytes(bytes_from_hex(\"00\")); return replace_bytes(mut ref b,bytes_from_hex(\"01\"));", "exclusive reference write (replace_bytes)"),
    ] {
        dir.put("main.dur", &format!("int effect(){{{body}}} pure int main(){{return effect();}}"));
        dir.verify("check", false, why);
    }
    dir.put(
        "main.dur",
        "int read(mut ref int x){return *x;} pure int main(){mut int x=4;return read(mut ref x);}",
    );
    dir.verify(
        "check",
        false,
        "main -> read -> exclusive reference parameter",
    );
    dir.put(
        "main.dur",
        "int read(ref int x){return *x;} pure int main(){mut int x=4;x+=1;return read(ref x);}",
    );
    dir.verify("check", true, "OK");
}

#[test]
fn purity_does_not_change_runtime_authority_or_relax_deterministic_check() {
    let dir = Project::new();
    dir.put("main.dur", "int side(){return print_text(\"x\");} pure int helper(){return bytes_len(bytes_from_hex(\"abcd\"));} int main(){return helper()+side();}");
    dir.verify("check", true, "OK");
    dir.verify("check-deterministic", false, "deterministic profile:");
    dir.put(
        "main.dur",
        "pure int main(){return bytes_len(bytes_from_hex(\"abcd\"));}",
    );
    dir.verify("check", true, "OK");
    dir.verify("check-deterministic", false, "deterministic profile:");
}

#[test]
fn duplicate_edges_and_source_order_preserve_the_same_shortest_purity_witness() {
    let dir = Project::new();
    for expression in ["last()+first()+last()", "first()+last()+first()"] {
        dir.put(
            "main.dur",
            &format!(
                "int last(){{return sink();}} int sink(){{return print_text(\"x\");}}
                 int first(){{return sink();}}
                 pure int start(){{return {expression};}} int main(){{return 42;}}"
            ),
        );
        dir.verify(
            "check-json",
            false,
            "start -> first -> sink -> console output (print_text)",
        );
    }
}
