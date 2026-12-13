from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import payment_risk as risk


class RiskTest(unittest.TestCase):
    path = risk.ROOT / "data/payment_risk.csv"

    def test_reproduction(self):
        with TemporaryDirectory() as tmp:
            out = Path(tmp)
            risk.main(out)
            for name in ("payment_risk.csv", "payment_risk.md"):
                self.assertEqual((out / name).read_bytes(), (risk.ROOT / "reports" / name).read_bytes())

    def test_separate_scopes(self):
        rows = risk.read(self.path)
        self.assertEqual(len(rows), 19)
        changes = list(risk.differences(rows))
        self.assertEqual([str(r[4]) for r in changes], ["-3", "-30", "0.9", "0.3", "-8.2", "5.9", "-4"])
        self.assertEqual({r[0] for r in changes}, {"net_openings", "nonpayment"} | risk.CREDIT)
        self.assertEqual(sorted(changes), sorted(risk.differences(reversed(rows))))
        self.assertFalse(list(risk.differences([rows[0], rows[4]])))

    def test_invalid(self):
        raw = self.path.read_text(encoding="utf-8")
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.csv"
            for broken in (raw + raw.splitlines()[1], raw.replace("17.2", "117.2"),
                           raw.replace("#page=3", "#page=1"), raw.replace(",,подія", ",1,подія"),
                           raw.replace("2026-Q2", "2026-Q5"), raw.replace("млн руб.", "%")):
                path.write_text(broken, encoding="utf-8")
                with self.assertRaises(ValueError):
                    risk.read(path)
