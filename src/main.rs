#![forbid(unsafe_code)]
use std::{env,fs,process};
#[derive(Clone,Debug,PartialEq)]
enum T { Int(i64), IntMinMagnitude, Word(String), Sym(char) }
fn lex(s:&str)->Result<Vec<T>,String>{
 let mut it=s.chars().peekable(); let mut out=Vec::new();
 while let Some(c)=it.next(){
 if c.is_ascii_whitespace(){continue}
 if c=='/' && it.peek()==Some(&'/'){for x in it.by_ref(){if x=='\n'{break}}continue}
 if c.is_ascii_digit(){let mut n=c.to_string();while it.peek().is_some_and(|x|x.is_ascii_digit()){n.push(it.next().ok_or("lexer")?)}out.push(match n.parse::<u64>() { Ok(n) if n == i64::MIN.unsigned_abs() => T::IntMinMagnitude, Ok(n) if n <= i64::MAX as u64 => T::Int(n as i64), _ => return Err("integer out of range".into()) });}
 else if c.is_ascii_alphabetic()||c=='_'{let mut n=c.to_string();while it.peek().is_some_and(|x|x.is_ascii_alphanumeric()||*x=='_'){n.push(it.next().ok_or("lexer")?)}out.push(T::Word(n));}
 else if "{}();=+-*/%".contains(c){out.push(T::Sym(c));}else{return Err(format!("invalid character: {c}"))}
 if out.len()>10000{return Err("token limit".into())}
 } Ok(out)
}
struct P { t:Vec<T>, i:usize, vars:std::collections::BTreeMap<String,i64> }
impl P{
 fn take(&mut self)->Result<T,String>{let x=self.t.get(self.i).cloned().ok_or("unexpected EOF")?;self.i+=1;Ok(x)}
 fn expect(&mut self,t:T)->Result<(),String>{if self.take()?==t{Ok(())}else{Err(format!("expected {t:?}"))}}
 fn sym(&mut self,c:char)->Result<(),String>{self.expect(T::Sym(c))}
 fn word(&mut self,s:&str)->Result<(),String>{self.expect(T::Word(s.into()))}
 fn expr(&mut self,min:u8,depth:u8)->Result<i64,String>{
 if depth>=64{return Err("expression nesting limit".into())}
 let mut a=match self.take()?{T::Int(n)=>n,T::Word(n)=>*self.vars.get(&n).ok_or("unknown variable")?,T::Sym('(')=>{let n=self.expr(0,depth+1)?;self.sym(')')?;n},T::Sym('-') if self.t.get(self.i)==Some(&T::IntMinMagnitude)=>{if depth+1>=64{return Err("expression nesting limit".into())}self.i+=1;i64::MIN},T::Sym('-')=>self.expr(3,depth+1)?.checked_neg().ok_or("overflow")?,T::IntMinMagnitude=>return Err("integer out of range".into()),_=>return Err("expected expression".into())};
 loop{let (op,p)=match self.t.get(self.i){Some(T::Sym(c @ ('+'|'-')))=>(*c,1),Some(T::Sym(c @ ('*'|'/'|'%')))=>(*c,2),_=>break};if p<min{break}self.i+=1;let b=self.expr(p+1,depth+1)?;a=match op{'+' => a.checked_add(b),'-'=>a.checked_sub(b),'*'=>a.checked_mul(b),'/'=>a.checked_div(b),'%'=>a.checked_rem(b),_=>None}.ok_or("arithmetic overflow or division by zero")?;}Ok(a)
 }
 fn run(&mut self)->Result<i64,String>{
 self.word("int")?;self.word("main")?;self.sym('(')?;self.sym(')')?;self.sym('{')?;
 while self.t.get(self.i)==Some(&T::Word("int".into())){
 self.word("int")?;let n=match self.take()?{T::Word(n)=>n,_=>return Err("expected identifier".into())};
 if ["int","main","return"].contains(&n.as_str())||self.vars.contains_key(&n){return Err("reserved or duplicate identifier".into())}
 self.sym('=')?;let v=self.expr(0,0)?;self.sym(';')?;self.vars.insert(n,v);
 }
 self.word("return")?;let v=self.expr(0,0)?;self.sym(';')?;self.sym('}')?;if self.i!=self.t.len(){return Err("trailing tokens".into())}Ok(v)
 }
}
fn run(s:&str)->Result<i64,String>{if s.len()>65536{return Err("source too large".into())}P{t:lex(s)?,i:0,vars:Default::default()}.run()}
fn main(){let result=(||{let p=env::args().nth(1).ok_or("usage: durc FILE.dur")?;let f=fs::File::open(p).map_err(|e|e.to_string())?;use std::io::Read;let mut s=String::new();f.take(65537).read_to_string(&mut s).map_err(|e|e.to_string())?;run(&s)})();match result{Ok(n)=>println!("{n}"),Err(e)=>{eprintln!("DUR: {e}");process::exit(1)}}}
#[cfg(test)]
mod tests{use super::*;#[test]fn arithmetic(){assert_eq!(run("int main(){int x=6;return x*7+1;}"),Ok(43));}#[test]fn rejects(){for s in ["int main(){return 1/0;}","int main(){return 9223372036854775807+1;}","int main(){return x;}","int main(){return 1;} garbage"]{assert!(run(s).is_err());}}}

#[cfg(test)]
mod legacy_comment_tests {
    use super::*;
    #[test]
    fn line_comments_resume_at_next_line_and_keep_division() {
        assert_eq!(run("int main(){ // comment\nreturn 84/2;} // end"), Ok(42));
        assert_eq!(run("// head\r\nint main(){return 42;}"), Ok(42));
    }
}
