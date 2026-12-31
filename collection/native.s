    .syntax unified
    .thumb
    .global enter_game
    .thumb_func
enter_game:
    ldr r1, =0x04000208
    movs r2, #0
    strh r2, [r1]
    ldr r1, =0x03007e00
    mov sp, r1
    bl opening
    ldr r0, =0x080000c0
    bx r0
    .ltorg
    .balign 4
    .global pictures
pictures:
    .incbin "build/native/assets.bin"
