# C++17 project Morph

Export or regenerate a pinned checked DURPROJECT2/3 as separately editable
C++17 declaration units:

    dur-genesis typed project convert DIR --to cpp --lock-sha256 HEX --into NEW_DIR
    dur-genesis typed project verify-morph DIR --to cpp --lock-sha256 HEX --target-dir NEW_DIR

The exported dur_project.hpp provides the existing checked int64_t/Bool
runtime and strict deduced exact-type public wrappers. Implementations use
external linkage in the detail namespace and are emitted as separate .cpp
files corresponding to original declaration units (generated helpers are
separate). Internal direct calls use the checked typed signatures. Consumers
use the dur_genesis public wrappers; the detail namespace is not a public ABI.

The standalone dur_entry.cpp prints the result or reports an arithmetic trap.
A Makefile compiles and links all source units with a C++17 compiler. Build
outside the original export when its exact membership must be preserved.
No external package dependencies are needed. Verification regenerates the
project and compares exact bytes and membership without compiling or executing
target code. The receipt includes original unit/function mappings and exact
source manifest, lock and IR provenance.

The scalar emitter guards checked arithmetic before signed operations and
uses unsigned bit patterns for bitwise operations. Selected own-project
qualification compiles real separate C++17 object files with UBSan, links
standalone and public-wrapper vector harnesses, compares exact VM values and
trap categories, and checks an ordinary wrong-type call fails to compile.
This bounded profile does not claim general C++ migration, arbitrary foreign
code execution, C++ object ABI or formal equivalence.
