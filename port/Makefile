# Native EarthBound HAL and development cartridge checks.
CC     ?= gcc
PYTHON ?= python3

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
