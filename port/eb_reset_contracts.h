#ifndef EB_RESET_CONTRACTS_H
#define EB_RESET_CONTRACTS_H

#include "flag_contracts.h"

/* Both patches, cold reset path only. Not a contract for other callers. */
// SRC: $00:8141 | ENTRY M=8 X=8 | DBR=$00 PBR=$00
static const snes_flag_contract_t eb_reset_vector = {0x008141, 8, 8, 0, 0};

// SRC: $C0:8000 | ENTRY M=8 X=8 | DBR=$00 PBR=$C0
static const snes_flag_contract_t eb_reset_init = {0xc08000, 8, 8, 0, 0xc0};

// SRC: $C0:8B19 | ENTRY M=16 X=16 | DBR=$7E PBR=$C0
static const snes_flag_contract_t eb_reset_first_call = {0xc08b19, 16, 16, 0x7e, 0xc0};

// SRC: $C0:88B1 | ENTRY M=16 X=16 | DBR=$7E PBR=$C0
static const snes_flag_contract_t eb_reset_nested_call = {0xc088b1, 16, 16, 0x7e, 0xc0};

// SRC: $C0:8B8E | ENTRY M=16 X=16 | DBR=$7E PBR=$C0
static const snes_flag_contract_t eb_reset_queues = {0xc08b8e, 16, 16, 0x7e, 0xc0};

// SRC: $C0:B99A | ENTRY M=16 X=16 | DBR=$7E PBR=$C0
static const snes_flag_contract_t eb_reset_continue = {0xc0b99a, 16, 16, 0x7e, 0xc0};

// SRC: $EF:0B9E | ENTRY M=16 X=16 | DBR=$7E PBR=$EF
static const snes_flag_contract_t eb_reset_bank_ef = {0xef0b9e, 16, 16, 0x7e, 0xef};

// SRC: $C0:8F15 | ENTRY M=8 X=16 | DBR=$7E PBR=$C0
static const snes_flag_contract_t eb_reset_save_fill = {0xc08f15, 8, 16, 0x7e, 0xc0};

// SRC: $EF:0683 | ENTRY M=16 X=16 | DBR=$7E PBR=$EF
static const snes_flag_contract_t eb_reset_save_scan = {0xef0683, 16, 16, 0x7e, 0xef};

// SRC: $EF:0630 | ENTRY M=16 X=16 | DBR=$7E PBR=$EF
static const snes_flag_contract_t eb_save_record_check = {0xef0630, 16, 16, 0x7e, 0xef};

// SRC: $C0:9032 | ENTRY M=16 X=16 | DBR=$7E PBR=$C0
static const snes_flag_contract_t eb_save_stride_product = {0xc09032, 16, 16, 0x7e, 0xc0};

// SRC: $C0:8F2F | ENTRY M=16 X=16 | DBR=$7E PBR=$C0
static const snes_flag_contract_t eb_save_header_compare = {0xc08f2f, 16, 16, 0x7e, 0xc0};

// SRC: $EF:0825 | ENTRY M=16 X=16 | DBR=$7E PBR=$EF
static const snes_flag_contract_t eb_save_slot_pair = {0xef0825, 16, 16, 0x7e, 0xef};

// SRC: $EF:07C0 | ENTRY M=16 X=16 | DBR=$7E PBR=$EF
static const snes_flag_contract_t eb_record_integrity = {0xef07c0, 16, 16, 0x7e, 0xef};

// SRC: $EF:0734 | ENTRY M=16 X=16 | DBR=$7E PBR=$EF
static const snes_flag_contract_t eb_record_sum = {0xef0734, 16, 16, 0x7e, 0xef};

// SRC: $EF:077B | ENTRY M=16 X=16 | DBR=$7E PBR=$EF
static const snes_flag_contract_t eb_record_xor = {0xef077b, 16, 16, 0x7e, 0xef};

// SRC: $EF:05A9 | ENTRY M=16 X=16 | DBR=$7E PBR=$EF
static const snes_flag_contract_t eb_save_blank_record = {0xef05a9, 16, 16, 0x7e, 0xef};

