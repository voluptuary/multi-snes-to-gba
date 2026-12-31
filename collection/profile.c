/* Sampling once per frame is cheaper than instruction tracing over whole scenes. */
#include "../port/gba/emulate.c"

uint32_t sample_pc(void) {
    uint32_t pc;
    core->readRegister(core, "pc", &pc);
    return pc;
}
