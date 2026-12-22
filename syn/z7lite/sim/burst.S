/* 把 REP 和逐字 I/O 交替搭配, 两个方向分开查. 这个盘只在 QEMU 快照上写. */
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
    jc bad
    jmp tests
bad:
    cld
    mov $error,%si
    mov $0x11,%bl
    jmp print
print:
    xor %ax,%ax
    mov %ax,%ds
1:  lodsb
    test %al,%al
    jz 2f
    out %al,$0xe9
    jmp 1b
2:  mov %bl,%al
    out %al,$0xf4
    hlt

/* %ah 是命令, %al 是扇区数. 等到真正有数据, 不假设写扇区一定同步完成. */
command:
    push %ax
    call idle
    mov $0x1f6,%dx
    mov $0xe0,%al
    out %al,%dx
    pop %ax
    mov $0x1f2,%dx
    out %al,%dx
    inc %dx
    mov $4,%al
    out %al,%dx
    inc %dx
    xor %al,%al
    out %al,%dx
    inc %dx
    out %al,%dx
    mov $0x1f7,%dx
    mov %ah,%al
    out %al,%dx
wait_data:
    mov $0x1f7,%dx
1:  in %dx,%al
    test $0x80,%al
    jnz 1b
    test $0x21,%al
    jnz bad
    test $8,%al
    jz 1b
    mov $0x1f0,%dx
    ret
idle:
    mov $0x1f7,%dx
1:  in %dx,%al
    test $0x80,%al
    jnz 1b
    test $0x29,%al
    jnz bad
    ret
error: .asciz "Z7 PIO FAIL\r\n"
good: .asciz "Z7 PIO PASS\r\n"
begin: .asciz "Z7 PIO GO\r\n"
.org 510
.word 0xaa55
tests:
    cli
    mov $0x2000,%ax
    mov %ax,%ds
    mov %ax,%es
    xor %bx,%bx

/* 让 SI 和 DI 的高 16 位都非零, 包括 0xffff 附近的回绕. */
again:
    mov %cs:positions(%bx),%bp
    mov $0xa1570000,%edi
    mov %bp,%di
    mov $256,%cx
    mov $0x1357,%ax
1:  stosw
    add $0x9e37,%ax
    loop 1b
    mov $0x3001,%ax
    call command
    mov $0x55550000,%esi
    mov %bp,%si
    mov $0x5a5a0100,%ecx
    rep outsw
    cmp $0x5a5a0000,%ecx
    jne bad
    sub $512,%si
    cmp %bp,%si
    jne bad
    shr $16,%esi
    cmp $0x5555,%si
    jne bad
    mov $0x2001,%ax
    call command
    mov $256,%cx
    mov $0x1357,%di
1:  in %dx,%ax
    cmp %di,%ax
    jne bad
    add $0x9e37,%di
    loop 1b
    mov $0x3001,%ax
    call command
    mov $256,%cx
    mov $0x4158,%ax
1:  out %ax,%dx
    add $0x45f3,%ax
    loop 1b
    mov $0x2001,%ax
    call command
    mov %bp,%di
    mov $0xace00100,%ecx
    rep insw
    cmp $0xace00000,%ecx
    jne bad
    sub $512,%di
    cmp %bp,%di
    jne bad
    shr $16,%edi
    cmp $0xa157,%di
    jne bad
    mov %bp,%si
    mov $256,%cx
    mov $0x4158,%di
1:  lodsw
    cmp %di,%ax
    jne bad
    add $0x45f3,%di
    loop 1b
    add $2,%bx
    cmp $(endpos-positions),%bx
    jb again

/* 逆向写, 32 位地址读. 分三次把一扇区读完, 顺带查 CX 为零不会动设备. */
    mov $0x3001,%ax
    call command
    mov %bp,%si
    add $510,%si
    std
    mov $256,%cx
    rep outsw
    cld
    mov $0x2001,%ax
    call command
    mov $0x6f00,%edi
    xor %ecx,%ecx
    addr32 rep insw
    mov $5,%cx
    addr32 rep insw
    mov $16,%cx
    addr32 rep insw
    mov $235,%cx
    addr32 rep insw
    cmp $0x7100,%edi
    jne bad
    mov $0x6f00,%si
    mov $256,%cx
    mov $(0x4158+255*0x45f3)&65535,%di
1:  lodsw
    cmp %di,%ax
    jne bad
    sub $0x45f3,%di
    loop 1b
    call idle
    mov $begin,%si
1:  mov %cs:(%si),%al
    inc %si
    test %al,%al
    jz stress
    out %al,$0xe9
    jmp 1b

/* 连读 4096 个扇区. 头一个扇区保留上面的逆序数据, 其余应全是零. */
stress:
    mov $256,%bp
