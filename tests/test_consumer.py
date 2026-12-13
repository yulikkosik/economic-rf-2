import csv
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import consumer as c


class ConsumerTest(unittest.TestCase):
    def test_reports(self):
        with TemporaryDirectory() as tmp:
            out = Path(tmp)
            c.main(out)
            for name in ("consumer.csv", "consumer.md"):
                self.assertEqual((out / name).read_bytes(), (c.ROOT / "reports" / name).read_bytes())
            with (out / "consumer.csv").open(encoding="utf-8-sig") as stream:
                rows = list(csv.DictReader(stream))
        self.assertEqual(len(rows), 34)
        self.assertEqual({r["series"] for r in rows},
                         {"ROMIR_FMCG", "FIXED_SUM", "PACKS_AUDIT", "PACKS_CHAINS"})
        power = [r for r in rows if r["series"] == "FIXED_SUM"]
        self.assertEqual(len(power), 10)
        self.assertEqual(power[-1]["value"], "43.29")
        self.assertTrue(all(r["base"] == "2019-01" for r in power))
        packs = [r for r in rows if r["series"].startswith("PACKS")]
        self.assertTrue(all((r["period"], r["base"]) == ("2025", "2024") for r in packs))
        self.assertEqual([r["value"] for r in packs if r["territory"] == "Південь"],
                         ["-2.8", "2.1"])

    def test_invalid_input(self):
        with TemporaryDirectory() as tmp:
            data = Path(tmp)
            for name, value, invalid in [
                    ("consumer_panel.csv", "203.1", ("0", "NaN", "-1")),
                    ("consumer_packs.csv", "-1.7", ("-101", "inf", ""))]:
                path = data / name
                original = (c.ROOT / "data" / name).read_text(encoding="utf-8")
                for raw in invalid:
                    path.write_text(original.replace(value, raw), encoding="utf-8")
                    with self.assertRaises(ValueError):
                        c.calculate(data)
                path.write_text(original + original.splitlines()[1], encoding="utf-8")
                with self.assertRaises(ValueError):
                    c.calculate(data)
                path.write_text(original, encoding="utf-8")
