# C++17 project source import (bounded)

Import an explicit, independently pinned flat scalar C++17 library project.
The translator reads only its manifest, canonical header and listed source
units. It does not invoke a C++ compiler, execute source or perform general
preprocessing/dependency resolution.

    dur-genesis typed project import-source DIR --from cpp --manifest-sha256 HEX --into NEW_DIR

Canonical ASCII cpp.import manifest:

    CPPSOURCEPROJECT 1
    name example
    version 1.0.0
    namespace dur_source
    header durproject.hpp SHA256
    entry lib.cpp SHA256
    module math.cpp SHA256

The entry is lib.cpp. List 1–7 additional flat lower-case ASCII alphanumeric
.cpp basenames in lexical order. Every file and the manifest are SHA-256
pinned. Only these files and the manifest may exist in the source directory.

The header is canonical and lists exact named prototypes in lexical function
name order. Example:

    #ifndef DURPROJECT_HPP
    #define DURPROJECT_HPP
    #include <cstdint>
    namespace dur_source {
    std::int64_t answer();
    std::int64_t main();
    }
    #endif

Each translation unit begins with the exact local include and declares its
functions inside namespace dur_source. Every header prototype must have
exactly one matching definition with the same parameter names/types; main
must be nullary and return std::int64_t in the entry unit. Only the existing
checked std::int64_t/Bool scalar C++17 source subset is accepted. Cross-unit
calls are resolved against the exact header and checked by the existing
DUR typed frontend, including static arithmetic witnesses. No arbitrary
includes, macros, overloads, classes, pointers, FFI or dynamic code are accepted.
The result is a separately editable locked DURPROJECT3 with original
source/header and output hashes and exact manifest/lock/IR provenance.

Actual qualification uses a strict C++17 compiler and UBSan to compile the
own source units into separate objects, link a finite native vector harness,
and compare with the typed VM and independent arithmetic oracle. Successful
finite tests do not establish mathematical proof or universal C++ support.
