/* 这是让板上的 ao486 自己跑的验收扇区. 每通过一步在 E9 端口留一个字符. */
.code16
.global _start
_start:
    cli
    xorw %ax, %ax
    movw %ax, %ss
    movw $0x7c00, %sp
    movw %ax, %ds
    movw %ax, %es
    cld
    sti
    movb $'B', %al
    outb %al, $0xe9

    /* 把空白 IDE 的第二扇区写满, 清掉内存里的副本再让 BIOS 读回来. */
    movw $0x8000, %di
    movw $256, %cx
    movw $0x486a, %ax
    rep stosw
    movw $0x8000, %bx
    movw $2, %cx
    movw $0x80, %dx
    movw $0x0301, %ax
    int $0x13
    jc disk_error
    xorw %ax, %ax
    movw $0x8000, %di
    movw $256, %cx
    rep stosw
    movw $0x8000, %bx
    movw $2, %cx
    movw $0x80, %dx
    movw $0x0201, %ax
    int $0x13
    jc disk_error
    movw $0x8000, %di
    movw $256, %cx
    movw $0x486a, %ax
    repe scasw
    jne disk_error
    movb $'D', %al
    outb %al, $0xe9
    movw $0x13, %ax
    int $0x10

    /* 打开 A20, 进入 32 位保护模式. 不靠 BIOS 的扩展内存例程. */
    cli
    movb $2, %al
    outb %al, $0x92
    xorw %ax, %ax
    movw %ax, %ds
    lgdt gdtr
    movl %cr0, %eax
    orl $1, %eax
    movl %eax, %cr0
    ljmp $8, $protected

disk_error:
    movb $'d', %al
    outb %al, $0xe9
    cli
    hlt
    jmp disk_error
.align 8
gdt:
    .quad 0
    .quad 0x00cf9a000000ffff
    .quad 0x00cf92000000ffff
gdtr:
    .word 23
    .long gdt

.code32
protected:
    movw $16, %ax
    movw %ax, %ds
    movw %ax, %es
    movw %ax, %ss
    movl $0x7c00, %esp
    movb $'P', %al
    outb %al, $0xe9
    /* 32 MiB 里的每个高端页都写不同的数据, 全写完再核对. */
    movl $0x100ffc, %edi
fill:
    movl %edi, %eax
    xorl $0xa5c33c5a, %eax
    movl %eax, (%edi)
    addl $4096, %edi
    cmpl $0x2000000, %edi
    jb fill
    movl $0x100ffc, %edi
check:
    movl %edi, %eax
    xorl $0xa5c33c5a, %eax
    cmpl %eax, (%edi)
    jne ram_error
    addl $4096, %edi
    cmpl $0x2000000, %edi
    jb check
    movb $'M', %al
    outb %al, $0xe9

    /* 重新写 VGA 的调色板, 然后用 13h 模式画出八色条. */
    movw $0x3c8, %dx
    xorb %al, %al
    outb %al, %dx
    incw %dx
    movl $palette, %esi
    movl $24, %ecx
    rep outsb
    movl $0xa0000, %edi
    movl $200, %edx
row:
    xorl %eax, %eax
stripe:
    movl $40, %ecx
    rep stosb
    incl %eax
    cmpl $8, %eax
    jb stripe
    decl %edx
    jnz row
    movb $'V', %al
    outb %al, $0xe9

key:
    inb $0x64, %al
    testb $1, %al
    jz key
    inb $0x60, %al
    cmpb $0x1e, %al
    jne key
    movb $'K', %al
    outb %al, $0xe9
    /* 第二个按键从 CH9350L 解包入口进来, BIOS 已让 8042 翻译成第一套码. */
usb_key:
    inb $0x64, %al
    testb $1, %al
    jz usb_key
    inb $0x60, %al
    cmpb $0x30, %al
    jne usb_key
    movb $'U', %al
    outb %al, $0xe9
idle:
    hlt
    jmp idle
ram_error:
    movb $'m', %al
    outb %al, $0xe9
    jmp idle
palette:
    .byte 63,63,63, 63,63,0, 0,63,63, 0,63,0, 63,0,63, 63,0,0, 0,0,63, 0,0,0
.org 510
.word 0xaa55
