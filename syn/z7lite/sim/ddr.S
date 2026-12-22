/* 不用栈, 也不要 BIOS 和显存洞. 先检查 1 MiB 以上, 再把自己挪过去查低端. */
.code16
.text
start:
    cli
    cld
    lgdt %cs:gdtr
    mov %cr0,%eax
    or $1,%eax
    mov %eax,%cr0
    ljmpl $8,$0xf0000+high
.balign 8
gdt:
    .quad 0,0x00cf9b000000ffff,0x00cf93000000ffff
gdtr:
    .word gdtr-gdt-1
    .long 0xf0000+gdt

.code32
.macro pattern
    imul $0x9e3779b9,%edi,%eax
    ror $13,%eax
    xor %edi,%eax
    xor $0x7a37a55a,%eax
.endm
.macro fill_check phase
    mov %ebx,%edi
1:  pattern
    mov %eax,(%edi)
    add $4,%edi
    cmp %edx,%edi
    jb 1b
    mov $(\phase-1),%eax
    outl %eax,$0xe9
2:  sub $4,%edi
    pattern
    cmp (%edi),%eax
    jne 3f
    cmp %ebx,%edi
    ja 2b
    mov $\phase,%eax
    outl %eax,$0xe9
    jmp 4f
3:  mov %edi,%eax
    outl %eax,$0xea
    hlt
4:
.endm
high:
    mov $16,%ax
    mov %ax,%ds
    mov %ax,%es
    mov %ax,%ss
    inl $0xe8,%eax
    mov %eax,%edx
    mov $0x100000,%ebx
    fill_check 2
    /* 等 ARM 核对完高端内存才放行, 不然拷贝下面这段代码会改掉刚写的字. */
    inl $0xe8,%eax
    mov $0xf0000+low,%esi
    mov $0x100000,%edi
    mov $(end-low)/4,%ecx
    rep movsl
    ljmp $8,$0x100000
.balign 16
low:
    xor %ebx,%ebx
    mov $0x100000,%edx
    fill_check 4
    /* 第四轮通过后, 看 ARM 是否还要测 8 MiB 线性显存. */
    inl $0xe8,%eax
    test %eax,%eax
    jz 5f
    mov $0xe0000000,%ebx
    lea (%ebx,%eax),%edx
    fill_check 6
5:  hlt
.balign 4
end:
.org 0xfff0
.code16
    ljmp $0xf000,$start
.org 0x10000
