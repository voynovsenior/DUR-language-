# Kotlin/JVM typed Morph export (experimental)

The validated typed IR8 scalar profile can be exported to editable Kotlin:

```sh
dur-genesis typed convert program.dur --to kotlin --out DurProgram.kt
kotlinc -Werror -jvm-target 21 -include-runtime DurProgram.kt -d program.jar
java -cp program.jar DurProgram
```

The generated Kotlin object has the stable name DurProgram. Its public
methods use primitive Kotlin Long and Boolean types; users can call it
from Kotlin without invoking the entrypoint:

```kt
val value: Long = DurProgram.dur_fn_add(2L, 3L)
try {
    DurProgram.dur_fn_add(Long.MAX_VALUE, 1L)
} catch (trap: DurProgram.DurTrap) {
    println(trap.kind) // overflow
}
```

Long and Boolean remain distinct. Kotlin's contextual typing admits an
exactly representable integer literal in a parameter declared Long;
runtime Int/Number variables are not implicitly widened and nullable or
wrong-arity arguments fail Kotlin typechecking. The source-call guarantee
is Kotlin/JVM only, not a separately proven Java or native FFI ABI.

Math.addExact, subtractExact, multiplyExact and negateExact guard signed
arithmetic. Division/remainder explicitly reject a zero divisor and
MIN/-1. Shift counts outside 0..63 are rejected before JVM masking;
the defined signed left-shift result is checked by arithmetic reversal.
Bitwise Long operations use Kotlin's and/or/xor/inv methods. Boolean
comparison and selected lazy branches remain exact. The generated
DurTrap enum categories are overflow, division_by_zero and invalid_shift.
The standalone main prints a decimal DUR result or fixed stderr
"DUR: arithmetic trap" and exits 1. Targeted Kotlin compiler suppressions
for unused parameter/local warnings account for admitted IR that must
still execute or trap even if its binding is unused.

Only validated IR8 is emitted. This does not claim arbitrary Kotlin
source import, metadata-backed Kotlin recovery, Android application
support, JVM bytecode proof, or VM fuel/OS budget enforcement.

## Compiler pin and finite verification

Qualification uses the official JetBrains Kotlin release v2.2.21:
https://github.com/JetBrains/kotlin/releases/tag/v2.2.21

Compiler archive:
https://github.com/JetBrains/kotlin/releases/download/v2.2.21/kotlin-compiler-2.2.21.zip

Archive length 78710880 bytes, SHA-256:
a623871f1cd9c938946948b70ef9170879f0758043885bbd30c32f024e511714

The gate also checks launcher SHA90750c977cc043dd2b05c69dd4e052c10377554925dd5a155e74ef732be28c7d,
compiler.jar SHA0885d5546e3a18d8509ae99aaf735decc7b88e0c33fc0287b5f74bc085a7cff5
and kotlin-stdlib.jar SHA6558a3d233da56a20934b32159f9db5f86ed5816ef098f78a2c223dc6abb79dd.
Actual kotlinc-jvm 2.2.21 and Debian OpenJDK21.0.13.1 were used. The
upstream distribution retains its original licensing and is not embedded
in DUR. The tests compile with -Werror and execute actual JVM default
and interpreter modes, check wrong-type compilation failures, compare
an independent integer oracle and VM with deliberate mutations, and
verify exact older wire/export output. Finite tests are not mathematical
proof.

## JavaScript standalone path fix in the same phase

Node resolves the ESM module URL through symlinks, while its argv entry
path may remain aliased (including macOS /var versus /private/var).
The JavaScript direct-run predicate now compares canonical real paths
and skips eval/stdin contexts, retaining import-only behavior. Actual
prior failure with an aliased directory was reproduced; direct paths,
directory/file aliases and --preserve-symlinks-main plus trap runs and
import-only consumers were tested. The only approved old JavaScript
output delta is two exact substitutions (imports and entry predicate).
Historical gates comparing to a pre-fix compiler may use the explicit
--allow-js-realpath-delta option; the expected bytes are constructed
from the actual old bytes and any other difference remains a failure.
