# Sparse read-only inventory reference

The scoped receipt, decoder and stock modules build as one ordinary
development package. Supply a host read-only storage root with a file
named inventory. The packet starts with bytes I2 and a one-byte count
(maximum 64 records). Each record consists of an operation byte, an
eight-byte signed big-endian SKU, and a nonzero one-byte amount.
Operation 0 adds stock and operation 1 removes it.

The receipt is 1000 times the total quantity plus the number of stocked
SKUs. Negative codes distinguish disabled access, missing storage,
malformed bytes, invalid operations, and overdraw. The project never
writes storage. tools/release/sparse_inventory215.py checks the real
native executable against a separate dictionary model. This is a bounded
reference program, not production persistence or blockchain functionality.