// SRC: $C0:8F22 | ENTRY M=16 X=16 | DBR=$7E PBR=$C0
static const snes_flag_contract_t eb_save_prefix_length = {0xc08f22, 16, 16, 0x7e, 0xc0};

// SRC: $C0:8EED | ENTRY M=16 X=16 | DBR=$7E PBR=$C0
static const snes_flag_contract_t eb_save_copy_bytes = {0xc08eed, 16, 16, 0x7e, 0xc0};

// SRC: $EF:06A2 | ENTRY M=16 X=16 | DBR=$7E PBR=$EF
static const snes_flag_contract_t eb_save_copy_record = {0xef06a2, 16, 16, 0x7e, 0xef};

/* File selection after the title screen, not part of the reset call chain. */
// SRC: $C1:ED5B | ENTRY M=16 X=16 | DBR=$7E PBR=$C1
static const snes_flag_contract_t eb_file_menu = {0xc1ed5b, 16, 16, 0x7e, 0xc1};

// SRC: $EF:0A68 | ENTRY M=16 X=16 | DBR=$7E PBR=$EF
static const snes_flag_contract_t eb_load_slot = {0xef0a68, 16, 16, 0x7e, 0xef};

// SRC: $EF:0C15 | ENTRY M=16 X=16 | DBR=$7E PBR=$EF
static const snes_flag_contract_t eb_file_copy = {0xef0c15, 16, 16, 0x7e, 0xef};

// SRC: $EF:0BFA | ENTRY M=16 X=16 | DBR=$7E PBR=$EF
static const snes_flag_contract_t eb_file_erase = {0xef0bfa, 16, 16, 0x7e, 0xef};

// SRC: $C1:F07E | ENTRY M=16 X=16 | DBR=$7E PBR=$C1
static const snes_flag_contract_t eb_file_actions = {0xc1f07e, 16, 16, 0x7e, 0xc1};

// SRC: $C1:F14F | ENTRY M=16 X=16 | DBR=$7E PBR=$C1
static const snes_flag_contract_t eb_file_targets = {0xc1f14f, 16, 16, 0x7e, 0xc1};

// SRC: $C1:F2A8 | ENTRY M=16 X=16 | DBR=$7E PBR=$C1
static const snes_flag_contract_t eb_file_confirm = {0xc1f2a8, 16, 16, 0x7e, 0xc1};

// SRC: $C1:F805 | ENTRY M=8 X=16 | DBR=$7E PBR=$C1
static const snes_flag_contract_t eb_file_loop = {0xc1f805, 8, 16, 0x7e, 0xc1};

// SRC: $C1:F497 | ENTRY M=16 X=16 | DBR=$7E PBR=$C1
static const snes_flag_contract_t eb_choose_speed = {0xc1f497, 16, 16, 0x7e, 0xc1};

// SRC: $C1:F616 | ENTRY M=16 X=16 | DBR=$7E PBR=$C1
static const snes_flag_contract_t eb_choose_sound = {0xc1f616, 16, 16, 0x7e, 0xc1};

// SRC: $C1:F6E3 | ENTRY M=16 X=16 | DBR=$7E PBR=$C1
static const snes_flag_contract_t eb_choose_window = {0xc1f6e3, 16, 16, 0x7e, 0xc1};

// SRC: $EF:0A4D | ENTRY M=16 X=16 | DBR=$7E PBR=$EF
static const snes_flag_contract_t eb_save_pair = {0xef0a4d, 16, 16, 0x7e, 0xef};

// SRC: $EF:088F | ENTRY M=16 X=16 | DBR=$7E PBR=$EF
static const snes_flag_contract_t eb_save_block = {0xef088f, 16, 16, 0x7e, 0xef};

// SRC: $C1:EC04 | ENTRY M=16 X=16 | DBR=$7E PBR=$C1
static const snes_flag_contract_t eb_name_page = {0xc1ec04, 16, 16, 0x7e, 0xc1};

