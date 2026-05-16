#!/usr/bin/env python3
"""
test_explorer.py
════════════════
Unit tests for the RISC-V Instruction Set Explorer.

Run:
    python -m pytest test_explorer.py -v
    # or without pytest:
    python test_explorer.py
"""

import json
import os
import sys
import tempfile
import unittest

# Allow importing from the same directory
sys.path.insert(0, os.path.dirname(__file__))
from explorer import (
    group_by_extension,
    find_multi_extension_instructions,
    normalize_ext,
    extract_extensions_from_text,
    cross_reference,
    build_sharing_graph,
)


# ─────────────────────────────────────────────────────────────────────
# Fixtures
# ─────────────────────────────────────────────────────────────────────

MINIMAL_DICT = {
    "add":    {"extension": ["rv_i"]},
    "mul":    {"extension": ["rv_m"]},
    "sh1add": {"extension": ["rv_zba"]},
    "fence":  {"extension": ["rv_zifencei", "rv_i"]},
}

MULTI_EXT_DICT = {
    "fence":   {"extension": ["rv_zifencei", "rv_i"]},
    "fence.i": {"extension": ["rv_zifencei", "rv_i", "rv_zfh"]},
}

EMPTY_DICT: dict = {}

SINGLE_EXT_DICT = {
    "add":  {"extension": ["rv_i"]},
    "addi": {"extension": ["rv_i"]},
}


# ─────────────────────────────────────────────────────────────────────
# Tier 1 Tests — Parsing and Grouping
# ─────────────────────────────────────────────────────────────────────

class TestGroupByExtension(unittest.TestCase):

    def test_basic_grouping(self):
        groups = group_by_extension(MINIMAL_DICT)
        self.assertIn("rv_i",        groups)
        self.assertIn("rv_m",        groups)
        self.assertIn("rv_zba",      groups)
        self.assertIn("rv_zifencei", groups)

    def test_instruction_count(self):
        groups = group_by_extension(MINIMAL_DICT)
        # "fence" appears in rv_i AND rv_zifencei → each gets +1
        self.assertEqual(len(groups["rv_m"]),        1)
        self.assertEqual(len(groups["rv_zba"]),      1)
        self.assertGreaterEqual(len(groups["rv_i"]), 2)  # add + fence

    def test_single_extension_string_value(self):
        """Handle extension field being a bare string instead of a list."""
        d = {"add": {"extension": "rv_i"}}
        groups = group_by_extension(d)
        self.assertIn("rv_i", groups)
        self.assertIn("add", groups["rv_i"])

    def test_empty_dict(self):
        groups = group_by_extension(EMPTY_DICT)
        self.assertEqual(groups, {})

    def test_all_instructions_present(self):
        groups = group_by_extension(MINIMAL_DICT)
        all_mnemonics = [m for lst in groups.values() for m in lst]
        # "fence" appears in two groups → appears twice
        self.assertIn("add",    all_mnemonics)
        self.assertIn("fence",  all_mnemonics)
        self.assertIn("sh1add", all_mnemonics)

    def test_missing_extension_field(self):
        """Instructions with no extension key should not crash."""
        d = {"add": {}, "mul": {"extension": ["rv_m"]}}
        groups = group_by_extension(d)
        # "add" has no extension, so only rv_m should be present
        self.assertNotIn("add", [m for lst in groups.values() for m in lst])
        self.assertIn("mul", groups.get("rv_m", []))


class TestFindMultiExtension(unittest.TestCase):

    def test_detect_shared(self):
        multi = find_multi_extension_instructions(MINIMAL_DICT)
        self.assertIn("fence", multi)
        self.assertNotIn("add", multi)

    def test_three_extensions(self):
        multi = find_multi_extension_instructions(MULTI_EXT_DICT)
        self.assertIn("fence.i", multi)
        self.assertEqual(len(multi["fence.i"]), 3)

    def test_no_multi(self):
        multi = find_multi_extension_instructions(SINGLE_EXT_DICT)
        self.assertEqual(multi, {})

    def test_empty_dict(self):
        multi = find_multi_extension_instructions(EMPTY_DICT)
        self.assertEqual(multi, {})


# ─────────────────────────────────────────────────────────────────────
# Tier 2 Tests — Normalization and Cross-Reference
# ─────────────────────────────────────────────────────────────────────

class TestNormalizeExt(unittest.TestCase):

    def test_strip_rv_prefix(self):
        self.assertEqual(normalize_ext("rv_zba"),      "zba")
        self.assertEqual(normalize_ext("rv_i"),        "i")
        self.assertEqual(normalize_ext("rv_zicsr"),    "zicsr")
        self.assertEqual(normalize_ext("rv_system"),   "system")

    def test_already_clean(self):
        self.assertEqual(normalize_ext("Zba"),    "zba")
        self.assertEqual(normalize_ext("M"),      "m")
        self.assertEqual(normalize_ext("Zicsr"),  "zicsr")

    def test_lowercase_passthrough(self):
        self.assertEqual(normalize_ext("zba"),    "zba")
        self.assertEqual(normalize_ext("m"),      "m")

    def test_whitespace_stripped(self):
        self.assertEqual(normalize_ext("  rv_zba  "), "zba")


