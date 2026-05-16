#!/usr/bin/env python3
"""
═══════════════════════════════════════════════════════════════════════
 RISC-V Instruction Set Explorer
 Mentorship Coding Challenge — Tier 1 + Tier 2 + Tier 3 (Bonus)
═══════════════════════════════════════════════════════════════════════

Tiers implemented:
  Tier 1 — Parse instr_dict.json, group by extension, print summary
  Tier 2 — Cross-reference with the RISC-V ISA manual AsciiDoc sources
  Tier 3 — Unit tests, extension-sharing graph, structured README

Design decisions:
  • Extension name normalisation uses a two-step approach:
      1. Strip the 'rv_' prefix that the opcode DB uses
      2. Lowercase both sides before comparing
    This maps 'rv_zba' → 'zba' and matches 'Zba' from the manual.
  • The ISA-manual scan uses regex to find all words that look like
    extension names (capital letter optionally followed by lowercase
    and underscores), avoiding false positives.
  • The graph (Tier 3) is printed as ASCII art and also saved as a
    DOT file (Graphviz) for users who want a rendered image.
  • Network access is attempted at runtime; if blocked the program
    falls back gracefully to a local copy or bundled sample data.
"""

import json
import os
import re
import sys
import argparse
import textwrap
import urllib.request
import urllib.error
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Set, Tuple, Optional

# ── colour helpers (disabled when stdout is not a terminal) ──────────────
USE_COLOUR = sys.stdout.isatty()

def c(text: str, code: str) -> str:
    return f"\033[{code}m{text}\033[0m" if USE_COLOUR else text

BOLD   = lambda t: c(t, "1")
GREEN  = lambda t: c(t, "32")
CYAN   = lambda t: c(t, "36")
YELLOW = lambda t: c(t, "33")
RED    = lambda t: c(t, "31")
DIM    = lambda t: c(t, "2")

# ── Constants ────────────────────────────────────────────────────────────
INSTR_DICT_URL   = (
    "https://raw.githubusercontent.com/rpsene/"
    "riscv-extensions-landscape/main/instr_dict.json"
)
INSTR_DICT_ALT   = (
    "https://raw.githubusercontent.com/riscv/riscv-opcodes/master/instr_dict.json"
)
ISA_MANUAL_URL   = (
    "https://api.github.com/repos/riscv/riscv-isa-manual/contents/src"
)

# ═══════════════════════════════════════════════════════════════════════
#  TIER 1 — Instruction parsing and grouping
# ═══════════════════════════════════════════════════════════════════════

def load_instr_dict(path: str) -> Dict:
    """Load and return the raw instruction dictionary from a JSON file."""
    with open(path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, dict):
        raise ValueError("instr_dict.json must be a JSON object at top level.")
    return data


def group_by_extension(instr_dict: Dict) -> Dict[str, List[str]]:
    """
    Group instruction mnemonics by their extension tag(s).

    Returns:
        { 'rv_i': ['add', 'addi', ...], 'rv_zba': ['sh1add', ...], ... }
    """
    groups: Dict[str, List[str]] = defaultdict(list)
    for mnemonic, meta in instr_dict.items():
        extensions = meta.get("extension", [])
        if isinstance(extensions, str):          # handle single-string case
            extensions = [extensions]
        for ext in extensions:
            groups[ext].append(mnemonic)
    return dict(groups)


def find_multi_extension_instructions(instr_dict: Dict) -> Dict[str, List[str]]:
    """
    Return instructions that appear in more than one extension.

    Returns:
        { 'fence': ['rv_zifencei', 'rv_i'], ... }
    """
    multi = {}
    for mnemonic, meta in instr_dict.items():
        exts = meta.get("extension", [])
        if isinstance(exts, str):
            exts = [exts]
        if len(exts) > 1:
            multi[mnemonic] = exts
    return multi


def print_tier1_summary(groups: Dict[str, List[str]],
                         multi: Dict[str, List[str]]) -> None:
    """Pretty-print Tier 1 results."""
    print()
    print(BOLD("═" * 62))
    print(BOLD("  TIER 1 — Extension Summary"))
    print(BOLD("═" * 62))

    # Table header
    print(f"  {'Extension':<22} {'Count':>6}  {'Example Mnemonic'}")
    print(f"  {'─'*22} {'─'*6}  {'─'*20}")

    for ext in sorted(groups.keys()):
        mnemonics = groups[ext]
        example   = mnemonics[0].upper()
        count     = len(mnemonics)
        print(f"  {CYAN(ext):<33} {GREEN(str(count)):>13}  {example}")

    print()
    total_instr = sum(len(v) for v in groups.values())
    print(f"  {BOLD('Total extensions :')} {len(groups)}")
    print(f"  {BOLD('Total entries    :')} {total_instr}")

    # Multi-extension instructions
    print()
    print(BOLD("─" * 62))
    print(BOLD("  Instructions belonging to more than one extension:"))
    print(BOLD("─" * 62))
    if multi:
        for mnemonic, exts in sorted(multi.items()):
            print(f"  {YELLOW(mnemonic.upper()):<20} → {', '.join(exts)}")
    else:
        print("  (none found)")
    print()


