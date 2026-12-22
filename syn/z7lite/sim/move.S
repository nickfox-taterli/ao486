/* 让原版和 A9 版跑同一张自举盘. 先查复制的边界和异常, 再连续清零和搬运. */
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
    mov $0x7000,%sp
    mov $0x7e00,%bx
    mov $0x0203,%ax
    mov $2,%cx
    xor %dh,%dh
    int $0x13
    jc error16
    jmp tests
error16:
    cld
    xor %ax,%ax
    mov %ax,%ds
    mov $bad,%si
1:  lodsb
    test %al,%al
    jz 2f
    out %al,$0xe9
    jmp 1b
2:  mov $0x11,%al
    out %al,$0xf4
    hlt
go:    .asciz "Z7 MOVE GO\r\n"
good:  .asciz "Z7 MOVE PASS\r\n"
bad:   .asciz "Z7 MOVE FAIL\r\n"
.align 8
gdt:   .quad 0,0x00cf9a000000ffff,0x00cf92000000ffff
gdtr:  .word gdtr-gdt-1
.long gdt
idt:   .fill 14,8
.word fault,8,0x8e00,0
idtr:  .word idtr-idt-1
.long idt
.org 510
.word 0xaa55

tests:
    /* 两个段都不按页对齐. 先绕过 SI, 再绕过 DI, 高半字不能跟着变. */
    mov $0x1001,%ax
    mov %ax,%fs
    mov $0x3003,%ax
    mov %ax,%es
    mov $0xfedc,%bx
    mov $777,%cx
    mov $0x52a6,%ax
1:  mov %ax,%fs:(%bx)
    add $2,%bx
    add $13,%ax
    loop 1b
    movl $0x2121fedc,%esi
    movl $0x3636fd12,%edi
    movl $0x87870309,%ecx
    fs rep movsw
    cmpl $0x212104ee,%esi
    jne error16
    cmpl $0x36360324,%edi
    jne error16
    cmpl $0x87870000,%ecx
    jne error16
    mov $0x52a6,%ax
    mov $0xfd12,%di
    mov $777,%cx
1:  scasw
    jne error16
    add $13,%ax
    loop 1b

    /* 连着两段填不同的字节, 再查未对齐的双字和零次重复. */
    mov $0xff01,%di
    movl $0x6a952a31,%eax
    mov $521,%cx
    rep stosl
    mov $0xff01,%di
    rep stosb
    mov $521,%cx
    repe scasl
    jne error16
    mov $0xff00,%di
    mov $528,%cx
    rep stosb
    mov $0xff00,%di
    mov $528,%cx
    repe scasb
    jne error16
    mov $0xff00,%di
    mov $335,%cx
    rep stosw
    mov $0xff00,%di
    mov $335,%cx
    repe scasw
    jne error16

    /* 反着走的重复指令也得按 DF 的要求逐个挪. */
    std
    mov $0x04ec,%si
    mov $0x3000,%di
    mov $777,%cx
    fs rep movsw
    cld
    add $2,%di
    mov $0x52a6,%ax
    mov $777,%cx
1:  scasw
    jne error16
    add $13,%ax
    loop 1b
    lgdt gdtr
    lidt idtr
    mov %cr0,%eax
    or $1,%al
    mov %eax,%cr0
    ljmpl $8,$paged

.code32
paged:
    mov $16,%eax
    mov %ax,%ds
    mov %ax,%ss
    mov %ax,%es
    mov $0x7000,%esp
    mov $0x1000,%edi
    xor %eax,%eax
    mov $2048,%ecx
    rep stosl
    movl $0x2003,0x1000
    mov $0x2000,%edi
    mov $3,%eax
    mov $256,%ecx
1:  stosl
    add $4096,%eax
    loop 1b
    movl $0x34003,0x20cc
    movl $0,0x2044
    movl $0x21001,0x2084
    mov $0x10c00,%edi
    mov $512,%ecx
    mov $0x917c6f23,%eax
