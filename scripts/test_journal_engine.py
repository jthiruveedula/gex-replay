#!/usr/bin/env python3
"""Synthetic-fixture test: proves the GEX callout path works. Uses a temp copy of the DB; never touches real data."""
import json, shutil, sqlite3, sys, tempfile, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import journal_engine as je  # noqa: E402

REAL_DB = Path(__file__).resolve().parent.parent / "data" / "gex.sqlite"
DAY = "2026-12-10"


def add_fake_gex(path):
    con = sqlite3.connect(path)
    bars = con.execute("SELECT t,c FROM candles_3m WHERE day=? AND rth=1 ORDER BY t", (DAY,)).fetchall()
    m = round(sorted(c for _, c in bars)[len(bars) // 2])
    con.execute("DELETE FROM gex_snapshots"); con.execute("DELETE FROM gex_levels")
    n = len(bars)
    for i, (t, _) in enumerate(bars):
        ph = 0 if i < n // 3 else 1 if i < 2 * n // 3 else 2
        spot = m - 0.5 if ph == 0 else m + 2 if ph == 1 else m - 2 if i % 2 else m + 2   # cross up at ph1, cross down in ph2
        cw = m + 5 if ph == 0 else m + 6
        lv = [(m + 5, 5e9), (m - 5, -2e9 if ph == 0 else 2e9), (m + 10, 1e9), (m - 10, 1e9), (m, 0.5e9 if ph < 2 else 9e9)]
        con.execute("INSERT INTO gex_snapshots VALUES(?,?,?,?,?,?)", (DAY, t, spot, cw, m - 5, m))
        for r, (k, g) in enumerate(lv, 1):
            con.execute("INSERT INTO gex_levels VALUES(?,?,?,?,?)", (DAY, t, r, k, g))
    con.commit(); con.close()


T0 = 1_765_000_000


def synth(path, lv_fn):
    """path: spot per minute. Returns (snaps, 3m bars). One GEX snapshot per minute; lv_fn(minute) -> [[strike, gex]]."""
    snaps = [dict(t=T0 + 60 * m, spot=p, cw=None, pw=None, flip=None, lv=lv_fn(m)) for m, p in enumerate(path)]
    bars = []
    for k in range(len(path) // 3):
        seg = path[3 * k:3 * k + 3]
        bars.append((T0 + 180 * k, seg[0], max(seg), min(seg), seg[-1], 0, 1))
    return snaps, bars


def sc_air():
    path = [709.5] * 9 + [709.9, 710.3, 710.5, 711, 713, 714, 715, 716.2, 716] + [716] * 6
    return synth(path, lambda m: [[700, 1e9], [710, 3e9], [716, 2e9]])


def sc_gate():
    path = [709] * 3 + [709.5, 711.8, 710.8] + [709] * 9
    return synth(path, lambda m: [[720, 5e9], [712, 2.5e9], [700, 1e9]])


def sc_leads():
    path = [706 + min(m, 20) * 0.12 for m in range(40)]
    return synth(path, lambda m: [[700, 5e9], [710, 1e9]] if m == 0 else [[700, 1e9], [710, 5e9]])


def sc_magnet():
    path = [706 + 3.5 * m / 40 for m in range(41)]
    return synth(path, lambda m: [[700, 1e9], [710, 5e9]])


class T(unittest.TestCase):
    def test_gex_path(self):
        with tempfile.TemporaryDirectory() as td:
            db, out = Path(td) / "t.sqlite", Path(td) / "j.json"
            shutil.copy(REAL_DB, db)
            add_fake_gex(db)
            con = sqlite3.connect(db)
            bars3, f1, lv, snaps = je.load_days(con, [DAY])[DAY]
            con.close()
            kinds = {c["kind"] for c in je.gex_callouts(snaps)}
            for k in ("FLIP_CROSS_UP", "FLIP_CROSS_DOWN", "CALL_WALL_ROLL", "NODE_SIGN_FLIP", "KING_CHANGE", "NODE_SURGE", "AIR_POCKET"):
                self.assertIn(k, kinds)
            doc, _ = je.build(db, out)
            d = doc["days"][DAY]
            self.assertTrue(d["summary"]["has_gex"])
            self.assertNotEqual(d["summary"]["regime"], "UNKNOWN")
            self.assertTrue(d["gex"])
            self.assertLessEqual(len(d["callouts"]), je.CAP + je.DYN_CAP)  # dynamics kinds have their own budget
            self.assertTrue(all(c["concept"] in je.CONCEPT_IDS for c in d["callouts"]))
            json.loads(out.read_text())

    def test_price_only_real_db(self):
        doc, _ = je.build(REAL_DB, tempfile.mkstemp(suffix=".json")[1])
        for d, v in doc["days"].items():
            if not v["summary"]["has_gex"]:
                self.assertEqual(v["summary"]["regime"], "UNKNOWN")
            self.assertTrue(v["chapters"])

    def test_atr_uses_only_prior_bars(self):
        bars = [(i * 180, 100, 101, 99, 100, 0, 1) for i in range(20)]
        a1 = je.atr14(bars[:15])
        fut = bars[:15] + [(15 * 180, 100, 150, 50, 100, 0, 1)]
        self.assertAlmostEqual(a1, 2.0)
        self.assertAlmostEqual(je.atr14(bars[:15]), je.atr14(fut[:15]))
        self.assertGreater(je.atr14(fut), a1)  # sanity: the bar would matter if it leaked in

    def test_outcome_starts_after_entry_bar(self):
        te = 1800
        # 1m bars: one before entry close with a huge high, then calm bars
        rows = [((te - 60) * 1000, 100, 200, 99, ), ((te) * 1000, 100.2, 100.5, 99.8), ((te + 60) * 1000, 100.4, 100.6, 100.0)]
        rows = [(t, c, h, l) for (t, h, l, *_), c in zip([(r[0], r[2], r[3]) for r in rows], [100, 100.2, 100.4])]
        f = je.Fwd(rows)
        oc = f.outcome(te, 1, 100.0, 99.0, 102.0, 1.0)
        self.assertEqual(oc["result"], "FLAT")
        self.assertLess(oc["mfe_r"], 1.0)
        self.assertAlmostEqual(oc["r"], 0.4, places=2)

    def test_outcome_r_values(self):
        f = je.Fwd([(60000, 100, 100.5, 99.5), (120000, 103, 103.5, 100)])
        self.assertEqual(f.outcome(60, 1, 100.0, 99.0, 102.0, 1.0)["r"], 2.0)
        f = je.Fwd([(60000, 99, 100.5, 98.5)])
        self.assertEqual(f.outcome(60, 1, 100.0, 99.0, 102.0, 1.0)["r"], -1.0)

    def test_bootstrap_deterministic_and_verdict(self):
        by_day = {f"d{i}": [1.0, 2.0, -1.0] for i in range(6)}
        self.assertEqual(je.boot_ci(by_day), je.boot_ci(by_day))
        ss = [dict(r=r, _day=d, outcome=dict(result="WIN" if r > 0 else "LOSS")) for d, rs in by_day.items() for r in rs]
        st = je.r_stats(ss)
        self.assertTrue(st["unproven"])
        self.assertEqual(st["verdict"], "AMBER" if st["ci_lo"] <= 0 or st["n"] < 30 else "GREEN")
        neg = [dict(r=-1.0, _day=f"d{i % 5}", outcome=dict(result="LOSS")) for i in range(30)]
        self.assertEqual(je.r_stats(neg)["verdict"], "RED")

    def test_flip_placeholder_none_and_tier(self):
        self.assertIsNone(je.clean_flip(50))
        self.assertEqual(je.clean_flip(600.5), 600.5)
        self.assertEqual(je.tier_of("KING_CHANGE"), 1)
        self.assertEqual(je.tier_of("PDH_BREAK_UP"), 2)
        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "t.sqlite"
            shutil.copy(REAL_DB, db)
            add_fake_gex(db)
            con = sqlite3.connect(db)
            con.execute("UPDATE gex_snapshots SET flip=50")
            con.commit()
            snaps = je.load_days(con, [DAY])[DAY][3]
            con.close()
            self.assertTrue(snaps and all(s["flip"] is None for s in snaps))

    def test_king_magnet(self):
        dyn, _ = je.compute_dyn(*sc_magnet())
        m = dyn["magnet"]
        self.assertEqual(m["n_windows"], 1)
        self.assertEqual(m["conv_rate"], 1.0)
        self.assertGreater(m["median_dk_start"], m["median_dk_end"])
        self.assertEqual(dyn["series"][0][2], 710)

    def test_king_leads_price(self):
        snaps, bars = sc_leads()
        dyn, co = je.compute_dyn(snaps, bars)
        km = dyn["king_moves"]
        self.assertEqual(len(km), 1)
        self.assertEqual((km[0]["from"], km[0]["to"], km[0]["dir"]), (700, 710, "UP"))
        self.assertIsNone(km[0]["trend_30m"])  # under 30 min of history
        self.assertTrue(km[0]["leads_price"])
        lead = [c for c in co if c["kind"] == "KING_LEADS"]
        self.assertEqual(len(lead), 1)
        self.assertGreater(lead[0]["t"], km[0]["t"])

    def test_break_through_air_pocket_speed(self):
        dyn, co = je.compute_dyn(*sc_air())
        b = [x for x in dyn["breaks"] if x["strike"] == 710]
        self.assertEqual(len(b), 1)
        b = b[0]
        self.assertEqual((b["dir"], b["sign"], b["next_strike"]), ("UP", "POS", 716))
        self.assertTrue(b["through_air"] and b["reached"])
        self.assertEqual(b["mins_to_next"], 6.0)
        self.assertAlmostEqual(b["pts_per_min"], 1.0)
        run = dyn["pocket_runs"]
        self.assertEqual((run[0]["lo"], run[0]["hi"], run[0]["dir"], run[0]["mins"]), (710, 716, "UP", 6.0))
        self.assertAlmostEqual(run[0]["pts_per_min"], 1.0)
        pr = [c for c in co if c["kind"] == "POCKET_RUN"]
        self.assertEqual(len(pr), 1)
        self.assertIn("1.0 pts/min", pr[0]["text"])

    def test_gatekeeper_hold(self):
        snaps, bars = sc_gate()
        self.assertEqual(je.snap_gate(snaps[0]), 712)
        dyn, co = je.compute_dyn(snaps, bars)
        self.assertEqual([(g["strike"], g["result"]) for g in dyn["gate_tests"]], [(712, "HOLD")])
        h = [c for c in co if c["kind"] == "GATEKEEPER_HOLD"]
        self.assertEqual(len(h), 1)
        self.assertFalse([c for c in co if c["kind"] == "GATEKEEPER_BREAK"])
        self.assertEqual(dyn["series"][0][5], 712)

    def test_dyn_callouts_no_lookahead(self):
        key = lambda cs: [(c["t"], c["kind"], c["text"], c["strike"], c["price"]) for c in cs]
        n = 0
        for sc in (sc_air, sc_gate, sc_leads):
            snaps, bars = sc()
            _, full = je.compute_dyn(snaps, bars)
            self.assertTrue(full)
            for T in sorted({c["t"] for c in full} | {snaps[len(snaps) // 2]["t"]}):
                cut_s = [s for s in snaps if s["t"] <= T]
                cut_b = [b for b in bars if b[0] + 180 <= T]
                _, part = je.compute_dyn(cut_s, cut_b)
                self.assertEqual(key(sorted(part, key=lambda c: c["t"])), key(sorted([c for c in full if c["t"] <= T], key=lambda c: c["t"])))
                n += 1
        self.assertGreaterEqual(n, 3)

    def test_dyn_real_build_additive(self):
        doc, _ = je.build(REAL_DB, tempfile.mkstemp(suffix=".json")[1])
        for d, v in doc["days"].items():
            self.assertEqual(v["dyn"] is not None, v["summary"]["has_gex"])
        st = doc["stats"]["dynamics"]
        for k in ("king_vs_trend", "magnet", "break_speed", "gate"):
            self.assertIn("n", st[k]); self.assertIn("days", st[k]); self.assertIn("unproven", st[k])
        self.assertTrue(all(c["kind"] in je.TIER1_KINDS and c["tier"] == 1 for v in doc["days"].values() for c in v["callouts"] if c["kind"] in je.DYN_KINDS))


if __name__ == "__main__":
    unittest.main()