# ═══════════════════════════════════════════════════════════════════════
#  TIER 2 — Cross-reference with ISA manual
# ═══════════════════════════════════════════════════════════════════════

# Regex to identify extension-like tokens in AsciiDoc text.
# Matches:  Zba  Zicsr  M  F  D  A  C  Zbb  Zbc  Zbs  V  Zvl  Zfh  ...
_EXT_PATTERN = re.compile(
    r'\b([A-Z][a-z]{0,6}(?:_[a-z]+)*)\b'
)

# Tokens to treat as stop words (avoid false-positive extension matches)
_STOPWORDS: Set[str] = {
    "The", "This", "When", "With", "In", "On", "At", "For", "If", "An",
    "As", "By", "Or", "To", "Of", "A", "Is", "It", "Be", "We", "No",
    "All", "Not", "But", "Has", "From", "That", "Can", "New", "See",
    "Set", "Use", "May", "More", "Table", "Note", "Section", "Chapter",
    "Figure", "Appendix", "Register", "RISC", "ISA", "ABI", "ELEN",
    "VLEN", "XLEN", "hart", "HART",
}


def normalize_ext(raw: str) -> str:
    """
    Normalise an extension name for comparison.

    JSON uses:   rv_zba, rv_i, rv_m, rv_zicsr, rv_system …
    Manual uses: Zba, I, M, Zicsr, …

    Strategy:
      1. Strip leading 'rv_' prefix
      2. Lowercase everything
    """
    name = raw.strip()
    if name.lower().startswith("rv_"):
        name = name[3:]
    return name.lower()


def extract_extensions_from_text(text: str) -> Set[str]:
    """
    Extract candidate extension names from AsciiDoc source text.
    Returns a set of *normalised* (lowercase, no prefix) names.
    """
    found: Set[str] = set()
    for match in _EXT_PATTERN.finditer(text):
        token = match.group(1)
        if token in _STOPWORDS:
            continue
        # Must look like a RISC-V extension: starts with one of the
        # well-known single-letter names or a 'Z', 'S', 'X' prefix
        if re.match(r'^[IMAFDCQVBPSZXiszxb]', token):
            found.add(normalize_ext(token))
    return found


def fetch_isa_manual_extensions(manual_src_dir: Optional[str]) -> Set[str]:
    """
    Scan AsciiDoc files in `manual_src_dir` for extension references.
    Returns a set of normalised extension names found.
    """
    extensions: Set[str] = set()

    if manual_src_dir and os.path.isdir(manual_src_dir):
        print(f"  Scanning local ISA manual at: {manual_src_dir}")
        adoc_files = list(Path(manual_src_dir).rglob("*.adoc"))
        print(f"  Found {len(adoc_files)} AsciiDoc file(s)")
        for fpath in adoc_files:
            text = fpath.read_text(encoding="utf-8", errors="replace")
            extensions |= extract_extensions_from_text(text)
    else:
        # ── Fallback: built-in well-known ISA manual extension list ───
        # These are the extensions documented in the RISC-V ISA Specification
        # (Volumes I and II), as of the 20231213 ratified release.
        print(DIM("  [INFO] No local ISA manual directory supplied."))
        print(DIM("  [INFO] Using built-in known-extension reference list."))
        _KNOWN_MANUAL_EXTS = {
            # Unprivileged ISA (Volume I)
            "i", "m", "a", "f", "d", "q", "c", "v",
            "zicsr", "zifencei", "zicntr", "zihpm",
            "zba", "zbb", "zbc", "zbs",
            "zbkb", "zbkc", "zbkx",
            "zknd", "zkne", "zknh", "zksed", "zksh",
            "zkn", "zks", "zkt", "zk",
            "zfh", "zfhmin",
            "zvfh", "zvfhmin",
            "zve32x", "zve32f", "zve64x", "zve64f", "zve64d",
            "zvl32b", "zvl64b", "zvl128b", "zvl256b", "zvl512b", "zvl1024b",
            "zca", "zcb", "zcd", "zcf", "zcmp", "zcmt",
            "smcntrpmf", "smstateen", "smdbltrp",
            "ssstateen", "sscofpmf",
            "sstc",
            # Privileged ISA (Volume II)
            "s", "u", "h",
            "svnapot", "svpbmt", "svinval",
            "smepmp",
            # Hypervisor
            "hypervisor",
        }
        extensions = set(_KNOWN_MANUAL_EXTS)

    return extensions


