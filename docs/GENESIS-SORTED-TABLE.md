# Experimental DUR standard-library sorted key/value table

`examples/genesis/sorted_table/sorted_table.dur` implements a reusable pure
ordered signed i64 key/value table, distinct from the existing runtime IntMap
which has no ordered key enumeration API.

Input is two immutable IntVec values of equal length 0..64. Keys must be
strictly increasing, values arbitrary signed i64. Each operation validates
before binary search; no duplicates are implicitly resolved or reordered.
Public Table records carry two immutable vectors. Since callers can construct
that record, each public operation takes vectors and independently validates
them; it does not trust a cached record or assume validation.

- `lookup(keys,values,key) -> Result<Option<int>,int>`: Some(value) for
  exact key, None otherwise; MIN/MAX values are not mistaken for sentinels.
- `upsert(keys,values,key,value) -> Result<Table,int>`: replaces value for
  existing key, or inserts in sorted order; replacement is allowed at
  capacity 64, insertion beyond capacity is refused.
- `remove(keys,values,key) -> Result<Table,int>`: removes only exact key;
  absent key returns unchanged logical table.
- Error 50: length mismatch or capacity already above 64.
- Error 51: keys duplicate or out of order.
- Error 52: insertion exceeds capacity.

Original input vectors retain values after updates. Work is bounded by the
64-entry table; validation and reconstruction are linear scans, with
binary search on the validated keys. This uses existing immutable runtime
value handles and allocation primitives; it is not a full memory
reclamation guarantee, formal proof, or complete std.collections API.

The separate native sample adapter reads only `table.dmp` using explicit
read capability and never writes. Fixture DMP1 magic, mode byte (1 lookup,
2 upsert, 3 remove), count byte, signed LE i64 query key and proposed value,
then count pairs of signed LE i64 key/value rows. Exact byte length is
22 + 16*count. Lookup/remove require proposed value zero; malformed frames
return error 53. Adapter admits 65 rows so module length rejection can be
tested. Output FOUND value, MISSING, or OK count followed by ordered pairs,
or ERR code; the native main result 0 follows. Missing capability/file
returns main -1/-2.

Independent acceptance:
```sh
python3 tools/genesis/qa/sorted_table_oracle.py path/to/dur-next
```
Actual native lookup, update and remove outputs are independently compared
with Python dict/sorted. All legal cardinalities, signed boundaries, random
full-width values, replacement at full capacity, refused insertion beyond
capacity, duplicate and unsorted keys, malformed frames, separate pure
client, and absent capability/file are tested. Input bytes and original
pure vectors are checked unchanged.
