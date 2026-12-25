(module
  (func $bits (export "bits") (param $a i64) (result i64)
    local.get $a i64.const 1 i64.xor)
  (func $main (export "main") (result i64)
    i64.const 43 call $bits))