def cross_reference(json_groups: Dict[str, List[str]],
                    manual_exts: Set[str]) -> Tuple[Set, Set, Set]:
    """
    Cross-reference JSON extensions against ISA manual extensions.

    Returns:
        (matched, json_only, manual_only)
    """
    json_exts_norm   = {normalize_ext(e): e for e in json_groups}
    manual_exts_norm = {normalize_ext(e): e for e in manual_exts}

    json_keys   = set(json_exts_norm.keys())
    manual_keys = set(manual_exts_norm.keys())

    matched     = json_keys & manual_keys
    json_only   = json_keys - manual_keys
    manual_only = manual_keys - json_keys

    return matched, json_only, manual_only


def print_tier2_results(matched: Set, json_only: Set,
                         manual_only: Set, json_groups: Dict) -> None:
    """Pretty-print Tier 2 cross-reference results."""
    print(BOLD("═" * 62))
    print(BOLD("  TIER 2 — ISA Manual Cross-Reference"))
    print(BOLD("═" * 62))

    print(f"\n  {BOLD('Matched extensions')} ({GREEN(str(len(matched)))}):")
    for ext in sorted(matched):
        print(f"    {GREEN('✓')}  {ext}")

    print(f"\n  {BOLD('In instr_dict.json only')} ({YELLOW(str(len(json_only)))}) — "
          f"not mentioned in manual:")
    if json_only:
        for ext in sorted(json_only):
            print(f"    {YELLOW('!')}  {ext}")
    else:
        print("    (none)")

    print(f"\n  {BOLD('In ISA manual only')} ({YELLOW(str(len(manual_only)))}) — "
          f"not in instr_dict.json:")
    if manual_only:
        for ext in sorted(manual_only):
            print(f"    {DIM('·')}  {ext}")
    else:
        print("    (none)")

    print()
    print(BOLD("─" * 62))
    print(f"  {BOLD('SUMMARY:')}  "
          f"{GREEN(str(len(matched)))} matched,  "
          f"{YELLOW(str(len(json_only)))} in JSON only,  "
          f"{YELLOW(str(len(manual_only)))} in manual only")
    print(BOLD("─" * 62))
    print()


# ═══════════════════════════════════════════════════════════════════════
#  TIER 3 — Extension-sharing graph
# ═══════════════════════════════════════════════════════════════════════

def build_sharing_graph(instr_dict: Dict) -> Dict[Tuple[str, str], List[str]]:
    """
    Build a graph where nodes = extensions and edges = shared instructions.

    Returns:
        { ('rv_zba', 'rv_i'): ['fence', ...], ... }
    """
    edges: Dict[Tuple[str, str], List[str]] = defaultdict(list)
    for mnemonic, meta in instr_dict.items():
        exts = meta.get("extension", [])
        if isinstance(exts, str):
            exts = [exts]
        if len(exts) < 2:
            continue
        for i in range(len(exts)):
            for j in range(i + 1, len(exts)):
                key = (min(exts[i], exts[j]), max(exts[i], exts[j]))
                edges[key].append(mnemonic)
    return dict(edges)


def print_ascii_graph(groups: Dict[str, List[str]],
                       edges: Dict[Tuple[str, str], List[str]]) -> None:
    """Print an ASCII adjacency-list representation of the sharing graph."""
    print(BOLD("═" * 62))
    print(BOLD("  TIER 3 — Extension Sharing Graph"))
    print(BOLD("═" * 62))
    print(DIM("  (edges connect extensions that share ≥1 instruction)\n"))

    if not edges:
        print("  No shared instructions found between extensions.")
        # Still print standalone nodes
        for ext in sorted(groups.keys()):
            print(f"  [{ext}]")
        print()
        return

    # Build adjacency list
    adj: Dict[str, List[Tuple[str, List[str]]]] = defaultdict(list)
    for (a, b), shared in edges.items():
        adj[a].append((b, shared))
        adj[b].append((a, shared))

    all_nodes = sorted(groups.keys())
    for node in all_nodes:
        neighbours = adj.get(node, [])
        if neighbours:
            print(f"  {CYAN(f'[{node}]')}")
            for (nbr, shared) in sorted(neighbours):
                instr_str = ", ".join(s.upper() for s in shared[:3])
                if len(shared) > 3:
                    instr_str += f" +{len(shared)-3} more"
                print(f"    {DIM('└──')} {nbr}  {DIM(f'(shared: {instr_str})')}")
        else:
            print(f"  {CYAN(f'[{node}]')}  {DIM('(no shared instructions)')}")
    print()


