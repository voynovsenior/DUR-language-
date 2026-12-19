# ADR 0050: bounded one-shot IRQ on QEMU AArch64 virt

The freestanding example extends ADR 0040's synchronous EL1h probe with one
asynchronous event. It does not change DUR source semantics, the static C
ABI or the object format. On the fixture's single virtual Cortex-A53,
the Arm virtual timer raises PPI 27 through QEMU virt's GICv2 model.
Only IRQ is temporarily unmasked, and only this timer interrupt is admitted.

The guest programs the timer about 10 ms into the future and polls for
completion against a guest counter deadline of about 500 ms. The host
independently bounds runtime. While handling the interrupt, the vector
checks the saved exception state, acknowledges PPI 27, checks that the
GIC reports it active, and validates the virtual timer's asserted status.
It then disables the level-triggered source and completes the interrupt
by writing back the original acknowledge token. The handler restores all
general-purpose registers it touched and returns through ERET. No DUR or
C function is called from the asynchronous handler.

The caller requires one observed interrupt, no active or pending timer in
the GIC, a disabled timer, preserved registers and stack, and a successful
post-interrupt scalar DUR call. There are also two negative assembly
variants. The first leaves the timer disabled and must reach a bounded
missing-event failure. The second acknowledges the interrupt but omits
end-of-interrupt and must fail the separate active/pending audit. Both use
the same generated DUR object as the positive fixture.

The addresses, interrupt assignment and memory model are for this QEMU
machine only, as documented by [QEMU's virt implementation][qemu-virt]
and the [Arm Generic Timer guide][arm-timer]. There is no general IRQ
dispatcher, interrupt nesting, concurrency, board discovery, GICv3,
EL0, MMU or bare-metal hardware support implied by this probe. The IRQ
is a real event in **emulated** hardware, not an instruction-generated
synchronous exception or proof of a physical-device boot.

[qemu-virt]: https://gitlab.com/qemu-project/qemu/-/blob/v10.0.0/hw/arm/virt.c
[arm-timer]: https://developer.arm.com/-/media/Arm%20Developer%20Community/PDF/Learn%20the%20Architecture/Generic%20Timer.pdf
