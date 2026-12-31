    .arm
    .global main
main:
    ldr r1, =test_limit
    mov r0, #0
    str r0, [r1]
    mov r8, #0x04000000
    mov r0, #256
    strh r0, [r8, #0x20]
    strh r0, [r8, #0x26]
    mov r6, #0                  @ selection
    mov r7, #0                  @ details
    bl start_audio
    ldr r3, =splash
    mov lr, pc
    bx r3
    ldr r9, =1023
draw:
    mov r0, #128
    strh r0, [r8]
    add r0, r6, r7, lsl #1
    cmp r7, #2
    moveq r0, #4
    cmp r7, #3
    addeq r0, r6, #5
    ldr r1, =76800
    ldr r2, =screens
    mla r3, r1, r0, r2
    mov r4, #0x06000000
copy:
    ldr r5, [r3], #4
    str r5, [r4], #4
    subs r1, r1, #4
    bne copy
    ldr r0, =0x403
    strh r0, [r8]
    cmp r7, #2
    beq controls
    cmp r7, #3
    beq launch
    cmp r7, #1
    bne keys
    ldr r3, =draw_report
    mov lr, pc
    bx r3
keys:
    cmp r7, #0
    bne scan
    add r2, r8, #0x100
    ldrh r0, [r2, #8]
    cmp r0, #14
    blhs start_audio
scan:
    ldr r0, [r8, #0x130]
    mvn r0, r0
    bic r1, r0, r9
    mov r9, r0
    cmp r7, #0
    bne details
    tst r1, #4
    movne r7, #2
    bne draw
    tst r1, #0xf0
    beq check_launch
    mov r0, r6
    ldr r3, =swap
    mov lr, pc
    bx r3
    eor r6, r6, #1
    b keys
check_launch:
    tst r1, #9
    beq keys
    ldr r3, =fade
    mov lr, pc
    bx r3
    mov r7, #3
    b draw
launch:
    bl stop_audio
    mov r0, r6
    ldr r3, =probe
    mov lr, pc
    bx r3
    mov r7, r0
    cmp r7, #0
    bleq start_audio
    ldr r9, =1023
    b draw
controls:
    bl stop_audio
    ldr r3, =test_controls
    mov lr, pc
    bx r3
    bl start_audio
    mov r9, #0x400
    sub r9, r9, #1
    mov r7, #0
    b draw
details:
    tst r1, #2
    movne r7, #0
    beq keys
    bl start_audio
    b draw
start_audio:
    ldr r3, =menu_audio
    bx r3
stop_audio:
    ldr r3, =silence
    bx r3
    .ltorg
screens:
    .incbin "build/screens.bin"
    .global motion
motion:
    .incbin "build/motion.bin"
    .global menu_pcm
menu_pcm:
    .incbin "build/menu.pcm"
    .global images
images:
    .incbin "build/collection/ebbr/rebuilt.sfc"
    .incbin "build/collection/ebgsb/rebuilt.sfc"
    .global checkpoints
checkpoints:
    @ Per-game state captured by checkpoint.py from this exact linked program.
    .space 2 * (4 + 0x40000 + 0x7500 + 0x4000)
