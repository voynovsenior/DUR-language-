# Java source-only import (experimental)

`dur-genesis typed import-source JavaScalar.java --from java --out source.dur` imports a strictly restricted real Java scalar class, without executing the source. Use one `public final class` with public static methods, no package/imports/fields/constructors/inheritance, and primitive `long`/`boolean` signatures. The importer also requires the filename to match its public class name, as native Java compilation requires. The DUR entry `public static long main()` intentionally is not Java's application launcher signature. A separate native driver invokes it.

```java
public final class JavaScalar {
    public static long bits(long a,long b) { return ~a ^ b & 255L; }
    public static long main() { return 42L; }
}
```

Supported: canonical uppercase-`L` decimal signed long literals (including `-9223372036854775808L`), boolean literals, primitive initialized root locals (`final` means immutable; others mutable), direct acyclic scalar calls, same-domain equality and comparisons, signed bitwise, checked statically witnessed arithmetic and shifts, root scalar writes/conditional joins, and terminal branches. Java's precedence is explicitly parsed and emitted fully parenthesized before the existing checked witness/type admission. Java `return` followed by a line break is legal and distinct from JS automatic semicolon insertion. JS import grammar/behavior remains unchanged.

Java's ordinary long arithmetic wraps; DUR traps. Therefore dynamic arithmetic, any overflowed intermediate, MIN/-1 division/remainder, invalid/masked shifts, implicit widening/narrowing, numeric promotion, unsuffixed numeric literals, boxing/object types, unsigned right shifts, arrays, exceptions, loops, arbitrary Java imports/projects, generated Java source or metadata import remain unsupported. All Java Unicode escapes, including inside comments, and unsupported control characters are explicitly refused before lexing so Java preprocessing cannot change the accepted token stream. Noncanonical block comments are unsupported. Input is ASCII <=65536 bytes, <=8192 tokens, <=16 params, <=24 expression nesting, <=16 block nesting. No native machine verification or general Java migration claim.

Actual qualification uses Java21 `javac -Xlint:all -Werror` from the compiler module and JVM default/`-Xint`, an independent Python bigint oracle, original Java vs generated Java/C/Rust/Go/Python and VM, intentional mutation, negative controls and prior source/wire/export byte equality. See `tools/genesis/qa/acceptance62_java_import.py`. This is finite testing, not formal certification.
