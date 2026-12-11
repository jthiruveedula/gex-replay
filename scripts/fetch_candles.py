"""Fetch SPY 1m candles (public candle endpoint) for a date range, save raw JSON."""
import json, sys, time, urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo
from pathlib import Path
from config import api_base, ROUTES

ET = ZoneInfo("America/New_York")
OUT = Path(__file__).resolve().parent.parent / "data" / "raw"
SYMBOL = sys.argv[1] if len(sys.argv) > 1 else "SPY"
START = sys.argv[2] if len(sys.argv) > 2 else "2026-12-07"
END = sys.argv[3] if len(sys.argv) > 3 else "2026-12-11"

def ms(d, h=0):
    return int(datetime.fromisoformat(d).replace(hour=h, tzinfo=ET).timestamp() * 1000)

start, end = ms(START), ms(END) + 86_400_000
bars, cursor = [], start
while True:
    url = (f"{api_base()}{ROUTES['candles']}?symbol={SYMBOL}&interval_ms=60000"
           f"&session=extended&start_ts={cursor}&end_ts={end}&limit=2000")
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        j = json.load(r)
    bars += j["bars"]
    if not j.get("has_more") or not j.get("next_cursor"):
        break
    cursor = j["next_cursor"]
    time.sleep(0.3)

uniq = {b["t"]: b for b in bars}
bars = [uniq[k] for k in sorted(uniq)]
p = OUT / f"candles_1m_{SYMBOL}_{START}_{END}.json"
p.write_text(json.dumps(bars))
days = sorted({datetime.fromtimestamp(b["t"] / 1000, ET).date().isoformat() for b in bars})
print(len(bars), "bars", days, p)
