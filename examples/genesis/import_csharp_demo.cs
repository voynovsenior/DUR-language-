public static class ScalarProgram {
    public static long bits(long a,long b) { return (a & b) ^ (a | b); }
    public static long precedence(long a,long b) { return a | b & 7L ^ 3L; }
    public static bool compare(long a,long b) { return (a ^ b) > 0L || a == b; }
    public static long choose(bool flag,long a,long b) { if(flag){return a ^ b;}else{return a & b;} }
    public static long mutable(bool flag,long x) {
        long y=x; y^=17L;
        if(flag){y^=9L;}else{y&=63L;} return y^5L;
    }
    public static long invert(long a) { return ~a; }
    public static bool flags(bool a,bool b) { return !a || b; }
    public static long exact() {
        long a=-9223372036854775807L-1L;
        long b=-7L/3L;
        long c=-7L%3L;
        long x=20L; x+=22L;
        return ((a ^ a)+(b-b)+(c-c))+x;
    }
    public static long main() { return exact(); }
}
