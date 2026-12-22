/* 两块板启动同一张 IDE 盘. 在实模式下跑, 用 8254 计时, 串口和屏幕各留一份. */
.code16
.text
.global _start
_start:
    cli
    ljmp $0,$begin
begin:
    xorw %ax,%ax
    movw %ax,%ss
    movw $0x7c00,%sp
    movw %ax,%ds
    movw %ax,%es
    cld
    sti
    movw $0x0203,%ax
    movw $0x7e00,%bx
    movw $2,%cx
    movw $0x80,%dx
    int $0x13
    jc disk_error
    movw $3,%ax
    int $0x10
    cli
    xorw %ax,%ax
    movw %ax,%ds
    movw $0xb800,%ax
    movw %ax,%gs
    movw $0x3fb,%dx
    movb $3,%al
    outb %al,%dx
    incw %dx
    xorb %al,%al
    outb %al,%dx
    wbinvd
    movl %cr0,%eax
    andl $0x9fffffff,%eax
    movl %eax,%cr0
    jmp run
disk_error:
    movw $0x0e45,%ax
    movw $7,%bx
    int $0x10
halt:
    cli
    hlt
    jmp halt

/* 模式 2 每拍减一, 每 65536 拍让 IRQ0 给高位加一. 读到一半遇上 IRQ0 就重来. */
irq0:
    pushw %ax
    incw epoch
    movb $0x20,%al
    outb %al,$0x20
    popw %ax
    iret
now:
    movzwl epoch,%edx
    xorb %al,%al
    outb %al,$0x43
    inb $0x40,%al
    movb %al,%ah
    inb $0x40,%al
    xchgb %al,%ah
    negw %ax
    cmpw epoch,%dx
    jne now
    shll $16,%edx
    movw %ax,%dx
    movl %edx,%eax
.ifdef COMPARE
    /* TCG 偶尔先让计数器绕回, 再把 IRQ0 送给客机. 等高位补上, 别把负数印成 42 亿. */
    cmpl previous,%eax
    jb now
    movl %eax,previous
.endif
    ret
start:
    call now
    movl %eax,stamp
    ret
elapsed:
    call now
    subl stamp,%eax

/* 右对齐十位十进制数. GS 一直指着文本显存, 不用 BIOS 的时钟服务. */
number:
    movw $digits,%di
    movw $10,%cx
1:  movb $32,(%di)
    incw %di
    loop 1b
    movl $10,%ecx
2:  xorl %edx,%edx
    divl %ecx
    addb $48,%dl
    decw %di
    movb %dl,(%di)
    testl %eax,%eax
    jnz 2b
    movw $digits,%si
puts:
    movw $0x3f8,%dx
    movw cursor,%di
    cld
3:  lodsb
    testb %al,%al
    jz 6f
    outb %al,%dx
    cmpb $13,%al
    je 3b
    cmpb $10,%al
    je 5f
    movb color,%ah
    movw %ax,%gs:(%di)
    addw $2,%di
    jmp 3b
5:  addw $160,line
    movw line,%di
    jmp 3b
6:  movw %di,cursor
    ret
line:   .word 164
cursor: .word 164
color:  .byte 0x0f
digits: .space 10
        .byte 0
epoch:  .word 0
stamp:  .long 0
total:  .long 0
.org 510
.word 0xaa55

run:
    movw $irq0,0x20
    movw $0,0x22
    movb $0xfe,%al
    outb %al,$0x21
    movb $0x34,%al
    outb %al,$0x43
    xorb %al,%al
    outb %al,$0x40
    outb %al,$0x40
    sti
    hlt
    xorl %eax,%eax
    cpuid
.ifdef COMPARE
    /* 同盘测 A9 上的 TCG 时保留真实厂商字符串, 也不放宽原验收盘的检查. */
    movl %ebx,vendor
    movl %edx,vendor+4
    movl %ecx,vendor+8
    movw $model,%si
    call puts
.else
    cmpl $0x696e6547,%ebx
    jne failed
    cmpl $0x41656e75,%edx
    jne failed
    cmpl $0x3638344f,%ecx
    jne failed
