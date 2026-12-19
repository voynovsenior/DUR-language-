//! Layout-only formatting: no token rewriting and no changes inside comments.
use super::parse::{FormatToken, format_tokens};

const MAX_FORMATTED_SOURCE: usize = 65_536;
const INDENT: usize = 4;
const MAX_INDENT_DEPTH: usize = 64;

#[derive(Clone, Copy)]
struct Comment {
    start: usize,
    end: usize,
    block: bool,
}

fn comments(source: &str) -> Vec<Comment> {
    // The real lexer already checked quoting, comment closure and UTF-8.
    // These intervals only shield bytes from a layout-only transformation.
    let bytes = source.as_bytes();
    let mut ranges = Vec::new();
    let mut i = 0;
    while let Some(&head) = bytes.get(i) {
        if matches!(head, b'"' | b'\'') {
            i += 1;
            while let Some(&byte) = bytes.get(i) {
                i += 1;
                if byte == head {
                    break;
                }
                if byte == b'\\' {
                    i += 1;
                }
            }
        } else if bytes.get(i..i + 2) == Some(b"//") {
            let start = i;
            i += 2;
            while bytes.get(i).is_some_and(|&b| b != b'\n') {
                i += 1;
            }
            ranges.push(Comment {
                start,
                end: i,
                block: false,
            });
        } else if bytes.get(i..i + 2) == Some(b"/*") {
            let start = i;
            i += 2;
            while i < bytes.len() && bytes.get(i..i + 2) != Some(b"*/") {
                i += 1;
            }
            i = (i + 2).min(bytes.len());
            ranges.push(Comment {
                start,
                end: i,
                block: true,
            });
        } else {
            i += 1;
        }
    }
    ranges
}

fn verify_tokens(
    original: &str,
    before: &[FormatToken],
    formatted: &str,
    after: &[FormatToken],
) -> bool {
    before.len() == after.len()
        && before
            .iter()
            .zip(after)
            .all(|(a, b)| original[a.start..a.end] == formatted[b.start..b.end])
        && before.windows(2).zip(after.windows(2)).all(|(a, b)| {
            // Adjacent angle tokens can be shifts, not two comparisons.
            // Retain every original token adjacency, not just those pairs.
            (a[0].end == a[1].start) == (b[0].end == b[1].start)
        })
}

fn whitespace(c: char) -> bool {
    matches!(c, ' ' | '\t')
}

/// Format indentation and trailing whitespace outside comments and literals.
/// Never creates or overwrites a file; lexical bytes and adjacency must match.
pub fn format_source(source: &str) -> Result<String, String> {
    let before = format_tokens(source)?;
    let protected = comments(source);
    let mut token_index = 0;
    let mut comment_index = 0;
    let mut level = 0usize;
    let mut start = 0;
    let mut out = String::with_capacity(source.len());
    for line in source.split_inclusive('\n') {
        let len = line.len();
        let body = line
            .strip_suffix("\r\n")
            .or_else(|| line.strip_suffix('\n'))
            .unwrap_or(line);
        let newline = &line[body.len()..];
        let body_end = start + body.len();
        let end = start + len;
        while protected
            .get(comment_index)
            .is_some_and(|range| range.end <= start)
        {
            comment_index += 1;
        }
        let interior = protected
            .get(comment_index)
            .is_some_and(|r| r.block && r.start < start && start < r.end);
        let protected_tail = protected[comment_index..]
            .iter()
            .take_while(|r| r.start < body_end)
            .any(|range| range.start < body_end && range.end >= body_end);
        let token_start = token_index;
        while before.get(token_index).is_some_and(|t| t.start < end) {
            token_index += 1;
        }
        let tokens = &before[token_start..token_index];
        let leading_closes = tokens.iter().take_while(|t| t.brace == -1).count();
        let indent = level.saturating_sub(leading_closes);
        if interior {
            out.push_str(body);
        } else {
            let body = if protected_tail {
                body
            } else {
                body.trim_end_matches(whitespace)
            };
            let text = body.trim_start_matches(whitespace);
            if !text.is_empty() {
                out.extend(std::iter::repeat_n(' ', indent * INDENT));
                out.push_str(text);
            }
        }
        out.push_str(newline);
        for token in tokens {
            if token.brace == 1 {
                level += 1;
                if level > MAX_INDENT_DEPTH {
                    return Err("fmt: brace nesting limit (64)".into());
                }
            } else if token.brace == -1 {
                level = level.saturating_sub(1);
            }
        }
        if out.len() > MAX_FORMATTED_SOURCE {
            return Err("fmt: formatted source byte limit (65536)".into());
        }
        start = end;
    }
    let after = format_tokens(&out)?;
    if !verify_tokens(source, &before, &out, &after) {
        return Err("fmt: refusing to change source tokens or operator adjacency".into());
    }
    let new_comments = comments(&out);
    if !protected
        .iter()
        .zip(&new_comments)
        .all(|(a, b)| source[a.start..a.end] == out[b.start..b.end])
        || protected.len() != new_comments.len()
    {
        return Err("fmt: refusing to change comment bytes".into());
    }
    Ok(out)
}
