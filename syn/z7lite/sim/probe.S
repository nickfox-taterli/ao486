/* 复位后不依赖 BIOS, 一路进保护模式, 故意让跨页写的后半截缺页. */
.code16
.text
start:
    cli
    cld
    xor %ax,%ax
    mov %ax,%ss
    mov $0x9000,%sp
    mov %ax,%ds
    mov %ax,%es
    mov $'R',%al
    out %al,$0xe9
    mov $0x5a,%al
    out %al,$0xe8
    in $0xe8,%al
    cmp $0xa5,%al
    jne fail16
    lgdt %cs:gdtr
    mov %cr0,%eax
    or $1,%eax
    mov %eax,%cr0
    ljmpl $8,$0xf0000+pm
fail16:
    mov $0xbad1,%eax
    out %eax,$0xf4
    hlt
.balign 8
gdt:
    .quad 0,0x00cf9b000000ffff,0x00cf93000000ffff
gdtr:
    .word gdtr-gdt-1
    .long 0xf0000+gdt
idt:
    .zero 14*8
    .word pf,8,0x8e00,0xf
    .zero 17*8
    .word irq,8,0x8e00,0xf
idtr:
    .word idtr-idt-1
    .long 0xf0000+idt
.code32
pm:
    mov $16,%ax
    mov %ax,%ds
    mov %ax,%es
    mov %ax,%ss
    mov $0x9000,%esp
    lidt 0xf0000+idtr
    mov $'P',%al
    out %al,$0xe9
    mov $0x2000,%edi
    mov $3,%eax
    mov $256,%ecx
1:  stos %eax,%es:(%edi)
    add $4096,%eax
    loop 1b
    movl $0,0x2010
    movl $0x2003,0x1000
    mov $0x1000,%eax
    mov %eax,%cr3
    mov %cr0,%eax
    or $0x80010000,%eax
    mov %eax,%cr0
    jmp 2f
2:  mov $'V',%al
    out %al,$0xe9
    movl $0x12345678,0x3ffe
    cmpl $0x12345678,0x3ffe
    jne fail
    cmpl $1,0x5000
    jne fail
    mov 0x2010,%eax
    and $0x60,%eax
    cmp $0x60,%eax
    jne fail
    mov $'M',%al
    out %al,$0xe9
    /* 两个虚拟页指向同一物理页. 先跑热循环, 再通过别名改掉立即数. */
    movl $0x6063,0x201c
    movl $0x6063,0x2018
    movl $0x123456b8,0x6000
    movw $0xc300,0x6004
    movl $0x76543210,0x6100
    mov $4096,%ecx
hot:
    mov $0x6000,%edx
    call *%edx
    cmp $0x123456,%eax
    jne fail
    cmpl $0x76543210,0x6100
    jne fail
    loop hot
    movb $0x78,0x7001
    call *%edx
    cmp $0x123478,%eax
    jne fail
    movl 0x6100,%eax
    movl $0x11223344,0x70fe
    cmpl $0x76541122,0x6100
    jne fail
    mov $'C',%al
    out %al,$0xe9
    /* 连写一整段, 再用另一页逐个偏移改几个字节. 跨双字和跨行时也不能踩到左右邻居. */
    mov $0x6400,%edi
    mov $0x69696969,%eax
    mov $256,%ecx
    rep stosl
    mov $0x7420,%edi
3:  movl $0x24578016,(%edi)
    cmpl $0x24578016,-0x1000(%edi)
    jne fail
    movw $0x1532,-0x1000(%edi)
    cmpl $0x24571532,(%edi)
    jne fail
    cmpb $0x69,-1(%edi)
    jne fail
    cmpb $0x69,4(%edi)
    jne fail
    movl %eax,(%edi)
    inc %edi
    cmp $0x7430,%edi
    jb 3b
    mov $0x7400,%edi
    mov $256,%ecx
    repe scasl
    jne fail
    /* IF 关着时先挂起一个 IRQ0, 随后给 8259 换基址. 旧的 08h 不能闯进来. */
    mov $0x28,%al
    out %al,$0xe8
    mov $0x11,%al
    out %al,$0x20
    mov $0x20,%al
    out %al,$0x21
    mov $4,%al
    out %al,$0x21
    mov $1,%al
    out %al,$0x21
    mov $0xfe,%al
    out %al,$0x21
    mov $0x20,%al
    out %al,$0xe8
    sti
    hlt
    cli
    cmpl $1,0x5004
    jne fail
    mov $0xa048600d,%eax
    out %eax,$0xf4
    hlt
pf:
    mov %cr2,%eax
    cmp $0x4000,%eax
    jne fail
    cmpl $2,(%esp)
    jne fail
    cmpw $0,0x3ffe
    jne fail
    incl 0x5000
    movl $0x4003,0x2010
    invlpg 0x4000
    mov $'F',%al
    out %al,$0xe9
    add $4,%esp
    iret
irq:
    incl 0x5004
    mov $'I',%al
    out %al,$0xe9
    iret
fail:
    mov $0xbad2,%eax
    out %eax,$0xf4
    hlt
.org 0xfff0
.code16
    ljmp $0xf000,$0
.org 0x10000
