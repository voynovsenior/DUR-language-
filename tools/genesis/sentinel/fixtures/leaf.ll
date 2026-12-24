target triple = "arm64-apple-macos11.0"
define i32 @dur3_identity(i64 %v, ptr %out) {
  store i64 %v, ptr %out
  ret i32 0
}
define i32 @dur3_answer(ptr %out) {
  store i64 42, ptr %out
  ret i32 0
}
