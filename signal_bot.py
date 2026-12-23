"""XAUUSD M15 signal bot: EMA 20/50 cross, ATR stop, Telegram message. Sends signals only."""
import json, os, sys, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone

FAST, SLOW, ATR_LEN, ATR_MULT, RR = 20, 50, 14, 2.0, 2.0
BAR = timedelta(minutes=15)

def fetch(url, data=None):
    try:
        with urllib.request.urlopen(url, data=data, timeout=30) as r:
            return json.load(r)
    except Exception as e:  # never print the URL: it holds the key/token
        sys.exit(f"Request failed: {type(e).__name__} {getattr(e, 'code', '')}")

def candles():
    q = urllib.parse.urlencode({"symbol": "XAU/USD", "interval": "15min", "outputsize": 500,
                                "timezone": "UTC", "apikey": os.environ["TWELVE_KEY"]})
    j = fetch("https://api.twelvedata.com/time_series?" + q)
    if "values" not in j:
        sys.exit(f"Data error: {j.get('message')}")
    now = datetime.now(timezone.utc)
    out = []
    for v in reversed(j["values"]):  # oldest first
        t = datetime.strptime(v["datetime"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
        if t + BAR <= now:           # closed candles only
            out.append((t, float(v["high"]), float(v["low"]), float(v["close"])))
    return out

def ema(values, n):
    k, out = 2 / (n + 1), [values[0]]
    for x in values[1:]:
        out.append(out[-1] + k * (x - out[-1]))
    return out

def signal(bars):
    closes = [b[3] for b in bars]
    f, s = ema(closes, FAST), ema(closes, SLOW)
    if f[-2] <= s[-2] and f[-1] > s[-1]:
        side, d = "BUY", 1
    elif f[-2] >= s[-2] and f[-1] < s[-1]:
        side, d = "SELL", -1
    else:
        return None
    tr = [max(h - l, abs(h - p[3]), abs(l - p[3]))
          for p, (_, h, l, _) in zip(bars[-ATR_LEN - 1:-1], bars[-ATR_LEN:])]
    stop = ATR_MULT * sum(tr) / ATR_LEN
    price = closes[-1]
    return (f"XAUUSD M15: {side}\nNarx: {price:.2f}\nStop loss: {price - d * stop:.2f}\n"
            f"Take profit: {price + d * stop * RR:.2f}\n"
            f"Sham yopilgan vaqt (UTC): {bars[-1][0] + BAR:%Y-%m-%d %H:%M}\n"
            "Bu avtomatik signal, moliyaviy maslahat emas.")

def send(text):
    body = urllib.parse.urlencode({"chat_id": os.environ["TG_CHAT_ID"], "text": text}).encode()
    fetch(f"https://api.telegram.org/bot{os.environ['TG_TOKEN']}/sendMessage", body)

if __name__ == "__main__":
    bars = candles()
    if len(bars) < 200:
        sys.exit("Not enough data")
    if os.environ.get("TEST") == "true":
        send(f"Bot ishlayapti. XAUUSD oxirgi narx: {bars[-1][3]:.2f}")
    elif datetime.now(timezone.utc) - (bars[-1][0] + BAR) < BAR:  # skip stale data
        msg = signal(bars)
        if msg:
            send(msg)
        print(msg or "No signal")
