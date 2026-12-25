/** @param {bigint} a @param {bigint} b @returns {bigint} */
function bits(a,b) { return ~a ^ b & 255n; }
/** @param {boolean} flag @param {bigint} a @param {bigint} b @returns {bigint} */
function select(flag,a,b) { if (flag) { return bits(a,b); } else { return a | b; } }
/** @param {boolean} flag @param {bigint} a @returns {bigint} */
function mutable(flag,a) {
    /** @type {bigint} */ let x=a;
    x ^= 17n;
    if (flag) { x &= -9n; } else { x |= 16n; }
    x ^= 3n;
    return x;
}
/** @param {bigint} a @param {bigint} b @returns {boolean} */
function compare(a,b) { return (a & 1n) === (b & 1n) || a < b; }
/** @param {boolean} a @param {boolean} b @returns {boolean} */
function flags(a,b) { return !a === b; }
/** @returns {bigint} */
function exact() {
    /** @type {bigint} */ const a = -15n;
    /** @type {bigint} */ const b = 4n;
    /** @type {bigint} */ let x=a/b;
    x += 2n * 9n;
    x <<= 1n;
    x += a % b;
    return x;
}
/** @returns {bigint} */
function main() { return 42n; }
