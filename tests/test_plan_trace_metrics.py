#!/usr/bin/env python3
"""Tests for plan_trace_metrics.py (stdlib unittest)."""
import json
import os
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import plan_trace_metrics as ptm

MODULE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                      "plan_trace_metrics.py")

CLEAN = """\
{"step_id": "s1", "ts": "2026-12-02T09:00:00Z", "modality": "text", "kind": "fetch", "ref": "logs/a.log", "note": ""}
{"step_id": "s1", "ts": "2026-12-02T09:01:00Z", "modality": "image", "kind": "screenshot", "ref": "shots/a.png", "note": ""}
{"step_id": "s2", "ts": "2026-12-02T09:02:00Z", "modality": "text", "kind": "approve", "ref": "logs/b.log", "note": ""}
{"step_id": "s2", "ts": "2026-12-02T09:03:00Z", "modality": "audio", "kind": "send", "ref": "audio/c.m4a", "note": ""}
"""

GAPPY = """\
{"step_id": "s1", "ts": "2026-12-02T09:00:00Z", "modality": "text", "kind": "fetch", "ref": "", "note": ""}
{"step_id": "s1", "ts": "2026-12-02T09:01:00Z", "modality": "text", "kind": "reject", "ref": "logs/b.log", "note": ""}
{"step_id": "s2", "ts": "2026-12-02T09:02:00Z", "modality": "text", "kind": "send", "ref": "logs/c.log", "note": ""}
"""


def write_trace(directory, name, text):
    path = os.path.join(directory, name)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return path


class TestTraceStats(unittest.TestCase):
    def test_clean_trace_stats(self):
        with tempfile.TemporaryDirectory() as d:
            path = write_trace(d, "a.jsonl", CLEAN)
            stats = ptm.trace_stats("a.jsonl", ptm.load_trace(path))
        self.assertEqual(stats["steps"], 2)
        self.assertEqual(stats["events"], 4)
        self.assertEqual(stats["span_seconds"], 180.0)
        self.assertEqual(stats["decisions"]["approve"], 1)
        self.assertEqual(stats["decision_total"], 1)
        self.assertEqual(stats["irreversible_steps"], 1)
        self.assertEqual(stats["irreversible_two_modality"], 1)
        self.assertEqual(stats["missing_refs"], 0)

    def test_gappy_trace_stats(self):
        with tempfile.TemporaryDirectory() as d:
            path = write_trace(d, "b.jsonl", GAPPY)
            stats = ptm.trace_stats("b.jsonl", ptm.load_trace(path))
        self.assertEqual(stats["decisions"]["reject"], 1)
        self.assertEqual(stats["irreversible_steps"], 1)
        self.assertEqual(stats["irreversible_two_modality"], 0)
        self.assertEqual(stats["missing_refs"], 1)


class TestAggregate(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        write_trace(self.tmp.name, "run-a.jsonl", CLEAN)
        write_trace(self.tmp.name, "run-b.jsonl", GAPPY)

    def tearDown(self):
        self.tmp.cleanup()

    def test_totals(self):
        report = ptm.aggregate(self.tmp.name)
        self.assertEqual(report["traces"], 2)
        self.assertEqual(report["steps"], 4)
        self.assertEqual(report["events"], 7)
        self.assertEqual(report["total_span_seconds"], 300.0)
        self.assertEqual(report["mean_span_seconds"], 150.0)
        self.assertEqual(report["median_span_seconds"], 150.0)

    def test_decision_rates(self):
        report = ptm.aggregate(self.tmp.name)
        self.assertEqual(report["decisions"]["approve"], 1)
        self.assertEqual(report["decisions"]["reject"], 1)
        self.assertEqual(report["decisions"]["total"], 2)
        self.assertEqual(report["approval_rate_pct"], 50.0)
        self.assertEqual(report["rejection_rate_pct"], 50.0)
        self.assertEqual(report["refine_rate_pct"], 0.0)

    def test_irreversible_coverage(self):
        report = ptm.aggregate(self.tmp.name)
        self.assertEqual(report["irreversible_steps"], 2)
        self.assertEqual(report["irreversible_two_modality"], 1)
        self.assertEqual(report["irreversible_coverage_pct"], 50.0)

    def test_warnings_name_the_gappy_trace(self):
        report = ptm.aggregate(self.tmp.name)
        self.assertEqual(report["missing_refs"], 1)
        self.assertEqual(len(report["warnings"]), 2)
        self.assertTrue(all(w["trace"] == "run-b.jsonl" for w in report["warnings"]))
        types = {w["type"] for w in report["warnings"]}
        self.assertEqual(types, {"missing-evidence-ref",
                                 "single-modality-irreversible"})

    def test_no_decisions_gives_null_rates(self):
        with tempfile.TemporaryDirectory() as d:
            write_trace(d, "plain.jsonl",
                        '{"step_id": "s1", "ts": "2026-12-02T09:00:00Z", '
                        '"modality": "text", "kind": "fetch", "ref": "a.log"}\n')
            report = ptm.aggregate(d)
        self.assertIsNone(report["approval_rate_pct"])
        self.assertIsNone(report["irreversible_coverage_pct"])

    def test_markdown_has_tables_and_warnings(self):
        report = ptm.aggregate(self.tmp.name)
        md = ptm.render_markdown(report)
        self.assertIn("| run-a.jsonl |", md)
        self.assertIn("| run-b.jsonl |", md)
        self.assertIn("single-modality-irreversible", md)


class TestInvalidInput(unittest.TestCase):
    def test_missing_directory(self):
        with self.assertRaises(FileNotFoundError):
            ptm.aggregate("/nonexistent/traces-dir")

    def test_empty_directory(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ValueError):
                ptm.aggregate(d)

    def test_bad_json_in_a_trace(self):
        with tempfile.TemporaryDirectory() as d:
            write_trace(d, "bad.jsonl", '{"step_id": "s1", broken\n')
            with self.assertRaises(ValueError):
                ptm.aggregate(d)


class TestCLI(unittest.TestCase):
    def test_cli_writes_reports_and_exits_zero(self):
        with tempfile.TemporaryDirectory() as d:
            traces = os.path.join(d, "traces")
            os.mkdir(traces)
            write_trace(traces, "run-a.jsonl", CLEAN)
            md_path = os.path.join(d, "metrics.md")
            json_path = os.path.join(d, "metrics.json")
            proc = subprocess.run(
                [sys.executable, MODULE, traces, "--md", md_path,
                 "--json", json_path],
                capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn("1 traces", proc.stdout)
            with open(json_path, encoding="utf-8") as f:
                report = json.load(f)
            self.assertEqual(report["traces"], 1)
            self.assertEqual(report["approval_rate_pct"], 100.0)
            with open(md_path, encoding="utf-8") as f:
                self.assertIn("Trace metrics", f.read())


if __name__ == "__main__":
    unittest.main()
