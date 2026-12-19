#!/usr/bin/env python3
"""Executed, explicitly partial DUR 2.1.4 specification evidence. This never approves a release."""
import argparse
import json
import os
import re
from pathlib import Path
import subprocess
import sys
import tempfile

import spec_matrix as legacy

TARGET = "DUR Next 2.1.4-dev"
ROOT = Path(__file__).resolve().parents[2]
RULE_DOC = ROOT / "docs" / "specification" / "DUR-2.1.4-selected-rules.md"
HISTORICAL_RULES = {
    "LEX-COMMENT": ("line-comment-decimal",), "LEX-STRING": ("unterminated-string",),
    "TYPE-SCALAR": ("finite-scalar-types", "no-implicit-conversion", "mixed-array-elements"),
    "DECL-BIND": ("mutable-binding", "immutable-binding", "duplicate-binding"),
    "EXPR-INDEX": ("index-fixed-array", "boolean-index"), "CTRL-FLOW": ("both-branches-return", "non-bool-condition", "missing-return-path"),
    "TRAIT-MARKER": ("scalar-marker-bound", "no-marker-implementation", "duplicate-marker-impl", "method-trait-not-supported"),
    "TYPE-GENERIC": ("no-mixed-type-parameter",), "LEX-RESERVED": ("reserved-return-as-binding",),
    "LIB-CODEC": ("bounded-byte-codec-surface",), "LIB-RESULT": ("selected-typed-conversion",),
    "MOD-IMPORT": ("local-dotted-import", "missing-local-module", "wrong-module-header"),
    "PKG-MANIFEST": ("valid-local-manifest", "malformed-local-manifest"),
}
# Entry labels identify the exact rule being sampled, not whole sections which conform.
OWN = 'own Bytes owner = own_bytes(bytes_from_hex("2a")); '
MUT = 'mut ' + OWN
USE = 'return bytes_get(borrow_bytes(view), 0);'
CHECKS = [
    ("OWN-TRANSFER", "move-destination-live", OWN + 'own Bytes next = move owner; ref Bytes view = ref next; ' + USE, ()),
    ("OWN-TRANSFER", "moved-source-unavailable", OWN + 'own Bytes next = move owner; ref Bytes view = ref owner; ' + USE, ('dur-o001:',)),
    ("OWN-ALIAS", "two-shared-loans", OWN + 'ref Bytes first = ref owner; ref Bytes second = ref owner; return bytes_len(borrow_bytes(first)) + bytes_len(borrow_bytes(second));', ()),
    ("OWN-ALIAS", "overlapping-loans", MUT + 'ref Bytes view = ref owner; mut ref Bytes writer = mut ref owner; int n = replace_bytes(writer, bytes_from_hex("35")); ' + USE, ('dur-o002:',)),
    ("OWN-JOIN", "conditional-move-then-read", OWN + 'if (true) { own Bytes dest = move owner; } ref Bytes view = ref owner; ' + USE, ('dur-o001:',)),
    ("OWN-LOAN-END", "last-use-before-new-loan", MUT + 'ref Bytes view = ref owner; Bytes snapshot = borrow_bytes(view); mut ref Bytes writer = mut ref owner; int x = replace_bytes(writer, snapshot); return x;', ()),
]
REBORROW = MUT + 'mut ref Bytes parent = mut ref owner; mut ref Bytes child = parent; '
REBORROW_CHAIN = REBORROW + 'mut ref Bytes leaf = child; '
REPLACE_LEAF = 'int z = replace_bytes(leaf, bytes_from_hex("22")); '
REBORROW_RUNTIME = (
    "int main() { " + REBORROW_CHAIN + REPLACE_LEAF
    + 'int k = replace_bytes(parent, bytes_from_hex("63")); '
    + 'return bytes_get(borrow_bytes(ref owner), 0); }'
)
CHECKS += [
    ("OWN-REBORROW", "nested-last-use", REBORROW_CHAIN + REPLACE_LEAF
     + 'return replace_bytes(parent, bytes_from_hex("29"));', ()),
    ("OWN-REBORROW", "parent-suspended-by-live-leaf", REBORROW_CHAIN
     + 'int n = replace_bytes(parent, bytes_from_hex("01")); ' + REPLACE_LEAF + 'return n;', ("dur-o002:",)),
    ("OWN-REBORROW", "sibling-overlap", REBORROW + 'mut ref Bytes sibling = parent; '
     + 'int a = replace_bytes(child, bytes_from_hex("22")); return replace_bytes(sibling, bytes_from_hex("29"));',
     ("dur-o002:",)),
    ("OWN-REBORROW", "two-sequential-children", REBORROW
     + 'int a = replace_bytes(child, bytes_from_hex("22")); '
     + 'mut ref Bytes sibling = parent; return replace_bytes(sibling, bytes_from_hex("29"));', ()),
    ("OWN-JOIN", "owner-reinitialized-at-join", MUT
     + 'if (true) { own Bytes dest = move owner; owner = own_bytes(bytes_from_hex("63")); } '
     + 'ref Bytes view = ref owner; ' + USE, ()),
]
BORROW_PARENT = MUT + 'mut ref Bytes parent = mut ref owner; '
BORROW_SHARED = BORROW_PARENT + 'ref Bytes child = ref parent; '
CHECKS += [
    ("OWN-SHARED-REBORROW", "read-child-then-write-parent", BORROW_SHARED
     + 'Bytes snapshot = borrow_bytes(child); return replace_bytes(parent, snapshot);', ()),
    ("OWN-SHARED-REBORROW", "exclusive-parent-suspended", BORROW_SHARED
     + 'int n = replace_bytes(parent, bytes_from_hex("22")); '
     + 'return bytes_get(borrow_bytes(child), 0);', ("dur-o002:",)),
    ("OWN-SHARED-REBORROW", "explicit-child-of-shared", BORROW_SHARED
     + 'ref Bytes grandchild = ref child; return bytes_get(borrow_bytes(grandchild), 0);', ()),
    ("OWN-SHARED-REBORROW", "explicit-exclusivity-not-escalated", BORROW_SHARED
     + 'mut ref Bytes grandchild = mut ref child; return replace_bytes(grandchild, bytes_from_hex("22"));',
     ("must be a mutable owner or an exclusive reference to bytes",)),
    ("OWN-REBORROW", "explicit-exclusive-reborrow", BORROW_PARENT
     + 'mut ref Bytes child = mut ref parent; int n = replace_bytes(child, bytes_from_hex("31")); '
     + 'return replace_bytes(parent, bytes_from_hex("32"));', ()),
]
SHARED_SNAPSHOT_RUNTIME = (
    "int main() { " + BORROW_SHARED
    + 'Bytes snapshot = borrow_bytes(child); int n = replace_bytes(parent, bytes_from_hex("64")); '
    + 'return bytes_get(snapshot, 0) + bytes_get(borrow_bytes(ref owner), 0); }'
)
VIEW_BYTES = "ref Bytes view(ref Bytes source) from source { return ref source; } "
RELAY_BYTES = VIEW_BYTES + "ref Bytes relay(ref Bytes p) from p { return view(p); } "
RETURN_VIEW_RUNTIME = RELAY_BYTES + "int main() { " + OWN + (
    "ref Bytes r = relay(ref owner); int result = bytes_get(borrow_bytes(r), 0); "
    "own Bytes moved = move owner; return result; }"
)
MUTABLE_VIEW_BYTES = (
    "mut ref Bytes mutable_view(mut ref Bytes source) from source { return mut ref source; } "
    "mut ref Bytes naked_mut(mut ref Bytes source) from source { return source; } "
    "mut ref Bytes relay_mut(mut ref Bytes source) from source { return mutable_view(naked_mut(source)); } "
)
MUTABLE_VIEW_RUNTIME = MUTABLE_VIEW_BYTES + """
int main() {
    mut own Bytes first = own_bytes(bytes_from_hex("01"));
    mut own Bytes second = own_bytes(bytes_from_hex("02"));
    mut ref Bytes from_relay = relay_mut(mut ref first);
    int wrote_second = replace_bytes(mut ref second, bytes_from_hex("0a"));
    int wrote_first = replace_bytes(from_relay, bytes_from_hex("20"));
    return bytes_get(borrow_bytes(ref first), 0) + bytes_get(borrow_bytes(ref second), 0);
}
"""
MUTABLE_UNRELATED_ARG_RUNTIME = """
mut ref Bytes choose(mut ref Bytes chosen, ref Bytes side) from chosen {
    int read = bytes_get(borrow_bytes(side), 0);
    return mut ref chosen;
}
int main() {
    mut own Bytes first = own_bytes(bytes_from_hex("01"));
    mut own Bytes second = own_bytes(bytes_from_hex("02"));
    mut ref Bytes chosen = choose(mut ref first, ref second);
    int wrote_second = replace_bytes(mut ref second, bytes_from_hex("0a"));
    int wrote_first = replace_bytes(chosen, bytes_from_hex("20"));
    return bytes_get(borrow_bytes(ref first), 0) + bytes_get(borrow_bytes(ref second), 0);
}
"""
SCALAR_MUTABLE_VIEW = (
    "mut ref int int_view(mut ref int source) from source { return mut ref source; } "
    "mut ref int int_relay(mut ref int source) from source { return int_view(source); } "
)
SCALAR_MUTABLE_VIEW_RUNTIME = SCALAR_MUTABLE_VIEW + """
int main() {
    mut int value = 40;
    mut ref int loan = int_relay(mut ref value);
    *loan = *loan + 2;
    return value;
}
"""
SCALAR_BOOLEAN_VIEW_RUNTIME = """
ref bool flag_view(ref bool source) from source { return ref source; }
int main() {
    bool flag = true;
    ref bool shared = flag_view(ref flag);
    mut bool enabled = false;
    mut ref bool exclusive = mut ref enabled;
    *exclusive = *shared;
    if (enabled) { return 42; }
    return 0;
}
"""
BYTE_RETURN_LOOP_RUNTIME = """
mut ref Bytes select(mut ref Bytes source, int limit) from source {
    mut int i = 0;
    while (i < limit) {
        mut ref Bytes v = mut ref source;
        if (i == 1) { return v; }
        int n = replace_bytes(v, bytes_from_hex("2a"));
        i += 1;
    }
    return mut ref source;
}
int main() {
    mut own Bytes owner = own_bytes(bytes_from_hex("00"));
    mut ref Bytes chosen = select(mut ref owner, 2);
    return bytes_get(borrow_bytes(ref chosen), 0);
}
"""
TRAIT = "trait Rank { static int rank(Self x); } "
IMPL = "impl Rank for int { static int rank(int v) { return v + 1; } } "
TRAIT_CHECKS = [
    ("TRAIT-STATIC", "qualified-static-call", TRAIT + IMPL + "int main() { return Rank::int::rank(41); }", ()),
    ("TRAIT-STATIC", "missing-method", TRAIT + "impl Rank for int {} int main() { return 0; }",
     ("missing static method rank::rank",)),
    ("TRAIT-STATIC", "unimplemented-receiver", TRAIT + IMPL + "int main() { return Rank::bool::rank(true); }",
     ("unknown function: @rank::bool::rank",)),
]
DEFAULT = ("trait Calc { static int base(Self x); "
           "static int plus(Self x) { return Calc::Self::base(x) + 1; } } ")
