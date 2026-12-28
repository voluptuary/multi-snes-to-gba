#ifndef SNES_GBA_FLAG_CONTRACTS_H
#define SNES_GBA_FLAG_CONTRACTS_H

#include <stdint.h>

/* Record per-routine 65816 entry state before lifting:
 * // SRC: $BB:AAAA | ENTRY M=8|16 X=8|16 | DBR=$BB PBR=$BB
 */
typedef struct {
    uint32_t snes_addr;
    uint8_t m_bits;
    uint8_t x_bits;
    uint8_t dbr;
    uint8_t pbr;
} snes_flag_contract_t;

#endif
