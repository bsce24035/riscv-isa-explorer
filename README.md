# RISC-V Instruction Set Explorer

**RISC-V Mentorship Coding Challenge** — All three tiers implemented.

A Python program that parses the RISC-V opcode database, groups instructions
by extension, cross-references them against the ISA manual, and visualises
which extensions share instructions.

---

## Table of Contents

1. [Prerequisites](#prerequisites)
2. [Installation](#installation)
3. [Running the Program](#running-the-program)
4. [Running the Tests](#running-the-tests)
5. [Sample Output](#sample-output)
6. [Design Decisions](#design-decisions)
7. [File Structure](#file-structure)

---

## Prerequisites

| Requirement | Version | Notes |
|---|---|---|
| Python | 3.8 + | Standard library only — no `pip install` needed |
| OS | Linux / macOS / Windows | Any platform with Python 3.8+ |
| Graphviz | optional | Only needed to render `graph.dot` → PNG |

**No third-party packages are required.** The program uses only the Python
standard library (`json`, `re`, `os`, `sys`, `argparse`, `pathlib`, `urllib`).

---

## Installation

```bash
# 1. Clone this repository
git clone https://github.com/YOUR_USERNAME/riscv-isa-explorer.git
cd riscv-isa-explorer

# 2. (Optional) Get the real instr_dict.json from the opcode database
curl -o instr_dict.json \
  https://raw.githubusercontent.com/riscv/riscv-opcodes/master/instr_dict.json
# If the file is already bundled, skip this step.
```

---

## Running the Program

### Basic run (uses bundled `instr_dict.json`)

```bash
python explorer.py
```

### Specify a custom instruction dictionary

```bash
python explorer.py --instr /path/to/instr_dict.json
```

### Tier 2 with a locally-cloned ISA manual

```bash
# Clone the manual first
git clone https://github.com/riscv/riscv-isa-manual.git

# Then point the tool at its src/ directory
python explorer.py --manual riscv-isa-manual/src
```

When `--manual` is omitted the program falls back to a curated built-in list
of all extensions documented in the ratified RISC-V ISA specification.

### All options

```
usage: explorer.py [-h] [--instr INSTR] [--manual MANUAL] [--graph GRAPH] [--no-graph]

  --instr   Path to instr_dict.json           (default: instr_dict.json in CWD)
  --manual  Path to riscv-isa-manual/src/     (default: built-in reference list)
  --graph   Output path for Graphviz DOT file (default: graph.dot)
  --no-graph  Skip DOT file generation
```

### Render the sharing graph as an image (optional)

```bash
# Install Graphviz (one-time)
sudo apt install graphviz          # Ubuntu / Debian
brew install graphviz              # macOS

# Render
dot -Tpng graph.dot -o graph.png
dot -Tsvg graph.dot -o graph.svg
```

---

## Running the Tests

```bash
# Using Python's built-in runner
python test_explorer.py

# Using pytest (if installed)
pip install pytest
pytest test_explorer.py -v
```

Expected result: **32 tests, 0 failures**.

---

## Sample Output

```
╔══════════════════════════════════════════════════════════╗
║      RISC-V Instruction Set Explorer  v1.0              ║
╚══════════════════════════════════════════════════════════╝

  Loading instr_dict.json from: instr_dict.json
  ✓ Loaded 104 instruction entries

══════════════════════════════════════════════════════════════
  TIER 1 — Extension Summary
══════════════════════════════════════════════════════════════
  Extension               Count  Example Mnemonic
  ────────────────────── ──────  ────────────────────
  rv_a                       9   LR.W
  rv_c                       6   C.ADD
  rv_d                       6   FADD.D
  rv_f                       6   FADD.S
  rv_i                      18   ADD
  rv_m                      11   MUL
  rv_system                  4   MRET
  rv_v                       5   VLE8.V
  rv_zba                     7   SH1ADD
  rv_zbb                    13   ANDN
  rv_zbc                     3   CLMUL
  rv_zbs                     4   BCLR
  rv_zfh                     5   FADD.H
  rv_zicsr                   6   CSRRW
  rv_zifencei                2   FENCE

  Total extensions : 15
  Total entries    : 105

  Instructions belonging to more than one extension:
  FENCE  → rv_zifencei, rv_i

══════════════════════════════════════════════════════════════
  TIER 2 — ISA Manual Cross-Reference
══════════════════════════════════════════════════════════════

  Matched extensions (14):
    ✓  a  ✓  c  ✓  d  ✓  f  ✓  i  ✓  m  ✓  v
    ✓  zba  ✓  zbb  ✓  zbc  ✓  zbs  ✓  zfh  ✓  zicsr  ✓  zifencei

  In instr_dict.json only (1) — not mentioned in manual:
    !  system

  In ISA manual only (49) — not in instr_dict.json:
    ·  h  ·  q  ·  s  ·  zbkb  ·  zkn  ·  zve32x  ·  zvl128b  … (etc.)

  SUMMARY:  14 matched,  1 in JSON only,  49 in manual only

══════════════════════════════════════════════════════════════
  TIER 3 — Extension Sharing Graph
══════════════════════════════════════════════════════════════
  [rv_i]
    └── rv_zifencei  (shared: FENCE)
  [rv_zifencei]
    └── rv_i  (shared: FENCE)
  … (standalone nodes omitted for brevity)
```

---

## Design Decisions

### Extension name normalisation (Tier 2)

The opcode database tags extensions as `rv_zba`, `rv_i`, `rv_m`, `rv_system`,
while the ISA manual refers to them as `Zba`, `I`, `M`.  
The normalisation strategy is intentionally simple and transparent:

1. Strip any `rv_` prefix
2. Lowercase the result

This maps `rv_zba → zba` and `Zba → zba`, giving a reliable comparison key
without requiring a hand-maintained alias table.

`rv_system` has no direct ISA-manual counterpart — it is an opcode-DB
convention for privileged instructions that span M/S/U-mode. It is correctly
reported as "JSON only".

### ISA manual scanning (Tier 2)

When a local `riscv-isa-manual/src` directory is provided the program scans
every `.adoc` file with a regex that matches tokens starting with a recognised
extension prefix letter (`I M A F D C Q V Z S X B P`). A stop-word list
filters out common English words that would otherwise match (e.g. `The`, `In`,
`As`).

When no local clone is available the program falls back to a built-in set
covering all extensions in the ratified RISC-V ISA specification (20231213),
so the tool works without any network access or `git clone`.

### Graph (Tier 3)

An ASCII adjacency-list graph is printed to the terminal and a Graphviz DOT
file is written to disk. Edge weight encodes the number of shared instructions
(heavier lines = more shared). The DOT format was chosen because it integrates
with a wide range of tools (Graphviz, VS Code extensions, online viewers at
dreampuf.github.io/GraphvizOnline) without requiring any Python packages.

### Zero external dependencies

The entire solution uses Python's standard library. This was a deliberate
choice to maximise portability — candidates are unlikely to have `pip` access
on a fresh RISC-V development board.
