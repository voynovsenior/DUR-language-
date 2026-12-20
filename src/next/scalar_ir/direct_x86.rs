//! Restricted GNU x86-64 SysV lowering. The checked IR is the only input.
use super::{
    Binary, Exit, Id, LinkedFunction, Op, R, Signature, Ty, Unary, VerifiedFunction,
    VerifiedProgram, WrappingOp,
};
use std::fmt::Write as _;

const PARAMS: [&str; 6] = ["%rdi", "%rsi", "%rdx", "%rcx", "%r8", "%r9"];
const MAX_LOCALS: usize = 256;
const MAX_TEMPS: usize = 128;
const MAX_ASM_BYTES: usize = 16 * 1024 * 1024;

const FAILURES: [(&str, &str); 12] = [
    (
        "fuel",
        "DUR: execution limit: statement and loop budget exhausted",
    ),
    ("depth", "DUR: execution limit: call depth exceeded"),
    ("add", "DUR: arithmetic trap: addition overflow"),
    ("sub", "DUR: arithmetic trap: subtraction overflow"),
    ("mul", "DUR: arithmetic trap: multiplication overflow"),
    ("neg", "DUR: arithmetic trap: negation overflow"),
    ("div_zero", "DUR: arithmetic trap: division by zero"),
    ("div_over", "DUR: arithmetic trap: division overflow"),
    ("rem_zero", "DUR: arithmetic trap: remainder by zero"),
    ("rem_over", "DUR: arithmetic trap: remainder overflow"),
    (
        "shift_count",
        "DUR: arithmetic trap: shift count out of range",
    ),
    ("shift_over", "DUR: arithmetic trap: left shift overflow"),
];

fn unsupported(message: &str) -> String {
    format!("direct x86-64 Linux backend: {message}")
}

fn slot(index: usize) -> usize {
    8 * (index + 1)
}

struct Frame<'a> {
    out: &'a mut String,
    locals: usize,
    depth: usize,
}