// SRC: $C1:E57F | ENTRY M=16 X=16 | DBR=$7E PBR=$C1
static const snes_flag_contract_t eb_name_edit = {0xc1e57f, 16, 16, 0x7e, 0xc1};

// SRC: $C1:E4BE | ENTRY M=16 X=16 | DBR=$7E PBR=$C1
static const snes_flag_contract_t eb_name_suggestion = {0xc1e4be, 16, 16, 0x7e, 0xc1};

// SRC: $C1:FAC0 | ENTRY M=16 X=16 | DBR=$7E PBR=$C1
static const snes_flag_contract_t eb_name_review = {0xc1fac0, 16, 16, 0x7e, 0xc1};

// SRC: $C1:FD0E | ENTRY M=16 X=16 | DBR=$7E PBR=$C1
static const snes_flag_contract_t eb_new_member = {0xc1fd0e, 16, 16, 0x7e, 0xc1};

// SRC: $C1:D8D0 | ENTRY M=16 X=16 | DBR=$7E PBR=$C1
static const snes_flag_contract_t eb_member_stats = {0xc1d8d0, 16, 16, 0x7e, 0xc1};

// SRC: $C1:D9E9 | ENTRY M=16 X=16 | DBR=$7E PBR=$C1
static const snes_flag_contract_t eb_member_experience = {0xc1d9e9, 16, 16, 0x7e, 0xc1};

// SRC: $C1:D109 | ENTRY M=16 X=16 | DBR=$7E PBR=$C1
static const snes_flag_contract_t eb_silent_level = {0xc1d109, 16, 16, 0x7e, 0xc1};

// SRC: $C1:D08B | ENTRY M=16 X=16 | DBR=$7E PBR=$C1
static const snes_flag_contract_t eb_stat_growth = {0xc1d08b, 16, 16, 0x7e, 0xc1};

// SRC: $C4:5F7B | ENTRY M=16 X=16 | DBR=$7E PBR=$C4
static const snes_flag_contract_t eb_growth_roll = {0xc45f7b, 16, 16, 0x7e, 0xc4};

// SRC: $C0:8E9A | ENTRY M=16 X=16 | DBR=$7E PBR=$C0
static const snes_flag_contract_t eb_random_byte = {0xc08e9a, 16, 16, 0x7e, 0xc0};

// SRC: $C1:FDF6 | ENTRY M=16 X=16 | DBR=$7E PBR=$C1
static const snes_flag_contract_t eb_new_world = {0xc1fdf6, 16, 16, 0x7e, 0xc1};

// SRC: $C0:B65F | ENTRY M=16 X=16 | DBR=$7E PBR=$C0
static const snes_flag_contract_t eb_initial_position = {0xc0b65f, 16, 16, 0x7e, 0xc0};

// SRC: $C0:64D4 | ENTRY M=16 X=16 | DBR=$7E PBR=$C0
static const snes_flag_contract_t eb_party_ready = {0xc064d4, 16, 16, 0x7e, 0xc0};

// SRC: $C4:6881 | ENTRY M=16 X=16 | DBR=$7E PBR=$C4
static const snes_flag_contract_t eb_intro_schedule = {0xc46881, 16, 16, 0x7e, 0xc4};

// SRC: $C4:6594 | ENTRY M=16 X=16 | DBR=$7E PBR=$C4
static const snes_flag_contract_t eb_intro_lock = {0xc46594, 16, 16, 0x7e, 0xc4};

// SRC: $C0:64E3 | ENTRY M=16 X=16 | DBR=$7E PBR=$C0
static const snes_flag_contract_t eb_event_enqueue = {0xc064e3, 16, 16, 0x7e, 0xc0};

// SRC: $C2:165E | ENTRY M=16 X=16 | DBR=$7E PBR=$C2
static const snes_flag_contract_t eb_intro_flag = {0xc2165e, 16, 16, 0x7e, 0xc2};

// SRC: $C1:FEC9 | ENTRY M=16 X=16 | DBR=$7E PBR=$C1
static const snes_flag_contract_t eb_intro_speed = {0xc1fec9, 16, 16, 0x7e, 0xc1};

#endif