REQUIRED = "static int base(int x) { return x; } "
INHERIT = DEFAULT + "impl Calc for int { " + REQUIRED + "} "
OVERRIDE = DEFAULT + "impl Calc for int { " + REQUIRED + "static int plus(int x) { return x - 1; } } "
DEFAULT_CALL = "int main() { return Calc::int::plus(41); }"
TRAIT_CHECKS += [
    ("TRAIT-DEFAULT", "inherit-required-dispatch", INHERIT + DEFAULT_CALL, ()),
    ("TRAIT-DEFAULT", "explicit-override", OVERRIDE + DEFAULT_CALL, ()),
    ("TRAIT-DEFAULT", "missing-required-with-default", DEFAULT + "impl Calc for int {} int main() { return 0; }",
     ("missing static method calc::base",)),
    ("TRAIT-STATIC", "wrong-concrete-signature", TRAIT
     + "impl Rank for int { static int rank(bool x) { return 0; } } int main() { return 0; }",
     ("signature mismatch",)),
]
ENUM = "enum Status { Ready, Failed(int) } "
ENUM_PARAM = "int resolve(Status status) { match (status) { "
ENUM_OK = ENUM + ENUM_PARAM + (
    "Status::Ready => { return 7; }, Status::Failed(code) => { return code; } "
    "} } int main() { return resolve(Status::Ready) + resolve(Status::Failed(35)); }"
)
ADT_CHECKS = [
    ("ADT-ENUM", "enum-tagged-scalar-payload", ENUM_OK, ()),
    ("ADT-ENUM", "constructor-wrong-type", ENUM + "int main() { Status value = Status::Failed(true); return 0; }",
     ("type mismatch in payload of status::failed",)),
    ("ADT-MATCH", "absent-match-arm", ENUM + ENUM_PARAM
     + "Status::Failed(code) => { return code; } } } int main() { return 0; }",
     ("non-exhaustive match for status: missing ready",)),
    ("ADT-MATCH", "duplicate-match-arm", ENUM + ENUM_PARAM + (
        "Status::Ready => { return 0; }, Status::Ready => { return 1; }, "
        "Status::Failed(code) => { return code; } } } int main() { return 0; }"
     ), ("duplicate match arm status::ready",)),
    ("ADT-MATCH", "arm-from-another-enum", "enum Other { Ready } " + ENUM + ENUM_PARAM + (
        "Other::Ready => { return 0; }, Status::Failed(code) => { return code; } "
        "} } int main() { return 0; }"
     ), ("wrong enum in match pattern",)),
]
OPTION_RESULT_RUNTIME = """
int option_value(Option<int> v) {
    match (v) {
        Option::Some(n) => { return n; },
        Option::None => { return 3; }
    }
}
int result_value(Result<int, bool> v) {
    match (v) {
        Result::Ok(n) => { return n; },
        Result::Err(e) => { if (e) { return 4; } return 0; }
    }
}
int main() {
    return option_value(Option<int>::Some(20)) + option_value(Option<int>::None)
         + result_value(Result<int, bool>::Ok(15)) + result_value(Result<int, bool>::Err(true));
}
"""
ADT_CHECKS += [
    ("ADT-OPTION-RESULT", "typed-option-and-result-construction", OPTION_RESULT_RUNTIME, ()),
    ("ADT-OPTION-RESULT", "nested-standard-enum-type",
     "int main() { Option<Result<int, bool>> v = Option<Result<int, bool>>::Some(Result<int, bool>::Ok(42)); return 0; }",
     ()),
    ("ADT-OPTION-RESULT", "result-err-incorrect-payload",
     "int main() { Result<int, bool> v = Result<int, bool>::Err(9); return 0; }",
     ("type mismatch in payload of result::err",)),
    ("ADT-OPTION-RESULT", "option-incompatible-instantiations",
     "int main() { Option<bool> v = Option<int>::Some(42); return 0; }",
     ("expected option(bool), found option(int)",)),
    ("ADT-OPTION-RESULT", "option-non-exhaustive-match",
     "int extract(Option<int> v) { match (v) { Option::Some(n) => { return n; } } } int main() { return 0; }",
     ("non-exhaustive match for option: missing none",)),
]
GENERIC_OPTION_DECL = """
Option<T> wrap<T>(T value) { return Option<T>::Some(value); }
T unwrap_or<T>(Option<T> value, T fallback) {
    match (value) {
        Option::Some(found) => { return found; },
        Option::None => { return fallback; }
    }
}
"""
GENERIC_OPTION_RESULT_RUNTIME = GENERIC_OPTION_DECL + """
Result<T, E> checked<T, E>(T ok, E err, bool success) {
    if (success) { return Result<T, E>::Ok(ok); }
    return Result<T, E>::Err(err);
}
int value(Result<int, bool> result) {
    match (result) {
        Result::Ok(number) => { return number; },
        Result::Err(error) => { if (error) { return 7; } return 3; }
    }
}
bool nested_present<T, E>(Option<Result<T, E>> nested) {
    match (nested) {
        Option::None => { return false; },
        Option::Some(result) => {
            match (result) {
                Result::Ok(number) => { return true; },
                Result::Err(error) => { return false; }
            }
        }
    }
}
int main() {
    if (!nested_present(Option<Result<int, bool>>::Some(Result<int, bool>::Ok(1)))) { return 0; }
    int a = unwrap_or(wrap(20), 0);
    int b = unwrap_or(Option<int>::None, 2);
    int c = value(checked(13, false, true));
    return a + b + c + value(checked(9, true, false));
}
"""
ADT_CHECKS += [
    ("ADT-PARAMETRIC-WRAPPERS", "generic-wrappers-and-two-leaf-parameters", GENERIC_OPTION_RESULT_RUNTIME, ()),
    ("ADT-PARAMETRIC-WRAPPERS", "infer-from-wrapper-alone",
     "bool present<T>(Option<T> v) { match (v) { Option::Some(x) => { return true; }, "
     "Option::None => { return false; } } } int main() { if (present(Option<int>::None)) { return 1; } return 0; }",
     ()),
    ("ADT-PARAMETRIC-WRAPPERS", "reject-conflicting-wrapper-and-leaf",
     GENERIC_OPTION_DECL + "int main() { if (unwrap_or(Option<int>::None, true)) { return 1; } return 0; }",
     ("type mismatch", "conflict", "incompatible")),
    ("ADT-PARAMETRIC-WRAPPERS", "reject-return-only-type-parameter",
     "Option<T> empty<T>() { return Option<T>::None; } int main() { return 0; }",
     ("infer", "parameter")),
    ("ADT-PARAMETRIC-WRAPPERS", "reject-wrapper-as-direct-leaf",
     "T id<T>(T value) { return value; } int main() { Option<int> v = id(Option<int>::None); return 0; }",
     ("generic", "copy", "unsupported")),
]
TRY_LANGUAGE_RUNTIME = """
Option<T> passthrough<T>(Option<T> value) {
    T unwrapped = value?;
    return Option<T>::Some(unwrapped);
}
Option<int> increment(Option<int> value) {
    return Option<int>::Some(passthrough(value)? + 1);
}
Result<int, bool> increase(Result<int, bool> value) {
    int x = value?;
    return Result<int, bool>::Ok(x + 2);
}
Option<bool> project_option(Option<Option<int>> value) {
    return Option<bool>::Some(value?? > 0);
}
Result<bool, bool> project_result(Result<int, bool> value) {
    return Result<bool, bool>::Ok(value? > 0);
}
int option_score(Option<int> value) {
    match (value) {
        Option::Some(n) => { return n; },
        Option::None => { return 7; }
    }
}
int result_score(Result<int, bool> value) {
    match (value) {
        Result::Ok(n) => { return n; },
        Result::Err(e) => { if (e) { return 5; } return 3; }
    }
}
int main() {
    match (project_option(Option<Option<int>>::Some(Option<int>::Some(1)))) {
        Option::Some(flag) => { if (!flag) { return 1; } },
        Option::None => { return 2; }
    }
    match (project_option(Option<Option<int>>::Some(Option<int>::None))) {
        Option::Some(flag) => { return 3; },
        Option::None => {}
    }
    match (project_result(Result<int, bool>::Err(false))) {
        Result::Ok(flag) => { return 4; },
        Result::Err(flag) => { if (flag) { return 5; } }
    }
    match (project_result(Result<int, bool>::Ok(3))) {
        Result::Ok(flag) => { if (!flag) { return 6; } },
        Result::Err(flag) => { return 7; }
    }
    return option_score(increment(Option<int>::Some(10))) + option_score(increment(Option<int>::None))
         + result_score(increase(Result<int, bool>::Ok(17))) + result_score(increase(Result<int, bool>::Err(true)));
}
"""
TRY_ORDER_RUNTIME = """
int add(int a, int b) { return a + b; }
Option<int> short_and(Option<int> value) {
    if (false && value? > 0) { return Option<int>::Some(99); }
    return Option<int>::Some(20);
}
Option<int> short_or(Option<int> value) {
    if (true || value? > 0) { return Option<int>::Some(17); }
    return Option<int>::Some(98);
}
Result<int, bool> argument_order(Result<int, bool> value) {
    return Result<int, bool>::Ok(add(value?, 1 / 0));
}
int main() {
    match (argument_order(Result<int, bool>::Err(true))) {
        Result::Ok(n) => { return n; },
        Result::Err(e) => { if (!e) { return 0; } }
    }
    match (short_and(Option<int>::None)) {
        Option::Some(n) => { if (n != 20) { return 0; } },
        Option::None => { return 1; }
    }
    match (short_or(Option<int>::None)) {
        Option::Some(n) => { return n + 25; },
        Option::None => { return 2; }
    }
}
"""
TRY_ONCE_RUNTIME = """
Option<int> observe_option(bool good) {
    if (good) {
        int logged = print_text("option some evaluated");
        return Option<int>::Some(40);
    }
    int logged = print_text("option none evaluated");
    return Option<int>::None;
}
Result<int, bool> observe_result(bool good) {
    if (good) {
        int logged = print_text("result ok evaluated");
        return Result<int, bool>::Ok(2);
    }
    int logged = print_text("result err evaluated");
    return Result<int, bool>::Err(true);
}
Option<int> unwrap_option(bool good) {
    int n = observe_option(good)?;
    return Option<int>::Some(n);
}
Result<int, bool> unwrap_result(bool good) {
    int n = observe_result(good)?;
    return Result<int, bool>::Ok(n);
}
int main() {
    Option<int> ignored_none = unwrap_option(false);
    Result<int, bool> ignored_err = unwrap_result(false);
    match (unwrap_option(true)) {
        Option::Some(a) => {
            match (unwrap_result(true)) {
                Result::Ok(b) => { return a + b; },
                Result::Err(e) => { return 0; }
            }
        },
        Option::None => { return 0; }
    }
}
"""
ADT_CHECKS += [
    ("ADT-TRY", "check-option-result-propagation", TRY_LANGUAGE_RUNTIME, ()),
    ("ADT-TRY", "reject-plain-return-context",
     "int bad(Option<int> value) { return value?; } int main() { return 0; }",
     ("postfix '?' on option requires an enclosing option result",)),
    ("ADT-TRY", "reject-conversion-of-result-error-type",
     "Result<int, int> bad(Result<int, bool> value) { int n = value?; return Result<int, int>::Ok(n); } int main() { return 0; }",
     ("type mismatch in postfix '?' result error type",)),
    ("ADT-TRY", "reject-option-in-result-context",
     "Result<int, bool> bad(Option<int> value) { int n = value?; return Result<int, bool>::Ok(n); } int main() { return 0; }",
     ("postfix '?' on option requires an enclosing option result",)),
    ("ADT-TRY", "reject-result-in-option-context",
     "Option<int> bad(Result<int, bool> value) { int n = value?; return Option<int>::Some(n); } int main() { return 0; }",
     ("postfix '?' on result requires an enclosing result result",)),
    ("ADT-TRY", "reject-non-wrapper-operand",
     "Option<int> bad(int value) { int n = value?; return Option<int>::Some(n); } int main() { return 0; }",
     ("postfix '?' requires a standard option or result operand, found int",)),
    ("ADT-TRY", "reject-implicit-host-result-conversion",
     "Result<int, bool> bad(IntResult value) { int n = value?; return Result<int, bool>::Ok(n); } int main() { return 0; }",
     ("postfix '?' requires a standard option or result operand, found intresult",)),
]
EXPECTED_STAGES = {
    "exclusive-parent-suspended": "ownership", "explicit-exclusivity-not-escalated": "type",
    **{ident: "type" for _, ident, _, hints in ADT_CHECKS if hints},
}
# Expected scalar counts and exact UTF-8 bytes use Python's Unicode oracle,
# independently of the DUR runtime implementation.
TEXT_SAMPLE = "я👩‍💻"
TEXT_SCALAR_RUNTIME = f"""int main() {{
    string s = "{TEXT_SAMPLE}";
    if (text_len(s) != {len(TEXT_SAMPLE.encode("utf-8"))} || text_scalar_count(s) != {len(TEXT_SAMPLE)}) {{ return 1; }}
    if (int_result_or(try_text_scalar_at(s, 3), -1) != {ord(TEXT_SAMPLE[3])}) {{ return 2; }}
    if (int_result_code(try_text_scalar_at(s, 4)) != 1) {{ return 3; }}
    Bytes fallback = bytes_from_hex("ff");
    BytesResult slice = try_text_scalar_slice_utf8(s, 1, 3);
    if (!text_eq(bytes_to_hex(bytes_result_or(slice, fallback)), "{TEXT_SAMPLE[1:3].encode("utf-8").hex()}")) {{ return 4; }}
    if (bytes_result_code(try_text_scalar_slice_utf8(s, -1, 3)) != 1) {{ return 5; }}
    return 42;
}}"""
HOST_RUNTIME = [
    ("OWN-MUT-RETURN-ORIGIN", "mutable-return-from-loop-emits-native", BYTE_RETURN_LOOP_RUNTIME, "42"),
    ("OWN-MUT-RETURN-ORIGIN", "mutable-return-relay-runtime", MUTABLE_VIEW_RUNTIME, "42"),
    ("OWN-MUT-RETURN-ORIGIN", "mutable-origin-excludes-unrelated-argument-runtime", MUTABLE_UNRELATED_ARG_RUNTIME, "42"),
    ("ADT-TRY", "operand-evaluated-exactly-once", TRY_ONCE_RUNTIME,
     ("option none evaluated", "result err evaluated", "option some evaluated", "result ok evaluated", "42")),
    ("OWN-RETURN-ORIGIN", "borrow-return-relay-then-move", RETURN_VIEW_RUNTIME, "42"),
    ("LIB-UNICODE-SCALAR", "unicode-count-index-slice", TEXT_SCALAR_RUNTIME, "42"),
    ("OWN-SHARED-REBORROW", "shared-snapshot-observable", SHARED_SNAPSHOT_RUNTIME, "142"),
    ("OWN-REBORROW", "new-value-after-chain", REBORROW_RUNTIME, "99"),
    ("OWN-LOAN-END", "snapshots-survive-move", (ROOT / "examples" / "ownership141.dur").read_text(encoding="utf-8"), "142"),
]
SCOPED_APP = "module app scoped; "
SCOPED_FILES = (("lib/math.dur", "module lib.math; pub int value() { return hidden(); } int hidden() { return 42; }"),)
SCOPED_SHARED_NAMES = (
    ("lib/left.dur", "module lib.left; pub int value() { return hidden(); } int hidden() { return 20; }"),
    ("lib/right.dur", "module lib.right; pub int value() { return hidden(); } int hidden() { return 22; }"),
)
SCOPED_RUNTIME = SCOPED_APP + "import lib.left; import lib.right; int main() { return lib.left.value() + lib.right.value(); }"
SCOPED_CHECKS = [
    ("MOD-QUALIFIED-VIS", "qualified-public-function",
     SCOPED_APP + "import lib.math; int main() { return lib.math.value(); }",
     SCOPED_FILES, ()),
    ("MOD-QUALIFIED-VIS", "qualified-private-function",
     SCOPED_APP + "import lib.math; int main() { return lib.math.hidden(); }",
     SCOPED_FILES, ("function 'lib.math.hidden' is private",)),
    ("MOD-QUALIFIED-VIS", "unqualified-import-function",
     SCOPED_APP + "import lib.math; int main() { return value(); }",
     SCOPED_FILES, ("unknown local function 'value'",)),
    ("MOD-QUALIFIED-VIS", "missing-direct-import",
     SCOPED_APP + "import lib.helper; int main() { return lib.math.value(); }",
     SCOPED_FILES + (("lib/helper.dur", "module lib.helper; import lib.math; pub int helper() { return lib.math.value(); }"),),
     ("module 'lib.math' is not directly imported",)),
]
SCOPED_TYPES_FILE = (
    "module lib.codec; pub enum Frame { Data(int), Empty } "
    "enum Hidden { Data(int) } pub struct Point { int x; } "
)
SCOPED_TYPES_FILES = (("lib/codec.dur", SCOPED_TYPES_FILE),)
SCOPED_TYPES_RUNTIME = SCOPED_APP + "import lib.codec; " + """
int main() {
    lib.codec.Frame f = lib.codec.Frame::Data(41);
    lib.codec.Point p = lib.codec.Point { x: 1 };
    match (f) {
        lib.codec.Frame::Data(n) => { return n + p.x; },
        lib.codec.Frame::Empty => { return 0; }
    }
}
"""
SCOPED_CHECKS += [
    ("MOD-QUALIFIED-TYPES", "qualified-public-enum-and-record",
     SCOPED_TYPES_RUNTIME, SCOPED_TYPES_FILES, ()),
    ("MOD-QUALIFIED-TYPES", "qualified-private-type-rejected",
     SCOPED_APP + "import lib.codec; int main() { lib.codec.Hidden value = lib.codec.Hidden::Data(4); return 0; }",
     SCOPED_TYPES_FILES, ("type 'lib.codec.hidden' is private",)),
    ("MOD-QUALIFIED-TYPES", "nested-private-type-cannot-leak",
     SCOPED_APP + "import lib.codec; int main() { return 0; }",
     (("lib/codec.dur", SCOPED_TYPES_FILE + "pub Option<Hidden> leak() { return Option<Hidden>::None; }"),),
     ("public declaration exposes private type 'hidden'",)),
    ("MOD-QUALIFIED-TYPES", "unqualified-imported-type-rejected",
     SCOPED_APP + "import lib.codec; int main() { Frame value = lib.codec.Frame::Data(4); return 0; }",
     SCOPED_TYPES_FILES, ("unknown local type", "unqualified")),
]
SCOPED_TRAIT_FILE = (
    "module lib.measure; pub trait Scale { static int value(Self x); "
    "static int read(Self x) { return Scale::Self::value(x) + adjustment(); } } "
    "int adjustment() { return 7; } trait Local {}"
)
SCOPED_TRAIT_FILES = (("lib/measure.dur", SCOPED_TRAIT_FILE),)
SCOPED_TRAIT_MAIN = SCOPED_APP + "import lib.measure; "
SCOPED_TRAIT_RUNTIME = SCOPED_TRAIT_MAIN + (
    "impl lib.measure.Scale for int { static int value(int x) { return x; } } "
    "T preserve<T: lib.measure.Scale>(T x) { return x; } "
    "int adjustment() { return 999; } "
    "int main() { return lib.measure.Scale::int::read(preserve(35)); }"
)
SCOPED_CHECKS += [
    ("MOD-QUALIFIED-TRAITS", "qualified-public-trait",
     SCOPED_TRAIT_RUNTIME, SCOPED_TRAIT_FILES, ()),
    ("MOD-QUALIFIED-TRAITS", "qualified-private-trait-rejected",
     SCOPED_TRAIT_MAIN + "impl lib.measure.Local for int {} int main() { return 0; }",
     SCOPED_TRAIT_FILES, ("trait 'lib.measure.local' is private",)),
    ("MOD-QUALIFIED-TRAITS", "private-trait-bound-cannot-leak",
     SCOPED_TRAIT_MAIN + "int main() { return 0; }",
     (("lib/measure.dur", SCOPED_TRAIT_FILE + " pub T leak<T: Local>(T x) { return x; }"),),
     ("public declaration exposes private trait 'local'",)),
    ("MOD-QUALIFIED-TRAITS", "transitive-trait-bound-rejected",
     SCOPED_APP + "import wrapper; T preserve<T: lib.measure.Scale>(T x) { return x; } int main() { return 0; }",
     SCOPED_TRAIT_FILES + (("wrapper.dur", "module wrapper; import lib.measure;"),),
     ("module 'lib.measure' is not directly imported",)),
]
BORROW_RETURN_CHECKS = [
    ("OWN-SCALAR-RETURN-ORIGIN", "scalar-return-relay-then-access", SCALAR_MUTABLE_VIEW_RUNTIME, ()),
    ("OWN-SCALAR-RETURN-ORIGIN", "boolean-and-integer-reference-kinds-follow-payload", SCALAR_BOOLEAN_VIEW_RUNTIME, ()),
    ("OWN-MUT-RETURN-ORIGIN", "mutable-return-relay-then-access", MUTABLE_VIEW_RUNTIME, ()),
    ("OWN-MUT-RETURN-ORIGIN", "mutable-origin-excludes-unrelated-argument", MUTABLE_UNRELATED_ARG_RUNTIME, ()),
    ("OWN-RETURN-ORIGIN", "return-annotated-input", RETURN_VIEW_RUNTIME, ()),
    ("OWN-RETURN-ORIGIN", "shared-return-from-exclusive-input",
     "ref Bytes freeze(mut ref Bytes source) from source { return ref source; } int main() { " + MUT
     + "ref Bytes r = freeze(mut ref owner); int read = bytes_get(borrow_bytes(r), 0); "
       'int replaced = replace_bytes(mut ref owner, bytes_from_hex("22")); return read; }', ()),
]
STAGES = [
    ("OWN-SCALAR-RETURN-ORIGIN", "scalar-ref-cannot-escape-local",
     "ref int bad(ref int origin) from origin { int local = 42; return ref local; } int main() { return 0; }",
     ("dur-o005:",), "ownership"),
    ("OWN-SCALAR-RETURN-ORIGIN", "scalar-ref-cannot-change-origin",
     "ref bool bad(ref bool origin, ref bool other) from origin { return ref other; } int main() { return 0; }",
     ("dur-o005:",), "ownership"),
    ("OWN-SCALAR-RETURN-ORIGIN", "live-exclusive-scalar-forbids-source-read",
     SCALAR_MUTABLE_VIEW + "int main() { mut int value = 40; mut ref int loan = int_relay(mut ref value); "
     "int prior = value; return prior + *loan; }",
     ("dur-o002:",), "ownership"),
    ("OWN-SCALAR-RETURN-ORIGIN", "live-exclusive-scalar-forbids-source-write",
     SCALAR_MUTABLE_VIEW + "int main() { mut int value = 40; mut ref int loan = int_relay(mut ref value); "
     "value = 1; return *loan; }",
     ("dur-o002:",), "ownership"),
    ("OWN-SCALAR-RETURN-ORIGIN", "shared-deref-cannot-be-written",
     "int main() { mut int value = 1; ref int loan = ref value; *loan = 42; return value; }",
     ("dereference assignment requires a mutable scalar reference: loan",), "type"),
    ("OWN-SCALAR-RETURN-ORIGIN", "scalar-ref-origin-requires-matching-type",
     "ref bool bad(ref int origin) from origin { bool local = false; return ref local; } int main() { return 0; }",
     ("return lifetime origin 'origin' must name a borrowed bool parameter",), "type"),
    ("OWN-MUT-RETURN-ORIGIN", "mutable-result-requires-exclusive-source",
     "mut ref Bytes wrong(ref Bytes source) from source { return source; } int main() { return 0; }",
     ("exclusive return lifetime origin 'source' must name a mut ref bytes parameter",), "type"),
    ("OWN-MUT-RETURN-ORIGIN", "mutable-result-from-wrong-parameter",
     "mut ref Bytes wrong(mut ref Bytes a, mut ref Bytes b) from a { return mut ref b; } int main() { return 0; }",
     ("dur-o005:",), "ownership"),
    ("OWN-MUT-RETURN-ORIGIN", "mutable-result-from-local-owner",
     "mut ref Bytes wrong(mut ref Bytes input) from input { " + MUT + "return mut ref owner; } int main() { return 0; }",
     ("dur-o005:",), "ownership"),
    ("OWN-MUT-RETURN-ORIGIN", "mutable-result-conflicts-with-owner-move",
     MUTABLE_VIEW_BYTES + "int main() { " + MUT
     + "mut ref Bytes r = relay_mut(mut ref owner); own Bytes moved = move owner; "
       'return replace_bytes(r, bytes_from_hex("31")); }',
     ("dur-o002:",), "ownership"),
    ("OWN-MUT-RETURN-ORIGIN", "mutable-result-conflicts-with-parent-mutation",
     MUTABLE_VIEW_BYTES + "int main() { " + MUT
     + "mut ref Bytes p = mut ref owner; mut ref Bytes r = relay_mut(p); "
       'int n = replace_bytes(p, bytes_from_hex("31")); return replace_bytes(r, bytes_from_hex("32")); }',
     ("dur-o002:",), "ownership"),
    ("OWN-RETURN-ORIGIN", "missing-return-origin",
     "ref Bytes wrong(ref Bytes input) { return ref input; } int main() { return 0; }",
     ("returning borrowed bytes requires 'from parameter'",), "type"),
    ("OWN-RETURN-ORIGIN", "ref-from-wrong-parameter",
     "ref Bytes wrong(ref Bytes a, ref Bytes b) from a { return b; } int main() { return 0; }",
     ("dur-o005:",), "ownership"),
    ("OWN-RETURN-ORIGIN", "ref-from-local-owner",
     "ref Bytes wrong(ref Bytes input) from input { " + OWN + "return ref owner; } int main() { return 0; }",
     ("dur-o005:",), "ownership"),
    ("OWN-RETURN-ORIGIN", "return-loan-conflicts-with-move",
     RELAY_BYTES + "int main() { " + OWN
     + "ref Bytes r = relay(ref owner); own Bytes moved = move owner; return bytes_get(borrow_bytes(r), 0); }",
     ("dur-o002:",), "ownership"),
    ("LIB-UNICODE-SCALAR", "bool-scalar-index-rejected",
     'int main() { IntResult result = try_text_scalar_at("я", true); return 0; }',
     ("type mismatch",), "type"),
    ("LEX-UTF", "invalid-utf8-input", b"int main() { return 0; } // bad byte \xff", ("utf-8",), "load"),
    ("TYPE-SCALAR", "bad-type-diagnostic-stage", "int main() { int x = true; return x; }", ("type mismatch",), "type"),
    ("OWN-TRANSFER", "moved-source-diagnostic-stage",
     "int main() { " + OWN + 'own Bytes next = move owner; ref Bytes view = ref owner; ' + USE + " }",
     ("dur-o001:",), "ownership"),
    ("OWN-SHARED-REBORROW", "parent-cannot-bypass-exclusive-child",
     "int combine(ref Bytes a, ref Bytes b) { return bytes_len(borrow_bytes(a)) + bytes_len(borrow_bytes(b)); } "
     "int main() { " + BORROW_PARENT + "mut ref Bytes child = mut ref parent; ref Bytes view = ref child; "
     "return combine(ref parent, view); }",
     ("dur-o002:",), "ownership"),
]
# Exact selected front-end diagnostics, with project-relative paths and source byte offsets.
# Use literal fixtures and expectations independent of the DUR lexer/resolver.
FRONTEND_CHECKS = [
    ("PARSE-BYTE-OFFSET", "project-lexer-utf8-byte-offset",
     "// π 😀\r\nmodule app; int main() { return @; }", (),
     "main.dur: byte 44: unsupported character", "load"),
    ("PARSE-BYTE-OFFSET", "imported-parser-keeps-original-byte-and-import-site",
     "module app scoped;\nimport lib.bug;\nint main() { return 0; }",
     (("lib/bug.dur", "// é 😀\r\nmodule lib.bug;\r\npub int value() { return +; }"),),
     "main.dur: byte 19: import lib.bug: lib/bug.dur: byte 54: expected expression", "load"),
    ("DECL-SCOPE", "local-cannot-reference-later-binding",
     "int main() { int early = late; int late = 42; return early; }", (),
     "main: unknown variable: late", "type"),
    ("DECL-SCOPE", "local-cannot-initialize-from-itself",
     "int main() { int count = count + 1; return count; }", (),
     "main: unknown variable: count", "type"),
    ("DECL-SCOPE", "local-not-visible-after-branch",
     "int main() { if (true) { int inner = 42; } return inner; }", (),
     "main: unknown variable: inner", "type"),
    ("DECL-SCOPE", "scoped-local-hides-callable-name",
     "module app scoped; int identity() { return 42; } "
     "int main() { int identity = 3; return identity(); }", (),
     "main.dur: main: local binding is not callable: identity", "load"),
    ("EXPR-PRECEDENCE", "postfix-increment-is-not-an-expression",
     "int main() { mut int count = 0; count++; return count; }", (),
     "main.dur: byte 37: increment and decrement are not supported", "load"),
    ("MOD-IMPORT-GRAPH", "ordered-nested-import-cycle",
     "module app scoped;\nimport lib.left;\nint main() { return 0; }",
     (("lib/left.dur", "module lib.left;\nimport lib.deep.right;\n"),
      ("lib/deep/right.dur", "module lib.deep.right;\nimport lib.leaf;\n"),
      ("lib/leaf.dur", "module lib.leaf;\nimport lib.left;\n")),
     "main.dur: byte 19: import lib.left: lib/left.dur: byte 17: import lib.deep.right: "
     "lib/deep/right.dur: byte 23: import lib.leaf: lib/leaf.dur: byte 17: import lib.left: "
     "import cycle: lib/left.dur -> lib/deep/right.dur -> lib/leaf.dur -> lib/left.dur", "load"),
]
DIAMOND_FILES = (
    ("lib/left.dur", "module lib.left; import lib.common; "
     "pub int value() { return lib.common.factor() * 3; }"),
    ("lib/right.dur", "module lib.right; import lib.common; "
     "pub int value() { return lib.common.factor() * 4; }"),
    ("lib/common.dur", "module lib.common; pub int factor() { return private_factor(); } "
     "int private_factor() { return 6; }"),
)
MODULE_NATIVE_CASES = [
    ("MOD-QUALIFIED-VIS", "scoped-duplicate-names-native", SCOPED_RUNTIME, SCOPED_SHARED_NAMES),
    ("MOD-QUALIFIED-TYPES", "scoped-public-enum-and-record-native", SCOPED_TYPES_RUNTIME, SCOPED_TYPES_FILES),
    ("MOD-QUALIFIED-TRAITS", "scoped-public-trait-native", SCOPED_TRAIT_RUNTIME, SCOPED_TRAIT_FILES),
    ("MOD-IMPORT-GRAPH", "scoped-shared-dependency-diamond",
     SCOPED_APP + "import lib.left; import lib.right; "
     "int main() { return lib.left.value() + lib.right.value(); }", DIAMOND_FILES),
]
# All paths and commands come from this suite. Native fixtures are scalar-only, have no
# capabilities or external dependencies, and are executed with explicit timeouts.
def trunc_div(a, b):
    q = abs(a) // abs(b)
    return -q if (a < 0) != (b < 0) else q

