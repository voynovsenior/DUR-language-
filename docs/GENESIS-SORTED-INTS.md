# Experimental DUR standard-library collection slice

`examples/genesis/collections/sorted_ints.dur` implements a reusable pure DUR
Next module for querying sorted signed 64-bit integer vectors. The module
does not read files, contact the network, mutate the input vector or allocate
a result vector. It relies on the existing IntVec runtime, not a new
collection representation or a claim of full std.collections support.

All operations accept a nondecreasing IntVec of length 0..64 and return
`Result<int,int>`:

| Operation | Return value |
|---|---|
| lower_bound | First index with value >= key, or length |
| upper_bound | First index with value > key, or length |
| find_first | First index equal to key, or -1 if absent |

Error 20 means length outside 0..64; error 21 means the vector is not
nondecreasing. All queries validate length and sortedness before searching;
there are at most 63 adjacency comparisons and 7 binary-search iterations
(64 elements). All indices remain in bounds, and comparisons do not subtract
data values, so signed extrema and duplicates are handled exactly.
The full operation is O(n) because sortedness is checked, not O(log n).
An empty vector returns lower=upper=0 and first=-1.
No full memory/resource certification or host isolation is claimed.

The separate sample adapter reads only `sorted.dcs` through the local
read-capability interface. DCS1 fixture format is bytes 44 43 53 31, one
unsigned byte count, signed little-endian i64 key, then count signed
little-endian i64 values. The adapter checks exact length and bounded size;
a 65-element fixture deliberately reaches the module's length rejection.
No dynamic paths or writes. Outputs are `OK lower upper first` or `ERR code`,
followed by the runtime's main result 0. Missing capability/file returns
main -1/-2.

Independent acceptance (native DUR Next bootstrap):

```sh
python3 tools/genesis/qa/sorted_int_oracle.py path/to/dur-next
```

The Python harness builds the actual DUR module and separately built pure
client, tests all sizes 0..64, duplicate and extreme values, randomized exact
signed data, unsorted and malformed inputs, and checks each result against
Python bisect. It also checks read-only behavior and absent capability/file.
