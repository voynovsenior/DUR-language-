# Kotlin/JVM project Morph

Export or regenerate a pinned checked DURPROJECT2/3 as a multi-file Kotlin/JVM
project with explicit declaration-unit objects:

    dur-genesis typed project convert DIR --to kotlin --lock-sha256 HEX --into NEW_DIR
    dur-genesis typed project verify-morph DIR --to kotlin --lock-sha256 HEX --target-dir NEW_DIR

The DurProgram.kt facade retains the typed scalar public functions and the
checked shared runtime. Concrete functions are in separate Kotlin objects
corresponding to original declaration units (generated helpers are separate).
Internal calls across units use explicit imports from the facade, and calls
within a unit stay local. The runtime keeps checked Long and Boolean semantics,
including exact arithmetic trap categories, and is shared only inside the
compiled Kotlin module. There is no user code executed at object initialization.
The original scalar Kotlin export remains unchanged.

Compile all .kt files with local kotlinc and execute Java:

    kotlinc -Werror *.kt -include-runtime -d ../dur-program.jar
    java -cp ../dur-program.jar DurProgram

No installed package dependencies are required beyond the Kotlin/JVM toolchain
and runtime. Keep compiled output outside the export for exact regeneration
verification. The receipt includes original unit/function mappings and exact
source manifest, lock and IR provenance. Conversion and verification do not
invoke the compiler or execute generated code. Selected native JVM and VM
comparisons are finite observations, not proof or general Kotlin migration.
