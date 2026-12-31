# Legacy framework progress notes

These entries predate EarthBound-specific verification. They describe the
inherited Mario disassembly framework and early repository setup, not current
EarthBound coverage.

### Astra baseline

With both Mario base ROMs absent, Asar received an empty `-Dbaserom=` at
`src/spc/smas_boot.asm:5161`. Plain `make` passed the ROM-free baseline:
host core compilation and relocatable link including `port/flag_contracts.h`,
GBA-conditional C syntax checks, and Python generator compilation. This did
not verify ROMs, ARM linking, or gameplay. `make all` and `make check`
retained the two-ROM requirement. No routine was lifted or verified; no M/X,
DBR, or PBR values were inferred.

### Handoff preservation

`make progress` preserved the manual ledger and replaced the generated
report atomically. Two consecutive generations produced identical reports.
Routine lifting remained blocked because no verified M/X, DBR, or PBR entry
rows were recorded.

### Mario input prerequisites

The shared SPC rule depended on its selected base ROM. With neither image
installed, `make usa`, `make eur`, and `make build/spc/smas_boot.bin`
reported missing inputs before invoking Asar. Plain `make` passed. No archive
was extracted. Regional assembly and checksum verification remained untested.

### Shared checkout recovery

The agent rules added baseline checks, own-hunk recovery, and routing for
cross-file and hardware failures. No verified entry state was available for
the collection controller path.

### ROM-free entry contract check

`make -C port contracts` checked explicit `// SRC:` annotations in `port/`
against verified or lifted ledger states. It passed with zero entries, as did
plain `make`. Synthetic tests accepted a matching contract and rejected
pending status, wrong PBR, invalid width, changed DBR, and a missing row. This
checked consistency, not missing annotations or source accuracy. Later
cold-reset evidence superseded the zero-entry baseline.
