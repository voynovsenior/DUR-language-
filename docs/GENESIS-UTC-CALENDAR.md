# Experimental bounded exact Gregorian UTC calendar

Native pure DUR `utc_calendar`: proleptic Gregorian civil dates 0001..9999 and exact Unix seconds −62135596800..253402300799 inclusive. No leap seconds, local time zones/DST, calendar reforms, time acquisition, timezone database, fractional seconds, monotonic clock or astronomical claim. `from_fields(year,month,day,hour,minute,second)` validates actual month length (Gregorian century leap rule), rejects year0, invalid dates, h24/m60/s60. `to_fields(ts)` maps to six exact signed integers; negative Unix division corrected to floor day, bounded 14-step binary search of year. `parse_utc(Bytes)` accepts **only** 20 ASCII bytes YYYY-MM-DDTHH:MM:SSZ; exact separators, fixed widths, uppercase T/Z, no offsets/alternate forms. `format_utc(ts)` returns same canonical bytes. `add_seconds(ts,delta)` checks domain before arithmetic even at signed i64 extrema; `difference(later,earlier)` exact signed elapsed UTC seconds in bounded range. All outputs exact integer arithmetic, no floating point. Error170 invalid civil fields,171 out-of-range timestamp/result,172 invalid canonical text.

Read-only native demo `calendar.dtc`: ASCII DTC1, mode byte 1 parse raw text / 2 format one signed LE i64 / 3 add two signed LE i64 / 4 difference two signed LE i64 / 5 convert six signed LE i64 fields. Exact mode lengths, wire ≤53. Outputs TIME/DIFF decimal or UTC canonical ASCII, ERR, absent capability/file -1/-2. Error173 malformed outer frame; native never writes fixture.

Independent Python Gregorian datetime/timedelta arithmetic (no host timezone/float timestamp) checks epoch/negative days, range extrema, leap and century years, month/day boundaries, randomized timestamps and exact elapsed arithmetic, malformed dates/text and i64 overflow/domain refusal. Actual native format output is fed into native parse and field conversion, with expected reference comparison.

```sh
python3 tools/genesis/qa/utc_calendar_oracle.py path/to/dur-next
```
