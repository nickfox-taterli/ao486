/* FreeDOS 下运行 Z7BENCH.COM. 计时走 ARM 单调时钟, 不用客机的 BIOS 滴答. */
.code16
.text
.global _start
_start:
    push %cs
    pop %ds
    mov $title,%dx
    call puts
    xorl %eax,%eax
    cpuid
    cmpl $0x696e6547,%ebx
    jne failed
    cmpl $0x41656e75,%edx
    jne failed
    cmpl $0x3638344f,%ecx
    jne failed
    mov $0x4860,%dx
    inl %dx,%eax
    cmpl $0x3031375a,%eax
    jne failed
    mov $cpu,%dx
    call puts

    /* 全在寄存器里跑, 最后一个数是主机独立算过的. */
    mov $alu,%dx
    call puts
    call start_ms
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

    /* 反复把 8 KiB 写满, 每轮换种子, 倒着逐字读回来. */
    mov $ram,%dx
    call puts
    call start_ms
    mov $32,%bp
    movl $0x486a55aa,%ebx
2:  mov $buffer,%si
    movl %ebx,%eax
    mov $2048,%cx
3:  movl %eax,(%si)
    addl $0x9e3779b9,%eax
    add $4,%si
    loop 3b
    mov $2048,%cx
4:  sub $4,%si
    subl $0x9e3779b9,%eax
    cmpl (%si),%eax
    jne failed
    loop 4b
    incl %ebx
    dec %bp
    jnz 2b
    call elapsed

    /* OUT 的值交给 ARM 变换, 再用 IN 核对. 计数也要正好差 1024. */
    mov $ports,%dx
    call puts
    call start_ms
    mov $0x486c,%dx
    inl %dx,%eax
    movl %eax,%esi
    mov $0x4864,%dx
    movl $0xe2340506,%ebx
    mov $1024,%cx
5:  movl %ebx,%eax
    outl %eax,%dx
    roll $7,%ebx
    addl $0x01048610,%ebx
    inl %dx,%eax
    cmpl %ebx,%eax
    jne failed
    addl $0x12345,%ebx
    loop 5b
    mov $0x486c,%dx
    inl %dx,%eax
    subl %esi,%eax
    cmpl $1024,%eax
    jne failed
    call elapsed
    mov $passed,%dx
    call puts
    mov $0x4c00,%ax
    int $0x21
failed:
    mov $error,%dx
    call puts
    mov $0x4c01,%ax
    int $0x21
puts:
    mov $9,%ah
    int $0x21
    ret
start_ms:
    mov $0x4868,%dx
    inl %dx,%eax
    movl %eax,stamp
    ret
elapsed:
    mov $0x4868,%dx
    inl %dx,%eax
    subl stamp,%eax
    movl $10,%ecx
    mov $units,%di
6:  xorl %edx,%edx
    divl %ecx
    add $48,%dl
    dec %di
    mov %dl,(%di)
    testl %eax,%eax
    jnz 6b
    mov %di,%dx
    jmp puts

title:  .ascii "\r\nao486   /   Z7-Lite   /   XC7Z010\r\n$"
cpu:    .ascii "CPUID  GeniuneAO486    Timer  ARM monotonic\r\n\r\n$"
alu:    .ascii "  ALU      524288 iterations      $"
ram:    .ascii "  Memory   256 KiB write + read   $"
ports:  .ascii "  PL-PS    1024 I/O round trips   $"
passed: .ascii "\r\nZ7BENCH PASS\r\n$"
error:  .ascii "\r\nZ7BENCH FAIL\r\n$"
stamp:  .long 0
        .space 10
units:  .ascii " ms   PASS\r\n$"
        .balign 16
buffer:
