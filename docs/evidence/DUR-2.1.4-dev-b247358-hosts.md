# Historical host validation: DUR 2.1.4-dev (b247358)

This report is bound to Git revision `b247358cb17168c88dde5c40e99766a4c3c22eef`, not to future release candidates. [Actions run 50464333377](https://github.com/voynovsenior/DUR-language-/actions/runs/50464333377) ran on push. All four artifacts identify that head SHA; all four jobs passed native compiler and host-library tests, compiled the CLI, extracted the ZIP into a fresh staging directory, and executed the extracted tool. Without Rust or Cargo on PATH, the ownership and static-dispatch fixtures checked successfully and a move violation was rejected. With Rust available, the installed examples produced 11, 42, 141, 142 and 214. Linux also passed 46 selected specification checks and 256 generated inputs. Full specification coverage remains unverified.

| Target | Job ID | Actions artifact ID | Inner ZIP SHA-256 from job log |
| --- | ---: | ---: | --- |
| aarch64-apple-darwin | 155710916617 | 17300591050 | `4d0ed8be200825af5abbe856771d2222fa0f5d10b8547a4c550f3243945fcd15` |
| x86_64-apple-darwin | 155710916634 | 17300262736 | `53e055d0372b2c4737225e885f6b6666cf60cd0a234d61fe26ec47a6253f0100` |
| x86_64-pc-windows-msvc | 155710916569 | 17300511658 | `4e86cea5af3abddb9cb31259f914eb096731479c7744a40ae01476ab8a1202bb` |
| x86_64-unknown-linux-gnu | 155710916276 | 17299284820 | `48ad859c99255bed0c439cf14b7ba74383c4b472a75695647d139f647bfed130` |

This verifies the dev installation path only. The checksums describe the inner ZIP, not the separate Actions wrapper. A matching checksum is not an independent reproducible build or an audit. Final stable release host evidence must identify the exact stable source and artifacts. No stable gate is waived by this report.