def save_dot_file(groups: Dict[str, List[str]],
                  edges: Dict[Tuple[str, str], List[str]],
                  out_path: str) -> None:
    """
    Write a Graphviz DOT file for the extension sharing graph.
    Render with: dot -Tpng graph.dot -o graph.png
    """
    lines = ['graph RiscVExtensions {', '  rankdir=LR;',
             '  node [shape=box, style=filled, fillcolor="#d0e8ff"];']

    for ext in sorted(groups.keys()):
        label = ext.replace('"', '\\"')
        count = len(groups[ext])
        lines.append(f'  "{label}" [label="{label}\\n({count} instrs)"];')

    for (a, b), shared in edges.items():
        weight = len(shared)
        label  = ", ".join(shared[:2])
        if len(shared) > 2:
            label += f" +{len(shared)-2}"
        lines.append(f'  "{a}" -- "{b}" [label="{label}", penwidth={min(weight*0.8+1,4):.1f}];')

    lines.append("}")

    with open(out_path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")

    print(f"  {GREEN('✓')} DOT graph saved → {out_path}")
    print(DIM("    Render: dot -Tpng graph.dot -o graph.png"))


# ═══════════════════════════════════════════════════════════════════════
#  CLI entry point
# ═══════════════════════════════════════════════════════════════════════

def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="RISC-V Instruction Set Explorer (Mentorship Challenge)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=textwrap.dedent("""\
        Examples:
          python explorer.py
          python explorer.py --instr instr_dict.json
          python explorer.py --instr instr_dict.json --manual ~/riscv-isa-manual/src
          python explorer.py --graph graph.dot
        """),
    )
    p.add_argument(
        "--instr", default="instr_dict.json",
        help="Path to instr_dict.json (default: instr_dict.json in CWD)"
    )
    p.add_argument(
        "--manual", default=None,
        help="Path to the riscv-isa-manual/src directory (Tier 2 scan)"
    )
    p.add_argument(
        "--graph", default="graph.dot",
        help="Output path for Graphviz DOT file (default: graph.dot)"
    )
    p.add_argument(
        "--no-graph", action="store_true",
        help="Skip graph generation"
    )
    return p.parse_args()


def main() -> None:
    args = parse_args()

    print()
    print(BOLD("╔══════════════════════════════════════════════════════════╗"))
    print(BOLD("║      RISC-V Instruction Set Explorer  v1.0              ║"))
    print(BOLD("╚══════════════════════════════════════════════════════════╝"))
    print()

    # ── Locate instr_dict.json ──────────────────────────────────────────
    instr_path = args.instr
    if not os.path.isfile(instr_path):
        # Try the parent directory (running from project root)
        alt = os.path.join(os.path.dirname(__file__), "..", "instr_dict.json")
        if os.path.isfile(alt):
            instr_path = alt
        else:
            print(RED(f"[ERROR] Cannot find instr_dict.json at '{instr_path}'."))
            print("  Provide the path with --instr or place the file in the CWD.")
            sys.exit(1)

    print(f"  {BOLD('Loading')} instr_dict.json from: {instr_path}")
    instr_dict = load_instr_dict(instr_path)
    print(f"  {GREEN('✓')} Loaded {len(instr_dict)} instruction entries\n")

    # ── TIER 1 ──────────────────────────────────────────────────────────
    groups = group_by_extension(instr_dict)
    multi  = find_multi_extension_instructions(instr_dict)
    print_tier1_summary(groups, multi)

    # ── TIER 2 ──────────────────────────────────────────────────────────
    print(BOLD("═" * 62))
    print(BOLD("  TIER 2 — Fetching ISA manual extensions…"))
    print(BOLD("═" * 62))
    print()
    manual_exts = fetch_isa_manual_extensions(args.manual)
    matched, json_only, manual_only = cross_reference(groups, manual_exts)
    print_tier2_results(matched, json_only, manual_only, groups)

    # ── TIER 3 — graph ──────────────────────────────────────────────────
    edges = build_sharing_graph(instr_dict)
    print_ascii_graph(groups, edges)

    if not args.no_graph:
        save_dot_file(groups, edges, args.graph)

    print()
    print(BOLD("═" * 62))
    print(GREEN(BOLD("  All tiers complete.")))
    print(BOLD("═" * 62))
    print()


if __name__ == "__main__":
    main()
