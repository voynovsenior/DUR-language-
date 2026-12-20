# ADR 0215: ordinary qualification uses adjacent colons

The ordinary grammar's `::` separator is two adjacent ASCII colons.
Whitespace or comment trivia cannot join them into that separator. This
applies to enum and standard-sum constructors, match patterns, associated
types, static receivers, and explicit generic call markers. Trivia may
remain around the complete separator. A split separator is a load-stage
syntax diagnostic pointing at the second colon in the original UTF-8 bytes.

The tokenizer still represents these as two punctuation entries, keeping
existing type- and token-count accounting and formatter behavior. Single
colons used in fields and type bounds are unchanged. This corrects the
development parser's former acceptance of split qualification; it is not
a change to deterministic bytecode or release acceptance.
