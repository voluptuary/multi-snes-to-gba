# Native port, game code and console runtime as a shared library (docs/ports.md).
# Run from the repository root through `make port` / `make port-check`.
REGION ?= usa
CC     ?= gcc
PYTHON ?= python3
CFLAGS ?= -O1
GEN    := ../build/port/$(REGION)
OBJ    := $(GEN)/obj
SRC    := $(wildcard $(GEN)/*.c)
CORE   := $(wildcard core/*.c)
GAME   := $(wildcard game/*.c)
OBJS   := $(patsubst $(GEN)/%.c,$(OBJ)/%.o,$(SRC)) $(patsubst core/%.c,$(OBJ)/core_%.o,$(CORE)) \
          $(patsubst game/%.c,$(OBJ)/game_%.o,$(GAME))

$(GEN)/libsmas.so: $(OBJS)
	$(CC) -shared -o $@ $^

EB_HAL := eb_reset_state.c eb_save.c eb_file_menu.c eb_party.c eb_intro.c eb_sprite.c
EB_FIELD := -DEB_COMPILED_FIELD -I../build/native
.PHONY: contracts reset-check reset-thumb-check menu-check menu-probe menu-probe-check
contracts:
	$(PYTHON) ../tools/port/contracts.py

# Host reference trace only. No SRAM file is loaded or saved.
menu-check: reset-check
	cd .. && $(PYTHON) -m tools.port.check_file_menu

# Test-only standalone image with synthetic save fixtures.
menu-probe: contracts
	cd .. && $(PYTHON) -m tools.port.menu_probe

.PHONY: menu-cart launcher-art launcher-art-check field-check
field-check: contracts
	cd .. && $(PYTHON) -m tools.port.menu_probe --both
	cd .. && $(PYTHON) -m tools.port.check_field

launcher-art:
	cd .. && $(PYTHON) -m tools.port.launcher_art

menu-cart: contracts
	cd .. && $(PYTHON) -m tools.port.menu_probe --cart

launcher-art-check: menu-cart
	$(MAKE) -C .. build/test.so
	cd .. && $(PYTHON) -m tools.port.check_launcher_art

menu-probe-check: menu-probe
	$(MAKE) -C .. build/test.so
	cd .. && $(PYTHON) -m tools.port.check_menu_probe

# Host evidence only; no legacy core or cartridge generation.
reset-check: contracts
	@mkdir -p ../build
	cd .. && $(PYTHON) -m tools.port.compile_field
	$(CC) -std=c11 -Wall -Wextra -Werror -shared -fPIC $(EB_FIELD) $(EB_HAL) -o ../build/eb-reset-test.so
	cd .. && $(PYTHON) -m tools.port.check_reset_state

# Standalone development ELF. No startup code, legacy core or real SRAM.
reset-thumb-check: reset-check
	arm-none-eabi-gcc -mcpu=arm7tdmi -mthumb -Os -std=c11 -Wall -Wextra -Werror \
		-ffreestanding -nostdlib -fno-jump-tables -Wl,-Ttext=0x08000000,-e,eb_reset_prepare \
		$(EB_FIELD) $(EB_HAL) -lgcc -o ../build/eb-reset.elf
	arm-none-eabi-objcopy -O binary ../build/eb-reset.elf ../build/eb-reset.bin
	cd .. && $(PYTHON) -m tools.port.check_reset_thumb

$(OBJ)/%.o: $(GEN)/%.c core/cpu.h core/gen.h | $(OBJ)
	$(CC) $(CFLAGS) -std=gnu11 -fPIC -w -Icore -c -o $@ $<

$(OBJ)/core_%.o: core/%.c core/cpu.h core/gen.h core/snes.h core/shake.h | $(OBJ)
	$(CC) -O2 -std=gnu11 -fPIC -Wall -Wextra -Icore -c -o $@ $<

$(OBJ)/game_%.o: game/%.c $(wildcard game/*.h) core/cpu.h core/gen.h $(GEN)/labels.h | $(OBJ)
	$(CC) -O2 -std=gnu11 -fPIC -Wall -Wextra -Icore -I$(GEN) -c -o $@ $<

$(OBJ):
	mkdir -p $@

# The playable program; needs SDL 2.
app: ../build/port/smas-$(REGION)

../build/port/smas-$(REGION): $(OBJS) $(OBJ)/desktop_main.o
	$(CC) -o $@ $^ $$(sdl2-config --libs)

$(OBJ)/desktop_main.o: desktop/main.c core/cpu.h core/snes.h | $(OBJ)
	$(CC) -O2 -std=gnu11 -Wall -Wextra -Icore $$(sdl2-config --cflags) $(if $(filter eur,$(REGION)),-DREGION_EUR) -c -o $@ $<