.endif
    movb $0x0b,color
    movw $title,%si
    call puts
    movb $0x0f,color
    call now
    movl %eax,total
trial:
    movw $row,%si
    call puts

    /* 和 Z7BENCH 里一样, 把 524288 轮的结果跟预先算好的数比一下. */
    call start
    movl $0x20148610,%eax
    movl $524288,%ecx
1:  roll $7,%eax
    xorl %ecx,%eax
    addl $0x01048610,%eax
    decl %ecx
    jnz 1b
    cmpl $0xd180407e,%eax
    jne failed
    call elapsed

    /* 每轮换种子, 写满 2 KiB 就倒着核对. 接着对最后一份做 128 轮读校验. */
    call start
    movw $0x1000,%dx
    movw %dx,%es
    movl $0x486a55aa,%ebx
    movw $128,%bp
2:  movl %ebx,%eax
    xorw %si,%si
    movw $512,%cx
    call fill
    movw $512,%cx
    call verify
    incl %ebx
    decw %bp
    jnz 2b
    call elapsed
    call start
    xorl %eax,%eax
    movw $128,%bp
3:  xorw %si,%si
    movw $512,%cx
    call sum
    decw %bp
    jnz 3b
    cmpl $0x524c8000,%eax
    jne failed
    call elapsed

    /* 大块从 10000h 一直写到 4ffffh, 再从末尾倒着查. 四个段的图案不同. */
    call start
    movl $0x486a55aa,%eax
    movw $0x1000,%dx
    xorw %si,%si
4:  movw %dx,%es
    movw $16384,%cx
    call fill
    addw $0x1000,%dx
    cmpw $0x5000,%dx
    jne 4b
5:  subw $0x1000,%dx
    movw %dx,%es
    movw $16384,%cx
    call verify
    cmpw $0x1000,%dx
    jne 5b
    cmpl $0x486a55aa,%eax
    jne failed
    call elapsed
    call start
    xorl %eax,%eax
    movw $0x1000,%dx
    xorw %si,%si
6:  movw %dx,%es
    movw $16384,%cx
    call sum
    addw $0x1000,%dx
    cmpw $0x5000,%dx
    jne 6b
    cmpl $0x18cd8000,%eax
    jne failed
    call elapsed
    movw $crlf,%si
    call puts
    incb row+4
    cmpb $'6',row+4
    jne trial
    call now
    subl total,%eax
    movl %eax,total
    movw $duration,%si
    call puts
    movl total,%eax
    call number
    movb $0x0a,color
    movw $passed,%si
    call puts
    jmp halt

fill:
    movl %eax,%es:(%si)
    addl $0x9e3779b9,%eax
    addw $4,%si
    loop fill
    ret
verify:
    subw $4,%si
    subl $0x9e3779b9,%eax
    cmpl %es:(%si),%eax
    jne failed
    loop verify
    ret
sum:
    addl %es:(%si),%eax
    addw $4,%si
    loop sum
    ret
failed:
    movb $0x0c,color
    movw $error,%si
    call puts
    jmp halt

.ifdef COMPARE
previous: .long 0
model:    .ascii "CPUID "
vendor:   .ascii "            "
          .asciz "\r\n"
.endif
title:    .ascii "AO486 BENCH 1   /   x86 real mode   /   PIT 1193182 Hz\r\n\r\n"
          .ascii "ALU    524288 rounds of ROL, XOR, ADD, DEC, JNZ\r\n"
          .ascii "W+V    256 KiB write + reverse verify    R    256 KiB read + sum\r\n\r\n"
          .ascii "PIT ticks     ALU    2K W+V      2K R  256K W+V    256K R\r\n"
          .asciz "GO\r\n"
row:      .asciz "RUN 1  "
crlf:     .asciz "\r\n"
duration: .asciz "\r\nTOTAL  "
passed:   .asciz "\r\n\r\nAO486 BENCH PASS\r\n"
error:    .asciz "\r\nAO486 BENCH FAIL\r\n"
.org 2048
