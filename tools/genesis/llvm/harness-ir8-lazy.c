#include <stdint.h>
#include <stdio.h>
#include <assert.h>
extern int32_t dur8_and_lazy(uint8_t, int64_t, uint8_t*);
extern int32_t dur8_or_lazy(uint8_t, int64_t, uint8_t*);
extern int32_t dur8_neg_lazy(uint8_t, uint8_t, uint8_t*);
extern int32_t dur8_nested_lazy(uint8_t, uint8_t, uint8_t, uint8_t*);
extern int32_t dur8_main(int64_t*);
int main(void){
 int total=0;
 uint8_t out[3]={0xab,0xcc,0xcd};
 for (int a=0;a<4;a++){
   int64_t xs[]={0,1,-1,INT64_MIN,INT64_MAX};
   for (int i=0;i<5;i++){
     int64_t x=xs[i];
     for (int is_or=0;is_or<2;is_or++){
       out[1]=0xcc;
       int code=is_or?dur8_or_lazy(a,x,&out[1]):dur8_and_lazy(a,x,&out[1]);
       int trap=a>1 || (x==0 && (is_or ? !a : a));
       assert(code==(trap?1:0));
       assert(out[1]==(trap ? 0xcc : (is_or ? a || 1/x>0 : a && 1/x>0)));
       assert(out[0]==0xab && out[2]==0xcd);total++;
     }
   }
   for (int b=0;b<4;b++){
     out[1]=0xcc;
     int code=dur8_neg_lazy(a,b,&out[1]);int trap=a>1||b>1;
     assert(code==(trap?1:0)); assert(out[1]==(trap?0xcc:!(a&&b)));
     assert(out[0]==0xab && out[2]==0xcd);total++;
     for (int c=0;c<4;c++){
       out[1]=0xcc; code=dur8_nested_lazy(a,b,c,&out[1]);trap=a>1||b>1||c>1;
       assert(code==(trap?1:0)); assert(out[1]==(trap?0xcc:((a||b)&&c)));
       assert(out[0]==0xab && out[2]==0xcd);total++;
     }
   }
 }
 int64_t outint[3]={-11,-22,-33};
 assert(dur8_main(&outint[1])==0 && outint[1]==42 && outint[0]==-11 && outint[2]==-33);total++;
 printf("Checks passed: %d including invalid byte and no-write traps\n",total);
}
