/* 这张小盘故意把代码和数据放在同一页, 还会在运行中改下一条指令. */
.code16
.text
.globl _start
_start:
    ljmp $0,$flat
flat:
    cli
    cld
    xor %ax,%ax
    mov %ax,%ds
    mov %ax,%es
    mov %ax,%ss
    mov $0x9000,%sp

    /* 先翻译一个函数, 交替写同页数据和它的立即数, 指令从第 31 个字节开始. */
    movl $0xc30001b8,0x301e
    mov $0x301e,%di
    mov $257,%cx
again:
    call *%di
    mov %ax,0x3040
    mov %cx,0x301f
    call *%di
    cmp %cx,%ax
    jne bad
    loop again

    /* 位图已经建好, 这时又往同页加新函数. */
    mov %ax,0x3040
    movl $0xc31234b8,0x3200
    mov $0x3200,%di
    call *%di
    cmp $0x1234,%ax
    jne bad
    movb $0xab,0x3202
    call *%di
    cmp $0xab34,%ax
    jne bad

    /* 一条 mov 横跨物理页. 分别动两半, 再做一次跨页写. */
    movl $0xc3aabbB8,0x4ffe
    mov $0x4ffe,%di
    call *%di
    cmp $0xaabb,%ax
    jne bad
    mov %ax,0x4100
    mov %ax,0x5100
    movb $0xcc,0x5000
    call *%di
    cmp $0xccbb,%ax
    jne bad
    mov %ax,0x4100
    mov %ax,0x5100
    movb $0xdd,0x4fff
    call *%di
    cmp $0xccdd,%ax
    jne bad
    movw $0x1357,0x4fff
    call *%di
    cmp $0x1357,%ax
    jne bad

    /* movb $0x2a,0x6106. 紧接着的 mov al,0 必须看到修改. */
    movl $0x610606c6,0x6100
    movl $0xc300b02a,0x6104
    mov $0x6100,%di
    call *%di
    cmp $0x2a,%al
    jne bad
    mov $good,%si
    mov $0x10,%bl
    jmp print
bad:
    mov $error,%si
    mov $0x11,%bl
print:
    lodsb
    test %al,%al
    jz exit
    out %al,$0xe9
    jmp print
exit:
    mov %bl,%al
    out %al,$0xf4
    hlt
good: .asciz "Z7 SMC PASS\r\n"
error: .asciz "Z7 SMC FAIL\r\n"
.org 510
.word 0xaa55
