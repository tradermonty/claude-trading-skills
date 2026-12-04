import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "exit_manager.py"


def base(
    sym="AAPL", entry=100.0, current=100.0, highest=None, plpc=0.0, days_held=0, days_since_stop=999
):
    d = {
        "symbol": sym,
        "qty": "1",
        "avg_entry_price": str(entry),
        "current_price": str(current),
        "unrealized_pl": "0",
        "unrealized_plpc": str(plpc),
        "days_held": days_held,
        "days_since_stop": days_since_stop,
    }
    if highest is not None:
        d["highest_price"] = str(highest)
    return d


class TestExitManager(unittest.TestCase):
    def run_pos(self, positions, extra=None):
        fd, tmp = tempfile.mkstemp(suffix=".json")
        os.close(fd)
        with open(tmp, "w") as fh:
            json.dump(positions, fh)
        try:
            args = [sys.executable, str(SCRIPT), "--positions", tmp, "--profile", "moderate"]
            if extra:
                args += extra
            p = subprocess.run(args, capture_output=True, text=True)
            self.assertEqual(p.returncode, 0, p.stderr)
            return json.loads(p.stdout.strip().splitlines()[-1])
        finally:
            os.unlink(tmp)

    def test_stop_loss(self):
        out = self.run_pos([base(current=95.0, plpc=-0.05)])["decisions"][0]
        self.assertEqual(out["decision"], "SELL")
        self.assertEqual(out["reason"], "stop_loss")

    def test_trailing_requires_highest(self):
        no_high = self.run_pos([base(current=102.0, plpc=0.02)])["decisions"][0]
        with_high = self.run_pos([base(current=102.0, plpc=0.02, highest=105.0)])["decisions"][0]
        self.assertEqual(no_high["decision"], "HOLD")
        self.assertEqual(with_high["decision"], "SELL")
        self.assertEqual(with_high["reason"], "trailing_stop")

    def test_cooldown_default_off(self):
        pos = [base(current=100.0, days_since_stop=1)]
        self.assertEqual(self.run_pos(pos)["decisions"][0]["decision"], "HOLD")
        out = self.run_pos(pos, ["--cooldown-days", "5"])["decisions"][0]
        self.assertEqual(out["decision"], "SELL")
        self.assertEqual(out["reason"], "cooldown_violation")

    def test_take_profit(self):
        out = self.run_pos([base(current=110.0, plpc=0.10)])["decisions"][0]
        self.assertEqual(out["decision"], "SELL")
        self.assertEqual(out["reason"], "take_profit")


if __name__ == "__main__":
    unittest.main()
