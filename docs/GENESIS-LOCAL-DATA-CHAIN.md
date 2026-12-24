# Experimental DURchain local typed data-state replay

This bounded reference bridge uses the existing typed Genesis IR8 VM; earlier
DLS1/DLT1 transfer ledger and consensus DVM formats are unchanged. It stores a
signed 64-bit **data value**, not money. A contract must be exact canonical IR8
with pure `int transition(int current,int operand)` and the required ordinary
`int main()` (never called by the bridge). All functions are admitted by the
existing decoder and Shield. A batch feeds ordered inputs through transition
and commits no state until every input returns. State is immutable; any trap,
overflow, bad pin, stale predecessor, or budget error rejects the entire batch.

```dur
int main() { return 0; }
int transition(int current, int operand) { return current + operand; }
```
```
dur-genesis typed ir contract.dur --out contract.durir
mkdir initial next
dur-genesis chain init contract.durir --contract-sha256 <C> --value 10 --into initial
dur-genesis chain batch initial/state.dcs --state-sha256 <S> --gas 100 --input 2 --input -5 --input 35 --into initial
dur-genesis chain replay contract.durir initial/state.dcs initial/batch.dct --contract-sha256 <C> --state-sha256 <S> --batch-sha256 <B> --into next
dur-genesis chain verify contract.durir initial/state.dcs initial/batch.dct next/state.dcs --contract-sha256 <C> --state-sha256 <S> --batch-sha256 <B>
```
Pins C/S/B must be independently recorded from trusted reviewed objects,
not accepted from suspect input metadata. The fixture returns 42 at sequence 3,
gas 12. Init/batch create fixed-name files; replay publishes one complete
state using staged hard link without overwrite; verify replays and compares
exact next-state bytes without writing. Nonzero failures publish no successful
state. A history head alone cannot prove unseen historical transitions.

## Canonical wire v1

DCS1 exact 84 bytes: ASCII DCS1 (4), contract SHA256 (32), LE u64 sequence (8,
count of applied inputs), LE i64 data value (8), head SHA256 (32).
State digest is SHA256 exact bytes. Initial sequence=0, head SHA256 of ASCII
DURCHAIN-GENESIS-STATE-v1 + NUL + contract digest + LE64 initial value.
Noninitial heads need predecessor replay or external trusted pin.

DCT1 batch: ASCII DCT1 (4), prior exact state digest (32), gas LE u64 (8,
1..65536), count LE u32 (4, 1..64), count signed LE i64 inputs (8 each).
No trailing bytes; max 560 bytes, no sorting. Batch hash SHA256 exact bytes.
Checked sequence increment. Next head SHA256 of ASCII
DURCHAIN-TRANSITION-HEAD-v1 + NUL + previous state digest + batch digest +
LE64 next sequence + LE64 next value + LE64 actual total gas. Fixed widths.
Static gas = checked(count × Shield transition max_fuel) <= explicit budget;
actual typed VM fuel is accumulated using checked arithmetic, each call
must fit static bound and remaining budget. Not an economic fee or final DVM
consensus tariff.

Offline, bounded regular file I/O, final symlink/reparse refused, cooperating
local directory model (not concurrent adversarial file/ancestor replacement
protection). No public network, wallets, keys, mining, authorization,
signatures, distributed consensus, native machine proof or general OS sandbox.
Single i64 cell, not a general storage/map SDK. Independent oracle and one
native C fixture run: `python3 tools/genesis/qa/chain_oracle.py path/to/dur-genesis`.