def arithmetic_oracle():
    # Exhaust all 19 x 8 signed pairs; constant expected results come from independent Python.
    data = [(a, b) for a in range(-9, 10) for b in (-7, -4, -2, -1, 1, 2, 4, 7)]
    lines = ["int pair(int a, int b, int q, int r) { if (a / b != q || a % b != r) { return 1; } return 0; }",
             "int main() { mut int mismatches = 0;"]
    for a, b in data:
        q = trunc_div(a, b)
        r = a - b * q
        lines.append(f"mismatches += pair({a}, {b}, {q}, {r});")
    return "\n".join(lines + ["return mismatches; }"])

def runtime_cases():
    return [
        ("OWN-SCALAR-RETURN-ORIGIN", "scalar-mutation-relay-native", SCALAR_MUTABLE_VIEW_RUNTIME, "42", None),
        ("OWN-SCALAR-RETURN-ORIGIN", "boolean-read-and-write-native", SCALAR_BOOLEAN_VIEW_RUNTIME, "42", None),
        ("DECL-SCOPE", "nested-shadowing-does-not-escape",
         "int main() { int outside = 7; mut int score = 0; "
         "if (true) { int outside = outside * 5; score = outside; } return outside + score; }",
         "42", None),
        ("EXPR-PRECEDENCE", "arithmetic-precedence-and-left-associativity",
         "int main() { int p = 2 + 3 * 4; int a = 48 / 4 / 3; int s = 36 - 8 - 4; "
         "if (p != 14 || a != 4 || s != 24) { return 0; } "
         "if ((4 + 3) * 2 == 14 && -2 * 3 == -6) { return p + a + s; } return 0; }",
         "42", None),
        ("EXPR-PRECEDENCE", "operator-precedence-controls-what-can-trap",
         "int main() { if (true || false && 1 / 0 > 0) { "
         "if (3 + 2 < 7 == true) { return 42; } } return 0; }",
         "42", None),
        ("EXPR-ORDER", "binary-left-operand-traps-before-right",
         "int main() { return (1 % 0) + (1 / 0); }", None, "remainder by zero"),
        ("NUM-DIV", "signed-division-grid", arithmetic_oracle(), "0", None),
        ("ADT-MATCH", "match-dispatch-both-variants", ENUM_OK, "42", None),
        ("ADT-OPTION-RESULT", "all-four-option-result-discriminants", OPTION_RESULT_RUNTIME, "42", None),
        ("ADT-TRY", "try-returns-all-four-outcomes", TRY_LANGUAGE_RUNTIME, "42", None),
        ("ADT-TRY", "try-respects-short-circuit-and-argument-order", TRY_ORDER_RUNTIME, "42", None),
        ("ADT-PARAMETRIC-WRAPPERS", "generic-wrapper-native-dispatch", GENERIC_OPTION_RESULT_RUNTIME, "42", None),
        ("NUM-DIV", "signed-min-divide-negative-one",
         "int main() { int min = -9223372036854775807 - 1; return min / -1; }", None, "division overflow"),
        ("NUM-CHECKED", "signed-min-negation",
         "int main() { int min = -9223372036854775807 - 1; return -min; }", None, "negation overflow"),
        ("EXPR-INDEX", "bounds-negative",
         "int main() { int[2] a = [5, 6]; return a[-1]; }", None, "index out of bounds"),
        ("TRAIT-DEFAULT", "native-inherited-implementation", INHERIT + DEFAULT_CALL, "42", None),
        ("TRAIT-DEFAULT", "native-overridden-implementation", OVERRIDE + DEFAULT_CALL, "40", None),
        ("TRAIT-STATIC", "static-dispatch-value", TRAIT + IMPL + "int main() { return Rank::int::rank(41); }", "42", None),
        ("EXPR-SHORT", "skip-trapping-rhs",
         "bool trouble(int x) { return 1 / x > 0; } int main() { if (false && trouble(0)) { return 3; } if (true || trouble(0)) { return 77; } return 2; }", "77", None),
        ("EXPR-INDEX", "bounds-valid", "int main() { int[3] a = [5, 6, 8]; return a[2] + a[0]; }", "13", None),
        ("EXPR-INDEX", "bounds-invalid", "int main() { int[2] a = [5, 6]; return a[2]; }", None, "index out of bounds"),
        ("NUM-CHECKED", "signed-max-plus-one", "int main() { return 9223372036854775807 + 1; }", None, "addition overflow"),
        ("NUM-DIV", "division-by-zero", "int main() { return 1 / 0; }", None, "division by zero"),
        ("EXPR-ORDER", "first-argument-traps-first",
         "int f(int a, int b) { return a + b; } int main() { return f(1 / 0, 1 % 0); }", None, "division by zero"),
        ("NUM-FLOAT", "finite-round-trip",
         "int main() { float64 v = 0.25 + 0.50; if (v == 0.75) { return 75; } return 0; }", "75", None),
        ("NUM-FLOAT", "reject-infinite-result",
         "int main() { float64 v = 1.0e308 * 2.0; if (v > 0.0) { return 1; } return 0; }", None, "multiplication overflow"),
        ("NUM-FLOAT", "zero-over-negative-zero",
         "int main() { float64 v = 0.0 / -0.0; if (v == 0.0) { return 1; } return 0; }", None, "division by zero"),
    ]

