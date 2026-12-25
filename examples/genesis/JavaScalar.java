public final class JavaScalar {
    public static long bits(long a,long b) { return ~a ^ b & 255L; }
    public static long select(boolean flag,long a,long b) { if(flag){return bits(a,b);}else{return a | b;} }
    public static long mutable(boolean flag,long a) {
        long x=a;
        x ^= 17L;
        if(flag){x &= -9L;}else{x |= 16L;}
        x ^= 3L;
        return x;
    }
    public static boolean compare(long a,long b) { return (a & 1L) == (b & 1L) || a < b; }
    public static boolean flags(boolean a,boolean b) { return !a == b; }
    public static long exact() {
        final long a=-15L;
        final long b=4L;
        long x=a/b;
        x+=2L*9L;
        x<<=1L;
        x+=a%b;
        return x;
    }
    public static long main() { return
        42L; }
}
