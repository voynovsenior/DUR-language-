# Selected compile-only development resource edges

The development runner check_resources215.py uses the real CLI and
an empty tools path. It checks acceptance at 65,536 bytes, 10,000 tokens,
63 nested blocks and 16 linked import levels. The companion witness is
exactly one step over each limit, and must produce the intended diagnostic.
The ten-second timeout is a test deadline, not a release budget. Recorded
wall times are observations. Linux also records total child CPU time and
the largest child peak RSS for the series, including process startup.
These eight cases do not prove whole-profile
worst-case resource use and do not close a stable release gate.
