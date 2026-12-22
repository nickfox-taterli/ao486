/* 直接从压缩 IDE 引导. 一次命令跨过 1 GiB, 再试 4 GiB 前最后一个扇区. */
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
    movw %ax, %es
    cld
    movw $hello, %si
    call puts

    /* 再开机时只读. 用最后一扇区的标记区分首次和复用. */
    movl $0x7fffff, %ebx
    call read
    movw $again, %bp
    cmpw $0x7777, 0x8000
    je check
    cmpw $0, 0x8000
    jne fail
    movw $fresh, %bp

    movl $0x1fffff, %ebx
    movw $0x3002, %ax
    call command
    movw $0x1111, %ax
    call send
    movw $0x2222, %ax
    call send
    movl $9, %ebx
    movw $0x9999, %ax
    call write
    movl $33, %ebx
    movw $0x3333, %ax
    call write
    movl $0x7fffff, %ebx
    movw $0x7777, %ax
    call write

check:
    movl $0x1fffff, %ebx
    movw $0x1111, %ax
    call compare
    incl %ebx
    movw $0x2222, %ax
    call compare
    movl $9, %ebx
    movw $0x9999, %ax
    call compare
    /* 9 和 17 属于原来共享同一块数据的两页. */
    movl $17, %ebx
    call read
    cmpw $0x1717, 0x8000
    jne fail
    movl $32, %ebx
    movw $0x4b4b, %ax
    call compare
    incl %ebx
    movw $0x3333, %ax
    call compare
    movl $0x7fffff, %ebx
    movw $0x7777, %ax
    call compare
    movw %bp, %si
    call puts
halt:
    hlt
    jmp halt

fail:
    movw $error, %si
    call puts
    jmp halt

compare:
    pushw %ax
    call read
    popw %ax
    movw $0x8000, %di
    movw $256, %cx
    repe scasw
    jne fail
    ret

read:
    movw $0x2001, %ax
    call command
    call ready
    movw $0x8000, %di
    rep insw
    ret

write:
    pushw %ax
    movw $0x3001, %ax
    call command
    popw %ax
send:
    movw $0x8000, %di
    movw $256, %cx
    rep stosw
    call ready
    movw $0x8000, %si
    rep outsw
    ret

/* AL 是扇区数, AH 是命令, EBX 是 LBA. 先等上条命令结束. */
command:
    pushw %ax
    movw $0x1f7, %dx
wait_done:
    inb %dx, %al
    testb $0x80, %al
    jnz wait_done
    testb $1, %al
    jnz fail
    popw %ax
    movw $0x1f2, %dx
    outb %al, %dx
    incw %dx
    movb %bl, %al
    outb %al, %dx
    incw %dx
    movb %bh, %al
    outb %al, %dx
    incw %dx
    rorl $16, %ebx
    movb %bl, %al
    rorl $16, %ebx
    outb %al, %dx
    incw %dx
    movb $0xe0, %al
    outb %al, %dx
    incw %dx
    movb %ah, %al
    outb %al, %dx
    ret

ready:
    movw $0x1f7, %dx
wait_drq:
    inb %dx, %al
    testb $0x80, %al
    jnz wait_drq
    testb $1, %al
    jnz fail
    testb $8, %al
    jz wait_drq
    movw $0x1f0, %dx
    movw $256, %cx
    ret

puts:
    lodsb
    testb %al, %al
    jz done
    outb %al, $0xe9
    jmp puts
done:
    ret
hello: .asciz "PACK4 "
fresh: .asciz "WRITE PASS"
again: .asciz "REUSE PASS"
error: .asciz "FAIL"
.org 510
.word 0xaa55
