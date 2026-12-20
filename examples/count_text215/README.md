# Count UTF-8 bytes or Unicode scalars

This ordinary, two-module DUR command-line example reads only the text
arguments you pass to the compiled executable. It does not open files,
read environment variables or normalize the text.

From the repository root:

```sh
dur-next package build examples/count_text215 count-text
./count-text bytes "A🦀" "é"
./count-text scalars "A🦀" "é"
```

The two invocations print `7` and `3`. Use `count-text.exe` on Windows.
A missing or invalid mode prints `-2`; a process argument view rejected
by the host limits prints `-1`. The current ordinary program convention
prints the DUR main result; negative results are not OS exit codes.

`tools/release/count_text215.py --compiler /path/to/dur-next` builds the
package and compares its result with separate UTF-8 and Unicode scalar
counts for fixed limits, malformed invocation and seeded Unicode inputs.
