/* 读同一张测试盘, 每八个扇区切一次读宽度. 逐双字复算, 不依赖 BIOS 和操作系统. */
.code16
.text
start:
    cli
    cld
    xor %ax,%ax
    mov %ax,%ds
    mov %ax,%es
    mov %ax,%ss
    mov $0x9000,%sp
    in $0xe8,%ax
    mov %ax,%bp
    mov $0x1f6,%dx
    mov $0xe0,%al
    out %al,%dx
    mov $0x13579bdf,%ebx
    xor %si,%si
group:
    mov $0x1f2,%dx
    mov $8,%al
    out %al,%dx
    inc %dx
    mov %si,%ax
    out %al,%dx
    inc %dx
    mov %ah,%al
    out %al,%dx
    inc %dx
    xor %al,%al
    out %al,%dx
    mov $0x1f7,%dx
    mov $0x20,%al
    out %al,%dx
    in %dx,%al
    cmp $0x58,%al
    jne failed
    mov $0x1f0,%dx
    mov $0x4000,%di
    test $8,%si
    jnz wide
    mov $2048,%cx
    rep insw
    jmp check
wide:
    mov $1024,%cx
    rep insl
check:
    mov $0x1f7,%dx
    in %dx,%al
    cmp $0x50,%al
    jne failed
    mov $0x4000,%di
    mov $1024,%cx
1:  cmp %ebx,(%di)
    jne failed
    add $0x9e3779b9,%ebx
    add $4,%di
    loop 1b
    add $8,%si
    cmp %bp,%si
    jb group
    mov $0x4861de,%eax
    out %eax,$0xf4
    hlt
failed:
    mov $0xbad1de,%eax
    out %eax,$0xf4
    hlt
.org 0xfff0
    ljmp $0xf000,$0
.org 0x10000
