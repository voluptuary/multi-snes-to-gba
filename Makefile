# Inherited Mario disassembly/recompilation framework and EarthBound port.
#
#   make            build both regions, or compile the baseline if no ROMs are present
#   make usa / eur  build one region
#   make disasm     regenerate src/ from the ROMs + config/ annotations
#                   (names are carried SMB1 -> Lost Levels and USA -> EUR)
#                   progress snapshots go to docs/historical/progress/
#   make progress   refresh the EarthBound evidence-log header
#   make assets     extract graphics, sprites, palettes and samples from your ROM (docs/assets.md)
#   make app        build the native program (port/README.md)
#   make emu        build the snes9x libretro core for tools/emu (docs/emulator.md)
#
# Base ROMs (not included, bring your own):
#   baserom_usa.sfc  SHA-1 d245e41a2b590f7d63666b0772cbddfb26f254a2
#   baserom_eur.sfc  SHA-1 be560f0a8de05e432b34be768198ef3defb13cb6

PYTHON ?= python3
ASAR   ?= tools/bin/asar
REGIONS := usa eur

SHA1_usa := d245e41a2b590f7d63666b0772cbddfb26f254a2
SHA1_eur := be560f0a8de05e432b34be768198ef3defb13cb6

.PHONY: all baseline $(REGIONS) disasm progress clean check emu port app gba port-check assets

ifeq ($(wildcard baserom_usa.sfc baserom_eur.sfc),)
.DEFAULT_GOAL := baseline
endif

all: $(REGIONS)

# Game symbols are generated from user-supplied ROMs. Stop at a relocatable
# object without them; explicit all/check still require both verified images.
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

# What the sound CPU gets (docs/sound.md): the same in both versions.
SOUND := $(patsubst src/spc/%.asm,build/spc/%.bin,$(wildcard src/spc/*.asm))
SOUND_ROM := $(or $(firstword $(wildcard baserom_usa.sfc baserom_eur.sfc)),baserom_usa.sfc)
build/spc/%.bin: src/spc/%.asm $(SOUND_ROM) | $(ASAR)
	@mkdir -p build/spc
	$(ASAR) --fix-checksum=off -Dbaserom=$(abspath $(SOUND_ROM)) $< $@

define REGION_RULES
$(1): build/smas_smw_$(1).sfc
	@echo "$$(SHA1_$(1))  build/smas_smw_$(1).sfc" | sha1sum -c -

build/smas_smw_$(1).sfc: baserom_$(1).sfc $$(wildcard src/$(1)/*.asm) $$(SOUND) | $(ASAR)
	@mkdir -p build
	$(ASAR) --fix-checksum=off -Dbaserom=$$(abspath baserom_$(1).sfc) src/$(1)/main.asm $$@

baserom_$(1).sfc:
	@echo "Missing $$@ - copy your $(1) ROM here (see README.md)." >&2; exit 1
endef
$(foreach r,$(REGIONS),$(eval $(call REGION_RULES,$(r))))

disasm:
	$(PYTHON) -m tools.disasm.spc
	@# both regions at once
	$(PYTHON) -m tools.disasm usa --quiet & u=$$!; $(PYTHON) -m tools.disasm eur --quiet && wait $$u
	$(PYTHON) -m tools.disasm.portnames usa usa --banks 03:0D,04:0E,05:0F --rename SMB1_:SMBLL_ --out 91_ported_smb1_to_smbll.cfg
	$(PYTHON) -m tools.disasm.portnames usa usa --banks 04:00 --rename SMB1_:SMBLL_ --out 92_ported_smb1_to_bank00.cfg
	$(PYTHON) -m tools.disasm.portnames usa eur
	$(PYTHON) -m tools.disasm usa & u=$$!; $(PYTHON) -m tools.disasm eur && wait $$u
	$(PYTHON) tools/romdiff.py
	$(PYTHON) tools/progress.py

progress:
	$(PYTHON) tools/progress.py

emu:
	sh tools/setup_emu.sh

check: all

clean:
	rm -f build/baseline.o build/smas_smw_usa.sfc build/smas_smw_eur.sfc

# Native port (docs/ports.md): generate the C code from the trace and build it.
PORT_REGION ?= usa
port: build/$(PORT_REGION)/trace.pkl
	$(PYTHON) -m tools.port.gen $(PORT_REGION)
	$(MAKE) -C port REGION=$(PORT_REGION)

build/%/trace.pkl:
	$(PYTHON) -m tools.disasm $*

# The cartridge image for the Game Boy Advance (needs arm-none-eabi-gcc): build/port/gba/smas-usa.gba.
# LOGO=game.gba copies the boot logo that a real GBA wants from another game.
gba: port
	$(PYTHON) -m tools.port.gba $(PORT_REGION) game $(if $(LOGO),--logo "$(LOGO)")

# The playable program (needs SDL 2): build/port/smas-usa or smas-eur.
app: build/$(PORT_REGION)/trace.pkl
	$(PYTHON) -m tools.port.gen $(PORT_REGION)
	$(MAKE) -C port REGION=$(PORT_REGION) app

# Everything goes to build/assets/, which is never committed.
assets: port
	$(PYTHON) -m tools.extract $(PORT_REGION) --zip

# Compare the port with the original ROM, frame by frame (needs `make emu`).
port-check:
	$(PYTHON) -m tools.port.compare $(PORT_REGION) --script smb1
