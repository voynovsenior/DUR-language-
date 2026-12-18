#[test]
fn roundtrip(){let b=durc::bytecode::build("int main(){int x=6;return x*7;}").unwrap();assert_eq!(durc::bytecode::execute(&b).unwrap(),42);}
#[test]
fn traps(){let b=durc::bytecode::build("int main(){return 1/0;}").unwrap();assert!(durc::bytecode::execute(&b).is_err());}
#[test]
fn malformed(){for b in [b"DUR0".as_slice(),b"DUR0\x00",b"DUR0\xff",b"DUR0\x02\xff\xff\xff\xff\x00"]{assert!(durc::bytecode::execute(b).is_err());}}
