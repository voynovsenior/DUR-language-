use durc::compile;
#[test]
fn accepts_core() {
    assert!(compile("int main(){ int x=6; return x*7; }").is_ok());
    assert!(compile("int64 main(){ /* comment */ return -(1+2); }").is_ok());
}
#[test]
fn rejects_invalid() {
    for s in ["int main(){return x;}", "int main(){int x=x;return x;}", "int main(){int x=1;int x=2;return x;}", "int main(){int unsafe=1;return 0;}", "int main(){return 1;} junk", "int main(){return true;}", "/*"] {
        assert!(compile(s).is_err(), "{s}");
    }
}
#[test]
fn bounds() {
    assert!(compile(&" ".repeat(65537)).is_err());
    let s = format!("int main(){{return {}1{};}}", "(".repeat(70), ")".repeat(70));
    assert!(compile(&s).is_err());
}
