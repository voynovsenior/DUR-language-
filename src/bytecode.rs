use crate::{ast::Expr, diagnostic::Error};
use std::collections::BTreeMap;
const MAGIC: &[u8] = b"DUR0";
pub fn build(source: &str) -> Result<Vec<u8>, Error> {
    let p = crate::compile(source)?;
    let mut out = MAGIC.to_vec();
    let mut names = BTreeMap::new();
    for (i,n) in p.nodes.iter().enumerate() {
        match &n.expr {
            Expr::Int(v) => {out.push(1);out.extend(v.to_le_bytes());}
            Expr::Name(s) => {out.push(2);let id: u32 = *names.get(s).ok_or(Error::new(n.offset,"unknown name"))?;out.extend(id.to_le_bytes());}
            Expr::Neg(a) => {out.push(3);out.extend((*a as u32).to_le_bytes());}
            Expr::Binary(op,a,b) => {out.push(*op);out.extend((*a as u32).to_le_bytes());out.extend((*b as u32).to_le_bytes());}
        }
        for l in p.locals.iter().filter(|l| l.value == i) {names.insert(l.name.clone(), i as u32);}
    }
    out.push(0);
    Ok(out)
}
fn read<const N: usize>(code: &[u8], pos: &mut usize) -> Result<[u8;N], Error> {
    let end = pos.checked_add(N).ok_or(Error::new(*pos,"offset overflow"))?;
    let bytes = code.get(*pos..end).ok_or(Error::new(*pos,"truncated bytecode"))?;
    *pos=end;
    bytes.try_into().map_err(|_|Error::new(end,"invalid operand"))
}
fn operand(code:&[u8], pos:&mut usize, values:&[i64])->Result<i64,Error>{
    let id=u32::from_le_bytes(read(code,pos)?) as usize;
    values.get(id).copied().ok_or(Error::new(*pos,"invalid register"))
}
pub fn execute(code:&[u8])->Result<i64,Error>{
    if code.len()>100000 || !code.starts_with(MAGIC){return Err(Error::new(0,"invalid bytecode header or size"));}
    let mut pos=4;
    let mut values:Vec<i64>=Vec::new();
    loop {
        let [op]=read(code,&mut pos)?;
        if op==0 {
            if pos!=code.len(){return Err(Error::new(pos,"trailing bytecode"));}
            return values.last().copied().ok_or(Error::new(pos,"empty program"));
        }
        if values.len()>=10000{return Err(Error::new(pos,"instruction limit"));}
        let v=match op {
            1=>i64::from_le_bytes(read(code,&mut pos)?),
            2=>operand(code,&mut pos,&values)?,
            3=>operand(code,&mut pos,&values)?.checked_neg().ok_or(Error::new(pos,"overflow"))?,
            b'+'|b'-'|b'*'|b'/'|b'%'=>{
                let a=operand(code,&mut pos,&values)?;
                let b=operand(code,&mut pos,&values)?;
                match op {b'+'=>a.checked_add(b),b'-'=>a.checked_sub(b),b'*'=>a.checked_mul(b),b'/'=>a.checked_div(b),_=>a.checked_rem(b)}.ok_or(Error::new(pos,"arithmetic trap"))?
            }
            _=>return Err(Error::new(pos,"unknown opcode"))
        };
        values.push(v);
    }
}