def demand(ok, reason):
    if not ok:
        raise ValueError(reason)

def linked_rules(groups, rules_text):
    old = {case: rule for rule, cases in HISTORICAL_RULES.items() for case in cases}
    count = sum(map(len, HISTORICAL_RULES.values()))
    actual = [c["id"] for g in groups for c in g["cases"]]
    demand(len(old) == count == len(actual) and set(actual) == set(old),
           "historical fixture to rule mapping is incomplete or ambiguous")
    suites = (CHECKS, TRAIT_CHECKS, ADT_CHECKS, HOST_RUNTIME, runtime_cases(), SCOPED_CHECKS,
              BORROW_RETURN_CHECKS, STAGES, FRONTEND_CHECKS, MODULE_NATIVE_CASES)
    required = set(old.values()) | {case[0] for suite in suites for case in suite}
    all_ids = actual + [case[1] for suite in suites for case in suite]
    demand(len(all_ids) == len(set(all_ids)), "conformance fixture IDs must be unique")
    documented = re.findall(r"^### `([A-Z-]+)`$", rules_text, re.MULTILINE)
    demand(set(documented) == required and len(documented) == len(required),
           "rule document and tested rules differ; every selected rule needs one definition")
    return old

def invoke(argv, cwd, env, timeout=60):
    return subprocess.run(list(map(str, argv)), cwd=cwd, env=env, encoding="utf-8",
                          capture_output=True, timeout=timeout, check=False)

