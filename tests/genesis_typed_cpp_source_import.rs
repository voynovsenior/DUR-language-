#![forbid(unsafe_code)]
use durc::next::{genesis_typed::lower, genesis_typed_import_cpp::import_cpp};
const SOURCE: &str = include_str!("../examples/genesis/import_cpp_demo.cpp");
#[test]
fn cpp_source_checked_fragment_and_refusals() {
    let dur = import_cpp(SOURCE).unwrap();
    assert!(dur.contains("int main()"));
    let ir = lower(&dur).unwrap();
    assert!(ir.functions.iter().any(|f| f.name == "main"));
    let h = "#include <cstdint>\nnamespace dur_source {";
    for body in [
        "std::int64_t main(){return later();} std::int64_t later(){return std::int64_t{42};}",
        "std::int64_t main(){const std::int64_t x=std::int64_t{1};x=std::int64_t{2};return x;}",
        "std::int64_t main(){return std::int64_t{9223372036854775807}+std::int64_t{1};}",
        "std::int64_t main(){return true;}",
        "std::int64_t main(){return 42;}",
        "std::int64_t main(){return std::int64_t{01};}",
        "std::int64_t main(){return std::int64_t{42};} std::int64_t main(){return std::int64_t{42};}",
        "std::int64_t __bad(){return std::int64_t{42};} std::int64_t main(){return __bad();}",
        "std::int64_t main(){return std::int64_t{42};} int global;",
    ] {
        assert!(import_cpp(&format!("{h}{body}}}")).is_err(), "{body}");
    }
    assert!(import_cpp(&SOURCE.replace("#include <cstdint>", "#include <iostream>")).is_err());
    assert!(import_cpp(&SOURCE.replace("namespace dur_source", "namespace other")).is_err());
}
