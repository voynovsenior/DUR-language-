export function bits(a:bigint,b:bigint):bigint { return ~a ^ b & 255n; }
export function select(flag:boolean,a:bigint,b:bigint):bigint { if(flag){return bits(a,b);}else{return a | b;} }
export function mutable(flag:boolean,a:bigint):bigint {
    let x:bigint=a;
    x ^= 17n;
    if(flag){x &= -9n;}else{x |= 16n;}
    x ^= 3n;
    return x;
}
export function compare(a:bigint,b:bigint):boolean { return (a & 1n) === (b & 1n) || a < b; }
export function flags(a:boolean,b:boolean):boolean { return !a === b; }
export function exact():bigint {
    const a:bigint=-15n;
    const b:bigint=4n;
    let x:bigint=a/b;
    x+=2n*9n;
    x<<=1n;
    x+=a%b;
    return x;
}
export function main():bigint { return 42n; }
