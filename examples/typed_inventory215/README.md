# Inventory receipt checker

A small ordinary native DUR application, split into three scoped modules.
The host supplies a read-only capability to a directory. Only the reader
module uses it; the inventory code uses immutable `Vec<int>` snapshots
and returns a typed error instead of partially publishing a result.

The file is named `inventory`. Its binary format is two ASCII magic bytes
`I1`, one unsigned byte record count (at most 64), then exactly that many
three-byte records: operation, item number and quantity. Operation 0
receives stock; 1 ships stock. Items are 0–15 and quantities 1–255.
Shipping more than is available rejects the whole receipt.

A successful process prints total units times 1000 plus the number of
nonempty items. Negative output is a business/host status: -31 malformed
receipt, -32 invalid item/quantity, -33 unknown operation, -34 insufficient
stock, -40 no read authority, -41 file could not be read. The fixture
validation never modifies the input or pretends to be a transactional
database, a deterministic VM project or a full stable language profile.

Run the reference checks from the repository root:

```sh
python3 tools/release/typed_inventory215.py --compiler target/release/dur-next
```

This builds in a temporary directory, supplies only synthetic receipts,
and compares the actual compiled program against a separate Python model.
