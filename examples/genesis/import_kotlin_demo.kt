fun bits(a:Long,b:Long):Long { return (a and b) xor (a or b); }
fun precedence(a:Long,b:Long):Long { return a or b and 7L xor 3L; }
fun compare(a:Long,b:Long):Boolean { return (a xor b) > 0L || a == b; }
fun select(flag:Boolean,a:Long,b:Long):Long { if(flag){return a xor b;}else{return a and b;} }
fun mutable(flag:Boolean,x:Long):Long {
    var y:Long=x;
    y=y xor 17L;
    if(flag){y=y xor 9L;}else{y=y and 63L;}
    return y xor 5L;
}
fun inlinejoin(a:Long,b:Long):Long { var x:Long=a xor 19L; if (b<0L){x=x and b;} else {x=x or b;}; return x xor 7L; }
fun flags(a:Boolean,b:Boolean):Boolean { return !a || b; } fun exact():Long {
    val a:Long=-9223372036854775807L-1L;
    val b:Long=-7L/3L;
    val c:Long=-7L%3L;
    var x:Long=20L;
    x+=22L;
    return ((a xor a)+(b-b)+(c-c))+x;
}
fun main():Long { return exact(); }