def success(out, op):
    demand(out.returncode == 0, f"{op} exit={out.returncode}: {out.stderr[:1800]}")

def write_project_support(folder, files):
    # Only fixture paths from this script, not input supplied by the compiler.
    for name, text in files:
        demand(re.fullmatch(r"(?:[a-z][a-z0-9_]*/)*[a-z][a-z0-9_]*\.dur", name),
               "invalid support source path")
        out = folder.joinpath(*name.split("/"))
        demand(not out.exists(), "support source would overwrite another fixture")
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(text.encode("utf-8"))


def isolated_checker(tool, folder, env, empty, source, hints, expected_stage=None, files=(), *, exact=False):
    src = folder / 'main.dur'
    fixture = source.encode("utf-8") if isinstance(source, str) else source
    src.write_bytes(fixture + b"\n")
    write_project_support(folder, files)
    isolated = {**env, "PATH": str(empty), "CARGO": str(empty / 'cargo'), "RUSTC": str(empty / 'rustc')}
    out = invoke([tool, 'check-json', src], folder, isolated)
    report = legacy.parse(out.stdout)
    demand(isinstance(report, dict) and not out.stderr, "expected checker JSON without stderr")
    if not hints:
        demand(out.returncode == 0 and report.get('ok') is True and report.get('diagnostic', 1) is None,
               f"expected successful isolated check: {report}")
        return
    diag = report.get('diagnostic')
    demand(out.returncode == 1 and report.get('ok') is False and isinstance(diag, dict)
           and diag.get('severity') == 'error', "expected an ordinary checker rejection")
    legacy.validate_diagnostic_fields(diag, expected_stage)
    msg = diag.get('message')
    demand(isinstance(msg, str) and not any(s in msg.casefold() for s in (
        'could not start host', 'no such file or directory', 'not found in path', 'toolchain not installed')),
        f"invalid checker diagnostic: {msg}")
    if exact:
        # Windows displays project-relative path components with backslashes.
        demand(len(hints) == 1, "an exact diagnostic fixture must have one expectation")
        demand(msg.replace("\\", "/") == hints[0], f"expected exact diagnostic {hints[0]!r}, got {msg!r}")
    else:
        demand(any(s in msg.casefold() for s in hints), f"unexpected diagnostic: {msg}")