class TestExtractExtensionsFromText(unittest.TestCase):

    def test_finds_single_letter(self):
        text = "The M extension defines integer multiply/divide."
        found = extract_extensions_from_text(text)
        self.assertIn("m", found)

    def test_finds_z_extension(self):
        text = "The Zba extension provides address generation instructions."
        found = extract_extensions_from_text(text)
        self.assertIn("zba", found)

    def test_ignores_stopwords(self):
        text = "The standard ISA defines The M extension."
        found = extract_extensions_from_text(text)
        self.assertNotIn("the", found)

    def test_multiple_extensions(self):
        text = "Extensions Zba, Zbb, Zbc, and Zbs form the Zb* family."
        found = extract_extensions_from_text(text)
        self.assertIn("zba", found)
        self.assertIn("zbb", found)
        self.assertIn("zbc", found)
        self.assertIn("zbs", found)

    def test_empty_text(self):
        found = extract_extensions_from_text("")
        self.assertEqual(found, set())


class TestCrossReference(unittest.TestCase):

    def setUp(self):
        self.json_groups = {
            "rv_i":        ["add"],
            "rv_m":        ["mul"],
            "rv_zba":      ["sh1add"],
            "rv_system":   ["mret"],
        }
        self.manual_exts = {"i", "m", "zba", "zicsr", "zifencei"}

    def test_matched_set(self):
        matched, _, _ = cross_reference(self.json_groups, self.manual_exts)
        self.assertIn("i",   matched)
        self.assertIn("m",   matched)
        self.assertIn("zba", matched)

    def test_json_only(self):
        _, json_only, _ = cross_reference(self.json_groups, self.manual_exts)
        self.assertIn("system", json_only)
        self.assertNotIn("i",   json_only)

    def test_manual_only(self):
        _, _, manual_only = cross_reference(self.json_groups, self.manual_exts)
        self.assertIn("zicsr",    manual_only)
        self.assertIn("zifencei", manual_only)
        self.assertNotIn("i",     manual_only)

    def test_total_partition(self):
        """matched ∪ json_only ∪ manual_only must cover all extensions."""
        matched, json_only, manual_only = cross_reference(
            self.json_groups, self.manual_exts
        )
        json_norm   = {normalize_ext(e) for e in self.json_groups}
        manual_norm = {normalize_ext(e) for e in self.manual_exts}
        self.assertEqual(matched | json_only,   json_norm)
        self.assertEqual(matched | manual_only, manual_norm)

    def test_empty_json(self):
        matched, json_only, manual_only = cross_reference({}, self.manual_exts)
        self.assertEqual(matched,   set())
        self.assertEqual(json_only, set())

    def test_empty_manual(self):
        matched, json_only, manual_only = cross_reference(self.json_groups, set())
        self.assertEqual(matched,     set())
        self.assertEqual(manual_only, set())


# ─────────────────────────────────────────────────────────────────────
# Tier 3 Tests — Graph building
# ─────────────────────────────────────────────────────────────────────

class TestBuildSharingGraph(unittest.TestCase):

    def test_edge_created(self):
        edges = build_sharing_graph(MINIMAL_DICT)
        # "fence" is in rv_i and rv_zifencei → one edge
        self.assertEqual(len(edges), 1)
        edge_key = list(edges.keys())[0]
        self.assertIn("rv_i",        edge_key)
        self.assertIn("rv_zifencei", edge_key)

    def test_shared_instruction_listed(self):
        edges = build_sharing_graph(MINIMAL_DICT)
        shared = list(edges.values())[0]
        self.assertIn("fence", shared)

    def test_no_sharing(self):
        edges = build_sharing_graph(SINGLE_EXT_DICT)
        self.assertEqual(edges, {})

    def test_empty_dict(self):
        edges = build_sharing_graph(EMPTY_DICT)
        self.assertEqual(edges, {})

    def test_three_way_sharing(self):
        """Three-way shared instruction should create 3 edges."""
        d = {"fence.i": {"extension": ["rv_a", "rv_b", "rv_c"]}}
        edges = build_sharing_graph(d)
        # C(3,2) = 3 edges
        self.assertEqual(len(edges), 3)


# ─────────────────────────────────────────────────────────────────────
# Integration test — load from file
# ─────────────────────────────────────────────────────────────────────

class TestLoadFromFile(unittest.TestCase):

    def test_roundtrip(self):
        """Write JSON, load it, and verify round-trip integrity."""
        from explorer import load_instr_dict
        sample = {
            "add":    {"extension": ["rv_i"]},
            "sh1add": {"extension": ["rv_zba"]},
        }
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".json", delete=False
        ) as f:
            json.dump(sample, f)
            fname = f.name

        try:
            loaded = load_instr_dict(fname)
            self.assertEqual(loaded, sample)
        finally:
            os.unlink(fname)

    def test_invalid_json_raises(self):
        from explorer import load_instr_dict
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".json", delete=False
        ) as f:
            f.write("NOT VALID JSON {{}")
            fname = f.name
        try:
            with self.assertRaises(json.JSONDecodeError):
                load_instr_dict(fname)
        finally:
            os.unlink(fname)


# ─────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    loader = unittest.TestLoader()
    suite  = loader.loadTestsFromModule(sys.modules[__name__])
    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)
    sys.exit(0 if result.wasSuccessful() else 1)
