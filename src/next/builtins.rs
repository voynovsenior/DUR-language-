use super::ast::Type;
use Type::{
    Bool, Bytes, BytesResult, Float, Int, IntResult, IntVec, Json, MutRefBytes, OwnBytes, RefBytes,
    Text,
};

pub struct Builtin {
    pub rust: &'static str,
    pub args: &'static [Type],
    pub out: Type,
}

pub fn resolve(name: &str) -> Option<Builtin> {
    let (rust, args, out): (&'static str, &'static [Type], Type) = match name {
        "own_bytes" => ("dur_host::ownership::own_bytes", &[Bytes], OwnBytes),
        "borrow_bytes" => ("dur_host::ownership::borrow_bytes", &[RefBytes], Bytes),
        "replace_bytes" => (
            "dur_host::ownership::replace_bytes",
            &[MutRefBytes, Bytes],
            Int,
        ),
        "try_float_to_int" => ("dur_host::results::try_float_to_int", &[Float], IntResult),
        "try_i64_from_be" => ("dur_host::results::try_i64_from_be", &[Bytes], IntResult),
        "try_bytes_from_hex" => (
            "dur_host::results::try_bytes_from_hex",
            &[Text],
            BytesResult,
        ),
        "int_result_ok" => ("dur_host::results::int_result_ok", &[IntResult], Bool),
        "int_result_code" => ("dur_host::results::int_result_code", &[IntResult], Int),
        "int_result_or" => ("dur_host::results::int_result_or", &[IntResult, Int], Int),
        "bytes_result_ok" => ("dur_host::results::bytes_result_ok", &[BytesResult], Bool),
        "bytes_result_code" => ("dur_host::results::bytes_result_code", &[BytesResult], Int),
        "bytes_result_or" => (
            "dur_host::results::bytes_result_or",
            &[BytesResult, Bytes],
            Bytes,
        ),
        "try_store_read" => ("dur_host::cap_io::try_store_read", &[Text], BytesResult),
        "try_tcp_exchange" => ("dur_host::cap_io::try_tcp_exchange", &[Bytes], BytesResult),
        "vec_new" => ("dur_host::collections::vec_new", &[], IntVec),
        "vec_len" => ("dur_host::collections::vec_len", &[IntVec], Int),
        "vec_get" => ("dur_host::collections::vec_get", &[IntVec, Int], Int),
        "vec_push" => ("dur_host::collections::vec_push", &[IntVec, Int], IntVec),
        "vec_set" => (
            "dur_host::collections::vec_set",
            &[IntVec, Int, Int],
            IntVec,
        ),
        "i64_to_be" => ("dur_host::collections::i64_to_be", &[Int], Bytes),
        "i64_from_be" => ("dur_host::collections::i64_from_be", &[Bytes], Int),
        "int_to_float" => ("dur_host::collections::int_to_float", &[Int], Float),
        "float_to_int" => ("dur_host::collections::float_to_int", &[Float], Int),
        "bytes_len" => ("dur_host::bytes_len", &[Bytes], Int),
        "bytes_get" => ("dur_host::bytes_get", &[Bytes, Int], Int),
        "bytes_slice" => ("dur_host::bytes_slice", &[Bytes, Int, Int], Bytes),
        "bytes_concat" => ("dur_host::bytes_concat", &[Bytes, Bytes], Bytes),
        "bytes_from_hex" => ("dur_host::bytes_from_hex", &[Text], Bytes),
        "bytes_to_hex" => ("dur_host::bytes_to_hex", &[Bytes], Text),
        "bytes_from_utf8" => ("dur_host::bytes_from_utf8", &[Text], Bytes),
        "bytes_to_utf8" => ("dur_host::bytes_to_utf8", &[Bytes], Text),
        "text_len" => ("dur_host::text_len", &[Text], Int),
        "text_scalar_count" => ("dur_host::text_scalar_count", &[Text], Int),
        "try_text_scalar_at" => (
            "dur_host::results::try_text_scalar_at",
            &[Text, Int],
            IntResult,
        ),
        "try_text_scalar_slice_utf8" => (
            "dur_host::results::try_text_scalar_slice_utf8",
            &[Text, Int, Int],
            BytesResult,
        ),
        "text_eq" => ("dur_host::text_eq", &[Text, Text], Bool),
        "print_text" => ("dur_host::print_text", &[Text], Int),
        "json_object" => ("dur_host::json_object", &[], Json),
        "json_set_int" => ("dur_host::json_set_int", &[Json, Text, Int], Json),
        "json_set_text" => ("dur_host::json_set_text", &[Json, Text, Text], Json),
        "json_get_int" => ("dur_host::json_get_int", &[Json, Text], Int),
        "json_get_text" => ("dur_host::json_get_text", &[Json, Text], Text),
        "json_encode" => ("dur_host::json_encode", &[Json], Text),
        "json_decode" => ("dur_host::json_decode", &[Text], Json),
        "sha256" => ("dur_host::sha256", &[Bytes], Bytes),
        "ed25519_verify" => ("dur_host::ed25519_verify", &[Bytes, Bytes, Bytes], Bool),
        "store_exists" => ("dur_host::cap_io::store_exists", &[Text], Bool),
        "store_read" => ("dur_host::cap_io::store_read", &[Text], Bytes),
        "store_write_new" => ("dur_host::cap_io::store_write_new", &[Text, Bytes], Bool),
        "tcp_exchange" => ("dur_host::cap_io::tcp_exchange", &[Bytes], Bytes),
        _ => return None,
    };
    Some(Builtin { rust, args, out })
}
