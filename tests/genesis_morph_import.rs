#![forbid(unsafe_code)]
use durc::next::{genesis, genesis_morph, genesis_morph_import::import_verified};

const CASES: [&str; 3] = [
    "int main() { return (1 + 6) * 7; }",
    "int square(int x) { return x * x; } int main() { int value = square(7); return value; }",
    "int square(int x) { return x * x; } int main() { int value = -7; if (value < 0) { return square(value); } else { return 0; } }",
];

#[test]
fn unchanged_c_and_rust_exports_restore_checked_dur_in_all_three_profiles() {
    for (i, source) in CASES.iter().enumerate() {
        let module = genesis::lower(source).unwrap();
        let ir = module.encode();
        assert_eq!(
            ir.lines().next().unwrap(),
            format!("DURIR {} i64-checked", i + 1)
        );
        for target in ["c", "rust"] {
            let code = genesis_morph::emit(&module, target).unwrap();
            let recovered = import_verified(&code, &ir, target).unwrap();
            let actual = genesis::lower(&recovered).unwrap();
            // The recovered text has its own source ranges, but exact named
            // signatures and postfix operation streams must be unchanged.
            assert_eq!(module.functions.len(), actual.functions.len());
            for (original, rebuilt) in module.functions.iter().zip(actual.functions.iter()) {
                assert_eq!(original.name, rebuilt.name);
                assert_eq!(original.params, rebuilt.params);
                assert_eq!(original.ops, rebuilt.ops);
            }
        }
    }
}

#[test]
fn import_rejects_modified_unrelated_or_incorrect_metadata_without_guessing() {
    let a = genesis::lower(CASES[0]).unwrap();
    let b = genesis::lower(CASES[1]).unwrap();
    let ir = a.encode();
    for target in ["c", "rust"] {
        let code = genesis_morph::emit(&a, target).unwrap();
        let wrong_target = if target == "c" { "rust" } else { "c" };
        let edited = code.replacen("7", "8", 1);
        assert_ne!(edited, code);
        for rejected in [
            format!("{code}\n"),
            format!("//changed comment\n{code}"),
            edited,
        ] {
            let error = import_verified(&rejected, &ir, target).unwrap_err();
            assert!(error.contains("does not exactly match"), "{error}");
        }
        assert!(import_verified(&code, &b.encode(), target)
            .unwrap_err()
            .contains("does not exactly match"));
        assert!(import_verified(&code, &ir, wrong_target)
            .unwrap_err()
            .contains("does not exactly match"));
        assert!(import_verified(&code, "not DURIR\n", target)
            .unwrap_err()
            .contains("invalid canonical"));
        assert!(import_verified(&code, ir.trim_end(), target)
            .unwrap_err()
            .contains("invalid canonical"));
        assert!(import_verified(&code, &ir, "python")
            .unwrap_err()
            .contains("unsupported target"));
        assert!(import_verified("", &ir, target)
            .unwrap_err()
            .contains("byte 0"));
        // Same instructions and name, but a different source range changes
        // emitted comments. Exact canonical provenance metadata matters too.
        let mut shifted = a.clone();
        shifted.functions[0].span.1 += 1;
        assert!(import_verified(&code, &shifted.encode(), target)
            .unwrap_err()
            .contains("does not exactly match"));
    }
}