1:  stosl
    add $1709,%eax
    loop 1b
    mov $0x1000,%eax
    mov %eax,%cr3
    mov %cr0,%eax
    or $0x80010000,%eax
    mov %eax,%cr0

    /* 读缺页和写保护恰好落在同一次迭代, 要先报读缺页. */
    xor %ebp,%ebp
    mov $0x10c00,%esi
    mov $0x20c00,%edi
    mov $512,%ecx
    rep movsl
    cmp $2,%ebp
    jne fail
    test %ecx,%ecx
    jne fail
    mov $0x20c00,%edi
    mov $512,%ecx
    mov $0x917c6f23,%eax
1:  scasl
    jne fail
    add $1709,%eax
    loop 1b

    /* 两页别名. 同一块 RAM 往后平移 4 个字节, 结果应是首个双字铺满后面. */
    mov $0x34000,%edi
    xor %eax,%eax
    mov $1024,%ecx
    rep stosl
    movl $0x692cafe3,0x34000
    mov $0x33000,%esi
    mov $0x34004,%edi
    mov $4091,%ecx
    rep movsb
    mov $0x34000,%edi
    mov $1023,%ecx
    mov $0x692cafe3,%eax
    repe scasl
    jne fail
    cmpl $0x002cafe3,0x34ffc
    jne fail

    /* 已翻译过的代码在目标页中间, 复制以后要看到新值. */
    movw $0xc340,0x35400
    xor %eax,%eax
    call 0x35400
    cmp $1,%eax
    jne fail
    movw $0xc348,0x36400
    mov $0x36000,%esi
    mov $0x35000,%edi
    mov $1024,%ecx
    rep movsl
    call 0x35400
    test %eax,%eax
    jne fail

    /* 回到无分页的平坦地址, A20 要打开, 盘上的测试不靠 BIOS 帮忙. */
    mov %cr0,%eax
    and $0x7fffffff,%eax
    mov %eax,%cr0
    in $0x92,%al
    and $0xfe,%al
    or $2,%al
    out %al,$0x92
    mov $go,%esi
    call print
    mov $16,%ebp
again:
    mov $0x200000,%edi
    mov $1048576,%ecx
    xor %eax,%eax
    rep stosl
    cmpl $0x600000,%edi
    jne fail
    mov %ebp,0x200000
    mov %ebp,0x504000
    mov %ebp,0x5ffffc
    mov $0x200000,%esi
    mov $0x600000,%edi
    mov $1048576,%ecx
    rep movsl
    cmp $0xa00000,%edi
    jne fail
    cmp $0x600000,%esi
    jne fail
    cmp %ebp,0x600000
    jne fail
    cmp %ebp,0x904000
    jne fail
    cmp %ebp,0x9ffffc
    jne fail
    dec %ebp
    jnz again
    mov $good,%esi
    mov $0x10,%bl
    jmp result

fault:
    pop %eax
    cmp $256,%ecx
    jne fail
    cmp $0x11000,%esi
    jne fail
    cmp $0x21000,%edi
    jne fail
    mov %cr2,%edx
    inc %ebp
    cmp $1,%ebp
    jne 1f
    test %eax,%eax
    jne fail
    cmp $0x11000,%edx
    jne fail
    movl $0x11003,0x2044
    jmp 2f
1:  cmp $2,%ebp
    jne fail
    cmp $3,%eax
    jne fail
    cmp $0x21000,%edx
    jne fail
    movl $0x21003,0x2084
2:  invlpg (%edx)
    iret
fail:
    mov $bad,%esi
    mov $0x11,%bl
result:
    call print
    mov %bl,%al
    out %al,$0xf4
    hlt
print:
1:  lodsb
    test %al,%al
    jz 2f
    out %al,$0xe9
    jmp 1b
2:  ret
.org 2048