impl Frame<'_> {
    fn push(&mut self, src: &str) -> R<()> {
        if self.depth >= MAX_TEMPS {
            return Err(unsupported("operand stack limit (128)"));
        }
        writeln!(
            self.out,
            "  movq {src}, -{}(%rbp)",
            slot(self.locals + self.depth)
        )
        .unwrap();
        self.depth += 1;
        Ok(())
    }

    fn pop(&mut self, dest: &str) -> R<()> {
        self.depth = self
            .depth
            .checked_sub(1)
            .ok_or_else(|| unsupported("invalid operand stack"))?;
        writeln!(
            self.out,
            "  movq -{}(%rbp), {dest}",
            slot(self.locals + self.depth)
        )
        .unwrap();
        Ok(())
    }

    fn tick(&mut self) {
        self.out
            .push_str("  subq $1, .Ldur_fuel(%rip)\n  jb .Ldur_fail_fuel\n");
    }

    fn binary(&mut self, kind: Binary, op_label: &str) -> R<()> {
        self.pop("%rcx")?;
        self.pop("%rax")?;
        use Binary::*;
        match kind {
            Add => self
                .out
                .push_str("  addq %rcx, %rax\n  jo .Ldur_fail_add\n"),
            Sub => self
                .out
                .push_str("  subq %rcx, %rax\n  jo .Ldur_fail_sub\n"),
            Mul => self
                .out
                .push_str("  imulq %rcx, %rax\n  jo .Ldur_fail_mul\n"),
            Div | Rem => {
                let code = if kind == Div { "div" } else { "rem" };
                writeln!(self.out, "  testq %rcx, %rcx\n  je .Ldur_fail_{code}_zero\n  cmpq $-1, %rcx\n  jne {op_label}\n  movabsq $-9223372036854775808, %r8\n  cmpq %r8, %rax\n  je .Ldur_fail_{code}_over\n{op_label}:\n  cqto\n  idivq %rcx").unwrap();
                if kind == Rem {
                    self.out.push_str("  movq %rdx, %rax\n");
                }
            }
            Shl | Shr => {
                self.out
                    .push_str("  cmpq $63, %rcx\n  ja .Ldur_fail_shift_count\n");
                if kind == Shl {
                    self.out.push_str("  movq %rax, %r8\n  shlq %cl, %rax\n  movq %rax, %r9\n  sarq %cl, %r9\n  cmpq %r8, %r9\n  jne .Ldur_fail_shift_over\n");
                } else {
                    self.out.push_str("  sarq %cl, %rax\n");
                }
            }
            BitAnd => self.out.push_str("  andq %rcx, %rax\n"),
            BitXor => self.out.push_str("  xorq %rcx, %rax\n"),
            BitOr => self.out.push_str("  orq %rcx, %rax\n"),
            Eq | Ne | Lt | Le | Gt | Ge => {
                let set = match kind {
                    Eq => "sete",
                    Ne => "setne",
                    Lt => "setl",
                    Le => "setle",
                    Gt => "setg",
                    Ge => "setge",
                    _ => unreachable!(),
                };
                writeln!(
                    self.out,
                    "  cmpq %rcx, %rax\n  {set} %al\n  movzbq %al, %rax"
                )
                .unwrap();
            }
            And | Or => return Err(unsupported("expected lowered short circuit")),
        }
        self.push("%rax")
    }

    fn op(&mut self, op: &Op, label: &str, signatures: &[Signature]) -> R<()> {
        match *op {
            Op::Tick => self.tick(),
            Op::Int(n) => {
                writeln!(self.out, "  movabsq ${n}, %rax").unwrap();
                self.push("%rax")?;
            }
            Op::Bool(b) => {
                writeln!(self.out, "  movq ${}, %rax", i32::from(b)).unwrap();
                self.push("%rax")?;
            }
            Op::Read(index) if index < self.locals => {
                writeln!(self.out, "  movq -{}(%rbp), %rax", slot(index)).unwrap();
                self.push("%rax")?;
            }
            Op::Write(index) if index < self.locals => {
                self.pop("%rax")?;
                writeln!(self.out, "  movq %rax, -{}(%rbp)", slot(index)).unwrap();
            }
            Op::Unary(unary) => {
                self.pop("%rax")?;
                self.out.push_str(match unary {
                    Unary::Neg => "  negq %rax\n  jo .Ldur_fail_neg\n",
                    Unary::Not => "  xorq $1, %rax\n",
                    Unary::BitNot => "  notq %rax\n",
                });
                self.push("%rax")?;
            }
            Op::Binary(binary) => self.binary(binary, label)?,
            Op::Wrapping(op) => {
                self.pop("%rcx")?;
                self.pop("%rax")?;
                self.out.push_str(match op.op {
                    WrappingOp::Add => "  addq %rcx, %rax\n",
                    WrappingOp::Sub => "  subq %rcx, %rax\n",
                    WrappingOp::Mul => "  imulq %rcx, %rax\n",
                });
                self.push("%rax")?;
            }
            Op::Call(id) => {
                let len = signatures
                    .get(id)
                    .ok_or_else(|| unsupported("invalid call target"))?
                    .params
                    .len();
                for reg in PARAMS[..len].iter().rev() {
                    self.pop(reg)?;
                }
                writeln!(self.out, "  call .Ldur_fn_{id}").unwrap();
                self.push("%rax")?;
            }
            _ => {
                return Err(unsupported(
                    "operation is outside the verified int/bool profile",
                ));
            }
        }
        Ok(())
    }
}