def check_runtime(out, value, trap):
    if trap is None:
        expected = [value] if isinstance(value, str) else list(value)
        demand(out.returncode == 0 and out.stdout.splitlines() == expected and not out.stderr,
               f"expected value {value!r}; got {out.returncode}, {out.stdout[:180]!r}, {out.stderr[:180]!r}")
    else:
        demand(out.returncode == 1 and not out.stdout and len(out.stderr.splitlines()) == 1
               and out.stderr.strip() in (f"DUR: execution trap: {trap}", f"DUR: arithmetic trap: {trap}"),
               f"expected DUR trap {trap!r}; got {out.returncode}, {out.stdout[:180]!r}, {out.stderr[:180]!r}")

def native_equal(tool, folder, env, source, value, trap, files=()):
    src = folder / "test.dur"
    src.write_text(source, encoding="utf-8")
    write_project_support(folder, files)
    exe = ".exe" if os.name == "nt" else ""
    for profile in (None, "debug", "speed", "size"):
        build = folder / ("native-" + (profile or "default") + exe)
        flags = ["--profile", profile] if profile else []
        success(invoke([tool, "build", *flags, src, build], folder, env),
                "DUR native build " + (profile or "default"))
        check_runtime(invoke([build], folder, env, 10), value, trap)
    generated = invoke([tool, "emit-rust", src], folder, env)
    success(generated, "emit-rust")
    rust = folder / "refimpl.rs"
    rust.write_text(generated.stdout, encoding="utf-8")
    for level in ("0", "3"):
        path = folder / ("opt" + level + exe)
        success(invoke(["rustc", "--edition=2021", "-C", f"opt-level={level}", "-C",
                        "overflow-checks=yes", rust, "-o", path], folder, env), "rustc -O" + level)
        check_runtime(invoke([path], folder, env, 10), value, trap)

