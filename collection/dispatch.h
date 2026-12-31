#include "cpu.h"
typedef struct { u32 addr; void (*run)(Cpu *); } Block;
typedef struct { const Block *blocks; unsigned count; } Map;
extern const Map games[2];
void interpret(Cpu *);
