"""XAUUSD M5 signal bot: engulfing candle inside an order block. Sends signals only."""
import json, os, sys, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone

SWING, LOOKBACK_OB, MAX_AGE, ATR_LEN, RR = 20, 5, 100, 14, 2.0
BAR = timedelta(minutes=5)
STATE = "last_sent.txt"

def fetch(url, data=None):
    try:
        with urllib.request.urlopen(url, data=data, timeout=30) as r:
            return json.load(r)
    except Exception as e:  # never print the URL: it holds the key/token
        sys.exit(f"Request failed: {type(e).__name__} {getattr(e, 'code', '')}")

def candles():
    q = urllib.parse.urlencode({"symbol": "XAU/USD", "interval": "5min", "outputsize": 500,
                                "timezone": "UTC", "apikey": os.environ["TWELVE_KEY"]})
    j = fetch("https://api.twelvedata.com/time_series?" + q)
    if "values" not in j:
        sys.exit(f"Data error: {j.get('message')}")
    now = datetime.now(timezone.utc)
    out = []
    for v in reversed(j["values"]):  # oldest first
        t = datetime.strptime(v["datetime"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
        if t + BAR <= now:           # closed candles only
            out.append((t, float(v["open"]), float(v["high"]), float(v["low"]), float(v["close"])))
    return out

def signals(bars):
    """Replay the candles and return [(close_time, message)] for every valid setup."""
    zones, out = [], []  # zone: (direction, low, high, created_index)
    for i in range(SWING, len(bars)):
        t, o, h, l, c = bars[i]
        _, po, ph, pl, pc = bars[i - 1]
        atr = sum(max(x[2] - x[3], abs(x[2] - p[4]), abs(x[3] - p[4]))
                  for p, x in zip(bars[i - ATR_LEN:i], bars[i - ATR_LEN + 1:i + 1])) / ATR_LEN
        # drop old zones and zones the price has closed through
        zones = [z for z in zones if i - z[3] <= MAX_AGE
                 and (c >= z[1] if z[0] == 1 else c <= z[2])]
        # engulfing candle that touched an existing zone
        for z in reversed(zones):
            d, lo, hi, _ = z
            engulf = (pc - po) * d < 0 and (c - o) * d > 0 and (c - po) * d >= 0 \
                and (pc - o) * d >= -0.05 * atr
            touched = min(l, pl) <= hi if d == 1 else max(h, ph) >= lo
            if engulf and touched:
                stop = min(lo, l, pl) - 0.2 * atr if d == 1 else max(hi, h, ph) + 0.2 * atr
                risk = abs(c - stop)
                out.append((t + BAR,
                    f"XAUUSD M5: {'BUY' if d == 1 else 'SELL'}\nOrder block + engulfing\n"
                    f"Zona: {lo:.2f} - {hi:.2f}\nNarx: {c:.2f}\nStop loss: {stop:.2f}\n"
                    f"Take profit: {c + d * risk * RR:.2f}\n"
                    f"Vaqt (Toshkent): {t + BAR + timedelta(hours=5):%d.%m %H:%M}\n"
                    "Bu avtomatik signal, moliyaviy maslahat emas."))
                zones.remove(z)  # one signal per zone
                break
        # new order block: this close breaks the recent high or low
        for d in (1, -1):
            window = bars[i - SWING:i]
            level = max(x[2] for x in window) if d == 1 else min(x[3] for x in window)
            if (c - level) * d > 0 and (pc - level) * d <= 0:
                for j in range(i - 1, i - 1 - LOOKBACK_OB, -1):
                    if (bars[j][4] - bars[j][1]) * d < 0:  # last opposite candle
                        zones.append((d, bars[j][3], bars[j][2], i))
                        break
    return out

def send(text):
    body = urllib.parse.urlencode({"chat_id": os.environ["TG_CHAT_ID"], "text": text}).encode()
    fetch(f"https://api.telegram.org/bot{os.environ['TG_TOKEN']}/sendMessage", body)

if __name__ == "__main__":
    bars = candles()
    if len(bars) < 200:
        sys.exit("Not enough data")
    if os.environ.get("TEST") == "true":
        send(f"Bot yangilandi (M5, order block + engulfing). XAUUSD: {bars[-1][4]:.2f}")
    else:
        try:
            last = datetime.fromisoformat(open(STATE).read().strip())
        except (OSError, ValueError):
            last = datetime.min.replace(tzinfo=timezone.utc)
        now = datetime.now(timezone.utc)
        for when, msg in signals(bars):
            # recent signals only (GitHub may run late), never the same one twice
            if when > last and now - when <= 3 * BAR:
                send(msg)
                open(STATE, "w").write(when.isoformat())
                last = when
        print("Checked", bars[-1][0])
