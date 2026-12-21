/* BIOS 自检时可能覆盖低端内存. 从软盘第二扇区开始读 64 KiB, 包括 setup 和命令行. */
.code16
.global _start
_start:
    cli
    cld
    xorw %ax, %ax
    movw %ax, %ss
    movw $0x7c00, %sp
    sti
    movw $0x8000, %ax
    movw %ax, %es
    xorw %bx, %bx
    xorw %dx, %dx
    movw $2, %cx
load:
    movw $0x0201, %ax
    int $0x13
    jc error
    addw $512, %bx
    jz done
    incb %cl
    cmpb $19, %cl
    jb load
    movb $1, %cl
    xorb $1, %dh
    jnz load
    incb %ch
    jmp load
error:
    movw $0x0e45, %ax
    xorw %bx, %bx
    int $0x10
    cli
    hlt
done:
    cli
    movw $0x3f2, %dx
    movb $0x0c, %al
    outb %al, %dx
    movw $0x8000, %ax
    movw %ax, %ss
    movw $0xe000, %sp
    movw %ax, %ds
    movw %ax, %es
    movw %ax, %fs
    movw %ax, %gs
    /* 软盘 DMA 已经结束. 刷掉旧缓存, 清掉 CR0 的 CD 和 NW, 让内核解压也用上 L1. */
    wbinvd
    movl %cr0, %eax
    andl $0x9fffffff, %eax
    movl %eax, %cr0
    ljmp $0x8020, $0

.org 510
.word 0xaa55
