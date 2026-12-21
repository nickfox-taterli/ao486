/* 实板复现自修改代码. 先把小函数读进指令缓存, 再改立即数, 串行化后重新调用. */
.code16
.global _start
_start:
    cli
    ljmp $0, $begin
begin:
    xorw %ax, %ax
    movw %ax, %ss
    movw $0x7c00, %sp
    movw %ax, %ds
    wbinvd
    movl %cr0, %eax
    andl $0x9fffffff, %eax
    movl %eax, %cr0

    call worker
    outb %al, $0xe9
    movb $'B', worker+1
    movb worker+1, %al
    outb %al, $0xe9
    xorl %eax, %eax
    cpuid
    call worker
    outb %al, $0xe9

    /* 最后再刷一遍缓存做对照. 四个字符应该是 ABBB. */
    wbinvd
    call worker
    outb %al, $0xe9
stop:
    hlt
    jmp stop

.org 0x100
worker:
    movb $'A', %al
    ret
.org 510
.word 0xaa55
