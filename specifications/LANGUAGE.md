# DUR Language Reference — 1.0 draft
Normative intent, pending formal review. Unsupported features must be rejected, never silently approximated.

## Lexical rules
UTF-8 source; ASCII case-sensitive identifiers [A-Za-z_][A-Za-z0-9_]*. Whitespace separates tokens. // line comments, non-nested /* */ comments, /// documentation. Longest token match. Decimal, 0x hex, 0b binary, 0o octal; underscores only between digits. Strings use double quotes, chars single quotes; escapes n,r,t,0,backslash,quote and Unicode scalar escapes. Reject malformed UTF-8 and escapes.
## Types
int8/16/32/64/128, uint8/16/32/64/128/256; int=int64, uint=uint64, byte=uint8. float32/64 IEEE 754 (not deterministic profile); bool, char (Unicode scalar), string (UTF-8), void, never. Arrays T[N], Vec<T>, Map<K,V>, Set<T>, Slice<T>, Bytes, Tuple, Queue<T>, Option<T>, Result<T,E>. No null. No implicit numeric conversions; contextual literal typing with range checks; cast<T>(x) returns Result<T,CastError>. Checked integer arithmetic traps on overflow, zero division, invalid shift; division truncates toward zero. Explicit wrapping operations only via library.
## Declarations
Bindings immutable by default, mut permits assignment, const requires compile-time evaluation, auto infers a static type. All initialized. Lexical block scope; duplicate names in same scope rejected. Modules/imports use dotted paths. Private by default; pub exports.
```c
import std.io;
int main() {
    mut int count = 0;
    count += 1;
    return count;
}
```
## Expressions
Left-to-right evaluation. Precedence high to low: calls/index/member/?; unary ! ~ - move ref; * / %; + -; << >>; comparisons; equality; &; ^; |; &&; ||. Binary operators left associative; logical operators short circuit. Assignment is a statement. No ++ or --. Indexing bounds checked; get returns Option. Conditions must be bool.
## Control flow
if (condition) {} else {}; while (condition) {}; for (int i in 0..10) {}; loop {}; break; continue; return. Range end exclusive. match requires exhaustive arms; no implicit fallthrough. Boolean matches use true and false, or one explicit value followed by a residual wildcard. Non-void functions must return on all reachable paths.
## Functions and data
```c
pub pure int add(int a, int b) { return a+b; }
struct User { uint64 id; string name; bool verified; }
enum Status { Ready, Offline, Failed(string) }
trait Encode { Result<Bytes, Error> encode(ref self); }
impl User { uint64 id_value(ref self) { return self.id; } }
T maximum<T: Ordered>(T a, T b) {
    if (a > b) { return a; }
    return b;
}
```
Struct literals name all fields exactly once. Enums tagged, payloads typed. Generics statically checked; no class inheritance. Traits use explicit impl; coherence and lifetime rules must be finalized before implementation.
## Ownership and errors
own T transfers ownership via move; ref T shared borrow; mut ref T exclusive borrow. Non-Copy values cannot be implicitly duplicated. Copy only explicitly approved value types. Drop exactly once on normal scope exit. Result and Option are tagged enums. ? propagates matching error/None to enclosing function; no implicit error conversion. No exception unwinding in v1.
## Concurrency and effects
async/await and structured tasks planned; Send/Sync-like constraints, no unrestricted mutable globals. pure excludes observable external effects; deterministic additionally excludes nondeterministic sources. Effects checked transitively. Capabilities are unforgeable handles issued by host.
## Profiles
Secure: default, no raw pointers or unsafe FFI. Deterministic: no floats, time, randomness, network, threads, unordered iteration or ambient I/O; metered execution. System: explicitly isolated unsafe/extern boundaries; not covered by safe guarantees.
## Keywords
import module pub private const mut auto static struct enum trait impl if else match for while loop break continue return true false void never own ref move async await spawn extern unsafe pure deterministic contract state type as in where self super int uint bool char string byte int8 int16 int32 int64 int128 uint8 uint16 uint32 uint64 uint128 uint256 float32 float64
## Library roadmap
std.core, io, math, mem, string, collections, fs, net, crypto, codec, json, time, task, thread, sync, error, testing, log, process, path, atomic, encoding. duros.* and durchain.* separate packages. All external I/O requires host capability.