fn function(
    out: &mut String,
    function: &VerifiedFunction,
    id: Id,
    signatures: &[Signature],
) -> R<()> {
    let graph = &function.graph;
    let locals = graph.locals.len();
    if locals > MAX_LOCALS
        || graph
            .locals
            .iter()
            .any(|ty| !matches!(ty, Ty::Int | Ty::Bool))
    {
        return Err(unsupported("at most 256 int/bool locals are supported"));
    }
    let frame = (8 * (locals + MAX_TEMPS)).next_multiple_of(16);
    writeln!(
        out,
        ".Ldur_fn_{id}:\n  pushq %rbp\n  movq %rsp, %rbp\n  subq ${frame}, %rsp"
    )
    .unwrap();
    let mut frame = Frame {
        out,
        locals,
        depth: 0,
    };
    // Match native source fuel/depth, including the entry tick for each call.
    frame.tick();
    frame.out.push_str(
        "  cmpq $128, .Ldur_depth(%rip)\n  jae .Ldur_fail_depth\n  incq .Ldur_depth(%rip)\n",
    );
    for (i, reg) in PARAMS[..signatures[id].params.len()].iter().enumerate() {
        writeln!(frame.out, "  movq {reg}, -{}(%rbp)", slot(i)).unwrap();
    }
    for (block_id, (block, initial)) in graph.blocks.iter().zip(&function.block_stacks).enumerate()
    {
        if initial.len() > MAX_TEMPS || initial.iter().any(|ty| !matches!(ty, Ty::Int | Ty::Bool)) {
            return Err(unsupported("unsupported operand at a control-flow join"));
        }
        frame.depth = initial.len();
        writeln!(frame.out, ".Ldur_f{id}_b{block_id}:").unwrap();
        for (i, op) in block.ops.iter().enumerate() {
            frame.op(op, &format!(".Ldur_f{id}_b{block_id}_op{i}"), signatures)?;
        }
        match block.exit {
            Exit::Jump(to) => {
                writeln!(frame.out, "  jmp .Ldur_f{id}_b{to}").unwrap();
            }
            Exit::If(yes, no) => {
                frame.pop("%rax")?;
                writeln!(
                    frame.out,
                    "  testq %rax, %rax\n  jne .Ldur_f{id}_b{yes}\n  jmp .Ldur_f{id}_b{no}"
                )
                .unwrap();
            }
            Exit::Return => {
                frame.pop("%rax")?;
                frame
                    .out
                    .push_str("  decq .Ldur_depth(%rip)\n  leave\n  ret\n");
            }
            _ => return Err(unsupported("unsupported control-flow edge")),
        }
        if frame.out.len() > MAX_ASM_BYTES {
            return Err(unsupported("assembly byte limit (16 MiB)"));
        }
    }
    Ok(())
}

pub(super) fn emit(program: &VerifiedProgram) -> R<String> {
    for sig in &program.signatures {
        if sig.params.len() > PARAMS.len()
            || sig
                .params
                .iter()
                .any(|ty| !matches!(ty, Ty::Int | Ty::Bool))
            || !matches!(sig.ret, Ty::Int | Ty::Bool)
        {
            return Err(unsupported(
                "functions require int/bool and at most six arguments",
            ));
        }
    }
    let mut out = String::new();
    out.push_str(".data\n.p2align 3\n.Ldur_fuel:\n  .quad 1000000\n.Ldur_depth:\n  .quad 0\n.section .rodata\n.Ldur_output:\n  .string \"%ld\\n\"\n");
    for (name, message) in FAILURES {
        writeln!(out, ".Ldur_message_{name}:\n  .ascii \"{message}\\n\"").unwrap();
    }
    out.push_str(
        ".text\n.globl main\n.type main,@function\nmain:\n  pushq %rbp\n  movq %rsp, %rbp\n",
    );
    writeln!(out, "  call .Ldur_fn_{}", program.entry).unwrap();
    out.push_str("  movq %rax, %rsi\n  leaq .Ldur_output(%rip), %rdi\n  xorl %eax, %eax\n  call printf@PLT\n  xorl %eax, %eax\n  leave\n  ret\n.size main, .-main\n");
    for (name, message) in FAILURES {
        writeln!(out, ".Ldur_fail_{name}:\n  movl $2, %edi\n  leaq .Ldur_message_{name}(%rip), %rsi\n  movl ${}, %edx\n  call write@PLT\n  movl $1, %edi\n  call exit@PLT\n  ud2", message.len() + 1).unwrap();
    }
    for (id, item) in program.functions.iter().enumerate() {
        let LinkedFunction::Local(body) = item else {
            return Err(unsupported("linked providers are not supported"));
        };
        function(&mut out, body, id, &program.signatures)?;
    }
    out.push_str(".section .note.GNU-stack,\"\",@progbits\n");
    Ok(out)
}