def host_runtime(tool, folder, env, source, value):
    src = folder / "test.dur"
    src.write_text(source, encoding="utf-8")
    # The lockfile and cached host dependencies are required. No test can fetch
    # network data (the program is given neither storage nor network capability).
    isolated = {**env, "CARGO_NET_OFFLINE": "true"}
    result = invoke([tool, "run", src], folder, isolated, 300)
    check_runtime(result, value, None)

def record(rule, ident, operation, run):
    try:
        run()
        return dict(rule=rule, id=ident, operation=operation, passed=True)
    except (ValueError, KeyError, OSError, subprocess.SubprocessError) as err:
        return dict(rule=rule, id=ident, operation=operation, passed=False, error=str(err)[:2000])

def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--compiler", required=True, type=Path)
    cli.add_argument("--json", action="store_true")
    cli.add_argument("--host-runtime", action="store_true",
                     help="also run ownership programs with locked, cached Rust host dependencies")
    cli.add_argument("--require-complete", action="store_true",
                     help="exit 1 for any partial or unsupported group, even when all selected cases pass")
    cli.add_argument("--suite", choices=("2.1.4-dev", "2.1.5-dev"), default="2.1.4-dev")
    opt = cli.parse_args(argv)
    target = "DUR Next " + opt.suite
    try:
        tool = opt.compiler.resolve(strict=True)
        groups = legacy.matrix(legacy.MANIFEST, ROOT)
        historical = linked_rules(groups, RULE_DOC.read_text(encoding='utf-8'))
        env = os.environ.copy()
        for key in ("DUR_STORAGE_ROOT", "DUR_NET_ADDR"):
            env.pop(key, None)
        with tempfile.TemporaryDirectory(prefix="dur214-spec-") as name:
            root = Path(name)
            version = invoke([tool, "--version"], root, env)
            demand(version.returncode == 0 and version.stdout.strip() == target and not version.stderr,
                   "expected " + target)
            v = invoke(["rustc", "-V"], root, env)
            success(v, "rustc -V")
            # This lane tests evolution from the pinned 1.4.1 draft inventory. Its cases
            # validate selected acceptance/rejection only; they do not prove a specification.
            rows = []
            for group in groups:
                path = root / group["id"]
                path.mkdir()
                for case in group["cases"]:
                    row = legacy.case_result(tool, path, env, case)
                    rows.append(dict(rule=historical[case["id"]], group=group["id"], operation="legacy-check", **row))
            empty = root / "no-tools"
            empty.mkdir()
            ownership_checks = [(r, i, "int main() { " + body + " }", h) for r, i, body, h in CHECKS]
            for rule, ident, source, hints in ownership_checks + TRAIT_CHECKS + ADT_CHECKS + BORROW_RETURN_CHECKS:
                path = root / ident
                path.mkdir()
                rows.append(record(rule, ident, "isolated-check",
                                   lambda: isolated_checker(tool, path, env, empty, source, hints, EXPECTED_STAGES.get(ident))))
            for rule, ident, source, hints, stage in STAGES:
                path = root / ident
                path.mkdir()
                rows.append(record(rule, ident, "isolated-diagnostic-stage",
                                   lambda: isolated_checker(tool, path, env, empty, source, hints, stage)))
            for rule, ident, source, files, hints in SCOPED_CHECKS:
                path = root / ident
                path.mkdir()
                rows.append(record(rule, ident, "isolated-module-check",
                                   lambda: isolated_checker(tool, path, env, empty, source, hints, "load" if hints else None, files)))
            for rule, ident, src, files, message, stage in FRONTEND_CHECKS:
                path = root / ident
                path.mkdir()
                rows.append(record(rule, ident, "isolated-exact-frontend-diagnostic",
                                   lambda: isolated_checker(tool, path, env, empty, src, (message,),
                                                            stage, files, exact=True)))
            for rule, ident, src, files in MODULE_NATIVE_CASES:
                path = root / ident
                path.mkdir()
                rows.append(record(rule, ident, "native-profiles-and-opt0-opt3",
                                   lambda: native_equal(tool, path, env, src, "42", None, files)))
            for rule, ident, source, value, trap in runtime_cases():
                path = root / ident
                path.mkdir()
                rows.append(record(rule, ident, "native-profiles-and-opt0-opt3", lambda: native_equal(tool, path, env, source, value, trap)))
            if opt.host_runtime:
                for rule, ident, source, value in HOST_RUNTIME:
                    path = root / ident
                    path.mkdir()
                    rows.append(record(rule, ident, "native-host-run", lambda: host_runtime(tool, path, env, source, value)))
        report = dict(target=target, compiler=version.stdout.strip(), rustc=v.stdout.strip(),
                      valid=True, complete=False, host_runtime=opt.host_runtime, rules=len({r["rule"] for r in rows}), cases=len(rows), passed=sum(x["passed"] for x in rows),
                      draft_groups={g["id"]: g["coverage"] for g in groups}, results=rows)
        code = int(report["passed"] != len(rows) or opt.require_complete)
    except (ValueError, OSError, subprocess.SubprocessError) as err:
        report = dict(valid=False, complete=False, error=str(err))
        code = 2
    if opt.json:
        print(json.dumps(report, ensure_ascii=True))
    elif not report["valid"]:
        print("invalid 2.1.4 conformance run:", report["error"], file=sys.stderr)
    else:
        print(f"{target}: {report['passed']}/{report['cases']} selected cases; full conformance not established.")
        for row in report["results"]:
            if not row["passed"]:
                print(f"FAIL {row['rule']} {row['id']}: {row['error']}")
    return code

if __name__ == "__main__":
    sys.exit(main())
