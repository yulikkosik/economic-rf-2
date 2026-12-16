import csv
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1] / "scripts/dispatcher"), *sys.path]):
    import incremental as dispatcher


class AuditCache(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "table.csv"
        self.header, self.rows = dispatcher.legacy.read(dispatcher.legacy.CORE)
        self.enterContext(patch.object(dispatcher.legacy, "CORE", self.path))

    def inventory(self):
        with self.path.open("w", newline="") as f:
            writer = csv.DictWriter(f, self.header)
            writer.writeheader()
            writer.writerows(self.rows)
        return dispatcher.inventory()

    def test_one_indicator(self):
        before = self.inventory()
        row = self.rows[0]
        row["status"] += "_test"
        after = self.inventory()
        self.assertEqual({k for k in before if before[k] != after[k]},
                         {"audit_" + row["code"], "trade_candidates"})

    def test_grid_order(self):
        before = self.inventory()
        self.header[-2:] = reversed(self.header[-2:])
        after = self.inventory()
        self.assertEqual(sum(before[k] != after[k] for k in before if k.startswith("audit_")), 38)

    def test_duplicate_period(self):
        self.header[-1] = self.header[-2]
        with self.path.open("w", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(self.header)
            writer.writerows(row.values() for row in self.rows)
        with self.assertRaises(ValueError):
            dispatcher.inventory()

    def test_confirmation_bounds(self):
        self.rows[0]["confirmed"] = str(int(self.rows[0]["filled"]) + 1)
        with self.assertRaisesRegex(ValueError, "coverage bounds"):
            self.inventory()
