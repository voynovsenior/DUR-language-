# Java typed Morph export (experimental)

The validated typed IR8 scalar profile can be exported to editable Java:

```sh
dur-genesis typed convert program.dur --to java --out DurProgram.java
javac -Xlint:all -Werror DurProgram.java
java DurProgram
```

The public Java class has the fixed name DurProgram, so save its source as
DurProgram.java. The cloud qualification uses the installed genuine OpenJDK
compiler module via this equivalent launcher (no separate javac wrapper
was installed):

```sh
java -m jdk.compiler/com.sun.tools.javac.Main -Xlint:all -Werror DurProgram.java
java DurProgram
```

i64 is represented by primitive Java long, Bool by primitive boolean.
The public generated methods use final boxed Long/Boolean parameter
types, so Java can box exact long/boolean values or use their exact boxed
representations but cannot silently widen int to long, unbox a generic
Number, coerce boolean to integer, or pass the wrong number of arguments.
Null boxed inputs are refused; implementations and intermediate variables
remain private primitive operations. Results are primitive long/boolean.
For example:

```java
long result = DurProgram.dur_fn_add(2L, 3L);
try {
    DurProgram.dur_fn_add(Long.MAX_VALUE, 1L);
} catch (DurProgram.DurTrap t) {
    System.out.println(t.kind); // overflow
}
```

Math.addExact, subtractExact, multiplyExact and negateExact are checked
before results propagate. Division/remainder explicitly reject a zero
divisor and MIN / -1 and MIN % -1; otherwise Java's truncating quotient
and remainder agree with DUR. Shift counts outside 0..63 are rejected
before Java can mask them. Signed left shift is a defined Java operation
whose arithmetic reversal is checked for information loss before return;
right shift is arithmetic. Signed bitwise and Bool comparison semantics
are preserved. The stable DurTrap kind enum distinguishes overflow,
division_by_zero and invalid_shift. A standalone main prints a decimal
DUR result or emits the standard trap message to stderr and exits 1.

Only the validated IR8 instruction set is exported, preserving eager
left-to-right evaluation, checked immutable bindings and selected
terminal/lazy branches. This is not arbitrary Java source import,
metadata-backed Java recovery, JVM bytecode proof, Android application
support or host/fuel budget enforcement. The compiler tests are finite
differential checks, not mathematical proof.

Qualification uses actual OpenJDK javac and Java 21.0.13.1 (Debian),
default JVM execution and -Xint, independent signed integer oracle
and typed VM, including explicit mutation, checked trap kinds,
wrong-type compile refusals and exact earlier seven-target output/wire
comparison. The installed java binary, lib/modules (contains javac),
lib/server/libjvm.so and release file are pinned:
- java SHA-256 4b384afb65f3d79edb5b8d0a089e7d50073c954e7a0b2775fc4c47ca50355d70
- modules SHA-256 04c6a3549da9ce4b86d5c84c786709531dec5cb1f28389b719ec64bd75e023ac
- libjvm SHA-256 62f54c53f8befe1cb98609dbca52fd70088f86656ccbcbb8d76328af1b7e6eea
- release SHA-256 7c62f38a96da5ad023e5884844cf1b64b05d01b346065ae234d3b330995a7a11
