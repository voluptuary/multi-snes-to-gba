# The EarthBound Collection. No ROMs are needed for the default target.
PYTHON ?= python3
ASAR   ?= tools/bin/asar
.DEFAULT_GOAL := baseline
.PHONY: all baseline check progress clean emu
all: baseline
check: collection-check

baseline:
	@echo "ROM-free host baseline (no cartridge or ROM verification)"
	$(MAKE) -C port contracts
	@mkdir -p build
	$(CC) -std=c11 -Wall -Wextra -Werror -shared -fPIC -Wl,-z,defs \
		-Wl,--require-defined=eb_reset_prepare,--require-defined=eb_save_startup \
		-Wl,--require-defined=eb_menu_open,--require-defined=eb_menu_keys \
		-Wl,--require-defined=eb_sprite_mode_decode,--require-defined=eb_sprite_native_configure \
		-Wl,--require-defined=eb_sprite_oam_record \
		port/eb_reset_state.c port/eb_save.c port/eb_file_menu.c port/eb_party.c port/eb_intro.c port/eb_sprite.c \
		-o build/eb-hal-baseline.so
	$(CC) -std=c11 -Wall -Wextra -Werror -Iport tools/port/hal_smoke.c \
		-Lbuild -l:eb-hal-baseline.so -Wl,-rpath,'$$ORIGIN' -o build/hal-smoke
	./build/hal-smoke
	$(CC) -std=gnu11 -Wall -Wextra -include port/flag_contracts.h -r port/core/*.c -o build/baseline.o
	$(CC) -std=gnu11 -DPORT_GBA -DPORT_NO_DSP -DCOLLECTION_CART -fsyntax-only port/core/spc700.c port/gba/cart.c
	$(PYTHON) -m py_compile tools/port/gen.py

.PHONY: collection-rom collection-source collection-check collection-patch-check collection-prototype collection-prototype-check collection-recompile
ifneq ($(wildcard build/usr/include/mgba/core/core.h),)
MGBA_FLAGS := -Ibuild/usr/include -Lbuild/usr/lib/$(shell $(CC) -dumpmachine)
endif
build/test.so: port/gba/emulate.c
	mkdir -p build
	$(CC) -shared -fPIC $(MGBA_FLAGS) $< -lmgba -o $@

collection-source: $(ASAR)
	$(PYTHON) -m tools.port.collection_source --asar "$(ASAR)"

collection-rom: collection-source
	$(MAKE) -C port menu-cart

collection-recompile: collection-source
	$(PYTHON) -m tools.port.recompile

# Compile one decompilation. Only the development cartridge backend also
# needs the verified companion image, native HAL and converted assets.
.PHONY: snes-native snes-to-gba
snes-to-gba: build/test.so
snes-native snes-to-gba: $(ASAR)
	$(PYTHON) -m tools.port.snes_to_gba $(if $(ROM),--rom "$(ROM)") $(if $(ASM),--asm "$(ASM)") \
		$(if $(SHA256),--sha256 $(SHA256)) $(foreach addr,$(REQUIRE),--require $(addr)) \
		$(if $(filter snes-to-gba,$@),--collection-dev)

# A failed prerequisite must not leave a previous development pass in place.
.PHONY: collection-check-start collection-dev-patch
collection-check-start:
	rm -f build/native/collection-check.json build/native/collection-dev.bps

collection-check: collection-check-start collection-recompile collection-audio-check build/test.so baseline
	$(PYTHON) -m unittest tools.port.check_hirom
	$(PYTHON) -m unittest discover -s tools/port -t . -p 'test_*.py'
	$(MAKE) -C port menu-check reset-thumb-check
	$(PYTHON) -m tools.port.menu_probe --both $(if $(filter 1,$(REFRESH)),--refresh)
	$(MAKE) -j3 check-sprite-source check-sprite-link check-field
	$(PYTHON) -m tools.port.check_save_replay
	$(PYTHON) -m tools.port.check_live
	$(PYTHON) -m tools.port.check_walk_video
	$(PYTHON) -m tools.port.check_menu_probe
	$(PYTHON) -m tools.port.collection_report

.PHONY: check-sprite-source check-sprite-link check-field
check-sprite-source:
	$(PYTHON) -m tools.port.check_sprite_source
check-sprite-link:
	$(PYTHON) -m tools.port.check_sprite_link
check-field:
	$(PYTHON) -m tools.port.check_field

.PHONY: collection-audio-check
collection-audio-check: build/test.so
	mkdir -p build/native
	arm-none-eabi-gcc -mcpu=arm7tdmi -mthumb -Os -Wall -Wextra -Werror -ffreestanding \
		-nostdlib -Iport/gba -Wl,-T,port/gba/gba.ld port/gba/crt0.s port/gba/eb_audio.c \
		tools/port/audio_probe.c -lgcc -o build/native/audio-probe.elf
	arm-none-eabi-objcopy -O binary build/native/audio-probe.elf build/native/audio-probe.bin
	$(PYTHON) -m tools.port.check_audio

# Require an actual clean source; a cache-only build cannot prove application.
collection-patch-check: collection-rom build/test.so
	$(PYTHON) -m unittest tools.port.test_collection_delta
	$(PYTHON) -m tools.port.collection_delta

collection-dev-patch: collection-check
	$(PYTHON) -m tools.port.collection_delta --save-dev

# Private flashcart test, not the finished cartridge or distribution BPS.
.PHONY: collection-hardware-test
collection-hardware-test: collection-check
	$(PYTHON) -m tools.port.hardware_test

collection-prototype: $(ASAR) build/test.so
	$(PYTHON) collection/capture.py
	$(PYTHON) -m collection.disasm
	$(PYTHON) -m collection.recompile
	$(PYTHON) collection/build.py
	$(PYTHON) collection/checkpoint.py

collection-prototype-check: collection-prototype
	$(PYTHON) -m unittest collection.test_hirom
	$(CC) -Iport/core -Icollection -DPORT_GBA collection/test_fallback.c build/collection/fallback.c -o build/test-fallback
	build/test-fallback
	$(PYTHON) collection/test_selector.py
	$(PYTHON) collection/test_boot.py

$(ASAR):
	sh tools/setup_asar.sh

progress:
	$(PYTHON) tools/progress.py

emu:
	sh tools/setup_emu.sh

clean:
	rm -f build/baseline.o build/eb-hal-baseline.so build/hal-smoke