2:  mov $0x2010,%ax
    call command
    mov $16,%bx
    mov $0x4000,%di
1:  call wait_data
    mov $256,%cx
    rep insw
    dec %bx
    jnz 1b
    cmp $0x6000,%di
    jne bad
    mov $0x4000,%si
    mov $256,%cx
    mov $(0x4158+255*0x45f3)&65535,%di
1:  lodsw
    cmp %di,%ax
    jne bad
    sub $0x45f3,%di
    loop 1b
    mov $3840,%cx
    mov %si,%di
    xor %ax,%ax
    repe scasw
    jne bad
    dec %bp
    jnz 2b
    call idle
    xor %ax,%ax
    mov %ax,%ds
    lgdt gdtr
    lidt idtr
    mov %cr0,%eax
    or $1,%al
    mov %eax,%cr0
    ljmpl $8,$paged

positions: .word 0,2,0x5231,0xaffc,0x2f00,0xff00,0xfff4,0x3600
endpos:
.align 8
gdt: .quad 0,0x00cf9a000000ffff,0x00cf92000000ffff,0x00cf92010000ffff
gdtr: .word gdtr-gdt-1
.long gdt
idt: .fill 14,8
.word page_fault,8,0x8e00,0
idtr: .word idtr-idt-1
.long idt

/* 两次都让 REP 在一半时触发 #PF. 写盘时第二页缺页, 读盘时第二页只读.
 * 看异常发生的位置和次数, 补上页表后直接返回, 最后一个字也得对. */
.code32
paged:
    mov $16,%eax
    mov %ax,%ds
    mov %ax,%ss
    mov %ax,%es
    mov $0x7000,%esp
    mov $24,%eax
    mov %ax,%fs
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
    movl $0,0x2044
    mov $0x10f00,%edi
    mov $256,%ecx
    mov $0x2734,%eax
1:  stosw
    add $0x5189,%ax
    loop 1b
    movl $0x02345678,0x21000
    mov $0x1000,%eax
    mov %eax,%cr3
    mov %cr0,%eax
    or $0x80010000,%eax
    mov %eax,%cr0
    xor %ebp,%ebp
    mov $0x30,%ah
    call issue
    mov $0xf00,%esi
    mov $256,%ecx
    fs rep outsw
    cmp $0x1100,%esi
    jne fail32
    cmp $1,%ebp
    jne fail32
    call busy
    mov $0x10f00,%edi
    mov $128,%ecx
    xor %eax,%eax
    rep stosw
    movl $0x21001,0x2044
    invlpg 0x11000
    mov $0x20,%ah
    call issue
    mov $0x10f00,%edi
    mov $256,%ecx
    rep insw
    cmp $0x11100,%edi
    jne fail32
    cmp $2,%ebp
    jne fail32
    call busy
    test $9,%al
    jnz fail32
    mov $0x10f00,%esi
    mov $256,%ecx
    mov $0x2734,%di
1:  lodsw
    cmp %di,%ax
    jne fail32
    add $0x5189,%di
    loop 1b
    mov $good,%esi
    mov $0x10,%bl
    jmp result32
page_fault:
    pop %eax
    mov %cr2,%edx
    cmp $0x11000,%edx
    jne fail32
    mov $0x1f0,%edx
    cmp $128,%ecx
    jne fail32
    inc %ebp
    cmp $1,%ebp
    jne 1f
    test %eax,%eax
    jnz fail32
    cmp $0x1000,%esi
    jne fail32
    movl $0x11001,0x2044
    jmp 2f
1:  cmp $2,%ebp
    jne fail32
    cmp $3,%eax
    jne fail32
    cmp $0x11000,%edi
    jne fail32
    cmpl $0x02345678,0x11000
    jne fail32
    movl $0x21003,0x2044
2:  invlpg 0x11000
    iret
busy:
    mov $0x1f7,%dx
1:  in %dx,%al
    test $0x80,%al
    jnz 1b
    ret
issue:
    mov $0x1f2,%dx
    mov $1,%al
    out %al,%dx
    inc %dx
    mov $4,%al
    out %al,%dx
    inc %dx
    xor %al,%al
    out %al,%dx
    inc %dx
    out %al,%dx
    mov $0x1f7,%dx
    mov %ah,%al
    out %al,%dx
1:  call busy
    test $0x21,%al
    jnz fail32
    test $8,%al
    jz 1b
    mov $0x1f0,%dx
    ret
fail32:
    mov $error,%esi
    mov $0x11,%bl
result32:
    lodsb
    test %al,%al
    jz 1f
    out %al,$0xe9
    jmp result32
1:  mov %bl,%al
    out %al,$0xf4
    hlt
.org 2048
