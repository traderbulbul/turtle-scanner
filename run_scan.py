"""Scheduled scan: downloads daily bars, scans the assets, writes a static web page (docs/index.html)
and sends Telegram and/or email alerts when something changes. Meant to run in GitHub Actions.

Usage:  python run_scan.py              normal run
        python run_scan.py --test-alert send a test message to every configured channel and exit
"""
import datetime as dt
import html
import json
import os
import smtplib
import sys
from email.message import EmailMessage
from pathlib import Path

import numpy as np
import pandas as pd
import requests
import yfinance as yf

from turtle_core import UNIVERSE, scan_asset, size_position

OUT = Path(os.environ.get("OUT_DIR", "docs"))
TIERS = [x.strip() for x in (os.environ.get("TIERS") or "robust").split(",") if x.strip()]
ENTRY_N, TRAIL_N, ATR_N, ATR_MULT, NEAR_PCT = 20, 10, 20, 2.0, 2.0
ACCOUNT = float(os.environ.get("ACCOUNT") or "100000")
RISK_PCT = float(os.environ.get("RISK_PCT") or "0.25") / 100
NOTIONAL_CAP = 2.0
SITE_URL = os.environ.get("SITE_URL") or ""
ALWAYS_DIGEST = (os.environ.get("ALWAYS_DIGEST") or "0") == "1"


# ----------------------------------------------------------------------------- notifications
def send_telegram(text):
    token, chat = os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    if not (token and chat):
        return False
    r = requests.post(f"https://api.telegram.org/bot{token}/sendMessage",
                      data={"chat_id": chat, "text": text[:4000], "disable_web_page_preview": "true"}, timeout=30)
    print("Telegram:", r.status_code)
    return r.ok


def send_email(subject, text):
    user, pw, to = os.environ.get("SMTP_USER"), os.environ.get("SMTP_PASS"), os.environ.get("EMAIL_TO")
    if not (user and pw and to):
        return False
    msg = EmailMessage()
    msg["Subject"], msg["From"], msg["To"] = subject, user, to
    msg.set_content(text)
    with smtplib.SMTP_SSL(os.environ.get("SMTP_HOST") or "smtp.gmail.com", int(os.environ.get("SMTP_PORT") or "465")) as s:
        s.login(user, pw)
        s.send_message(msg)
    print("Email sent to", to)
    return True


def notify(subject, text):
    sent = False
    for fn in (lambda: send_telegram(subject + "\n\n" + text), lambda: send_email(subject, text)):
        try:
            sent = fn() or sent
        except Exception as e:                       # one broken channel must not stop the others
            print("Notification error:", repr(e))
    if not sent:
        print("No notification channel configured or all failed. Message would have been:\n" + subject + "\n" + text)


# ----------------------------------------------------------------------------- data
def load_prices(tickers):
    raw = yf.download(list(tickers), period="2y", interval="1d", auto_adjust=True,
                      group_by="ticker", progress=False, threads=True)
    today = pd.Timestamp(dt.datetime.now(dt.timezone.utc).date())
    out = {}
    for t in tickers:
        try:
            df = raw[t][["Open", "High", "Low", "Close"]].dropna()
            df = df[df["Close"] > 0]
            if df.index.tz is not None:
                df.index = df.index.tz_localize(None)
            df = df[df.index.normalize() < today]    # complete daily bars only (drops a still-forming bar)
            if len(df) > 80:
                out[t] = df
        except Exception:
            pass
    return out


# ----------------------------------------------------------------------------- page
TEMPLATE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Turtle Breakout Scanner</title>
<style>
:root{--paper:#eef2f6;--card:#fff;--ink:#16222e;--mute:#5b6b7a;--line:#d3dce5;--good:#0e7a6b;--goodbg:#d9f0ea;--warn:#a56a00;--warnbg:#fbeccb;--info:#1d4f7a;--infobg:#dbe8f6;color-scheme:light dark}
@media (prefers-color-scheme:dark){:root{--paper:#0f1720;--card:#17222e;--ink:#e6edf3;--mute:#98a8b8;--line:#2a3947;--good:#4fd1b8;--goodbg:#12392f;--warn:#f0b955;--warnbg:#3d2f10;--info:#7db7e8;--infobg:#17324a}}
*{box-sizing:border-box}body{margin:0;background:var(--paper);color:var(--ink);font:16px/1.55 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
main{max-width:1100px;margin:0 auto;padding:24px 16px 56px}h1{font:700 clamp(1.5rem,4vw,2.2rem)/1.2 Georgia,serif;margin:0}
.sub{color:var(--mute);margin:6px 0 18px}.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:10px;margin:14px 0}
.card{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:12px 14px}.card b{display:block;font:700 1.7rem/1.1 Georgia,serif}.card span{color:var(--mute);font-size:.85rem}
.watch{border-left:4px solid var(--warn);background:var(--warnbg);padding:10px 14px;border-radius:0 8px 8px 0;margin:12px 0}
.calc{display:flex;flex-wrap:wrap;gap:12px;align-items:end;margin:14px 0}.calc label{font-size:.85rem;color:var(--mute);display:block}
.calc input{width:120px;padding:6px 8px;border:1px solid var(--line);border-radius:6px;background:var(--card);color:var(--ink);font:inherit}
.scroll{overflow-x:auto;border:1px solid var(--line);border-radius:8px;background:var(--card)}
table{border-collapse:collapse;width:100%;font-size:.9rem;font-variant-numeric:tabular-nums}th,td{padding:7px 10px;text-align:right;white-space:nowrap;border-bottom:1px solid var(--line)}
th:first-child,td:first-child{text-align:left}td:nth-child(2),th:nth-child(2){text-align:left}thead th{color:var(--mute);font-size:.8rem;font-weight:600}
.s{display:inline-block;border-radius:99px;padding:1px 9px;font-size:.78rem;font-weight:700}.s-ENTRY{background:var(--goodbg);color:var(--good)}.s-TRADE{background:var(--infobg);color:var(--info)}.s-NEAR{background:var(--warnbg);color:var(--warn)}.s-WATCH{color:var(--mute);border:1px solid var(--line)}
.fine{color:var(--mute);font-size:.85rem;max-width:80ch}
</style></head><body><main>
<h1>Turtle Breakout Scanner</h1>
<p class="sub">Last complete daily bar: <b>%%LASTBAR%%</b> &middot; page updated %%UPDATED%% UTC &middot; %%NSCAN%% assets scanned (%%TIERS%%)</p>
<div class="cards"><div class="card"><b>%%N_ENTRY%%</b><span>breakout triggered on last bar</span></div><div class="card"><b>%%N_TRADE%%</b><span>in trade</span></div><div class="card"><b>%%N_NEAR%%</b><span>near entry</span></div></div>
%%WATCH%%
<div class="calc"><div><label for="acct">Account size</label><input id="acct" type="number" value="%%ACCOUNT%%" min="0"></div>
<div><label for="risk">Risk per trade (%)</label><input id="risk" type="number" value="%%RISK%%" step="0.05" min="0"></div>
<div><label for="cap">Max position (x account)</label><input id="cap" type="number" value="2" step="0.5" min="0.5"></div></div>
<div class="scroll"><table><thead><tr><th>Status</th><th>Asset</th><th>Close</th><th>Buy above</th><th>To entry %</th><th>Stop now</th><th>Risk to stop %</th><th>Open R</th><th>Days</th><th>ATR %</th><th>Units at entry</th><th>Backtest PF</th></tr></thead><tbody>
%%ROWS%%
</tbody></table></div>
<p class="fine">Rules: buy above the highest high of the last 20 days; fixed stop 2 x ATR(20) below entry; trailing stop at the lowest low of the last 10 days; exit at the higher stop. Long only, one position per asset. &ldquo;Units at entry&rdquo; risks the chosen percentage between the buy level and the fixed stop. Open trades are rebuilt by replaying the rules over two years of data, so compare them with your actual fills.</p>
<p class="fine">Backtest (assets chosen on 2014&ndash;2020 data, traded 2021 to Dec 2026): about 13% a year, max drawdown about 9%, profit factor 1.74. These are backtest results from one market regime with some survivorship bias; real results will likely be lower. Not financial advice.</p>
</main>
<script>
function upd(){
  const acct=parseFloat(document.getElementById('acct').value)||0;
  const risk=(parseFloat(document.getElementById('risk').value)||0)/100;
  const cap=parseFloat(document.getElementById('cap').value)||2;
  document.querySelectorAll('tr[data-entry]').forEach(function(tr){
    const e=+tr.dataset.entry, s=+tr.dataset.stop, d=e-s, cell=tr.querySelector('.units');
    if(!(d>0&&e>0&&acct>0&&risk>0)){cell.textContent='';return;}
    let u=acct*risk/d; if(u*e>cap*acct){u=cap*acct/e;}
    cell.textContent=u>=100?Math.round(u).toLocaleString():u.toFixed(2);
  });
}
['acct','risk','cap'].forEach(function(id){document.getElementById(id).addEventListener('input',upd);});
upd();
</script></body></html>
"""
CLS = {"ENTRY TODAY": "ENTRY", "IN TRADE": "TRADE", "NEAR ENTRY": "NEAR", "WATCH": "WATCH"}
LABEL = {"ENTRY TODAY": "BREAKOUT", "IN TRADE": "IN TRADE", "NEAR ENTRY": "NEAR ENTRY", "WATCH": "WATCH"}


def fmt(v, f):
    return "" if v is None or (isinstance(v, float) and np.isnan(v)) else format(v, f)


def build_page(rows, last_bar):
    trs = []
    for r in rows:
        attrs = ""
        if r["status"] in ("NEAR ENTRY", "WATCH"):
            attrs = f' data-entry="{r["entry_level"]:.6f}" data-stop="{r["entry_level"] - ATR_MULT * r["atr"]:.6f}"'
        trs.append(
            f'<tr{attrs}><td><span class="s s-{CLS[r["status"]]}">{LABEL[r["status"]]}</span></td>'
            f'<td>{html.escape(r["ticker"])} <span class="fine">{html.escape(r["name"])}</span></td>'
            f'<td>{r["close"]:,.2f}</td><td>{r["entry_level"]:,.2f}</td><td>{r["dist_pct"]:+.2f}</td>'
            f'<td>{fmt(r["stop"], ",.2f")}</td><td>{fmt(r["risk_to_stop_pct"], ".2f")}</td>'
            f'<td>{fmt(r["open_R"], "+.2f")}</td><td>{fmt(r["days_held"], ".0f")}</td><td>{r["atr_pct"]:.2f}</td>'
            f'<td class="units"></td><td>{r["pf"]:.2f}</td></tr>')
    hot = [r for r in rows if r["status"] in ("ENTRY TODAY", "NEAR ENTRY")]
    watch = ""
    if hot:
        items = " &middot; ".join(f'<b>{html.escape(r["ticker"])}</b> buy above {r["entry_level"]:,.2f}' for r in hot)
        watch = f'<div class="watch"><b>Watch list:</b> {items}</div>'
    n = lambda s: sum(1 for r in rows if r["status"] == s)
    page = (TEMPLATE.replace("%%LASTBAR%%", str(last_bar.date()))
            .replace("%%UPDATED%%", dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M"))
            .replace("%%NSCAN%%", str(len(rows))).replace("%%TIERS%%", html.escape(", ".join(TIERS)))
            .replace("%%N_ENTRY%%", str(n("ENTRY TODAY"))).replace("%%N_TRADE%%", str(n("IN TRADE")))
            .replace("%%N_NEAR%%", str(n("NEAR ENTRY"))).replace("%%WATCH%%", watch)
            .replace("%%ACCOUNT%%", "100000")   # never publish your real account size.replace("%%RISK%%", f"{RISK_PCT * 100:g}")
            .replace("%%ROWS%%", "\n".join(trs)))
    return page


# ----------------------------------------------------------------------------- alerts
def units_text(r):
    z = size_position(ACCOUNT, RISK_PCT, r["entry_level"], r["entry_level"] - ATR_MULT * r["atr"], NOTIONAL_CAP)
    return f", size {z['units']:,.2f} units for {ACCOUNT:,.0f} at {RISK_PCT * 100:g}% risk" if z else ""


def build_alerts(rows, prev):
    first_run = prev is None
    prev = prev or {}
    trig, near, exits, stops = [], [], [], []
    for r in rows:
        t, old = r["ticker"], prev.get(r["ticker"], {})
        old_status, old_stop = old.get("status"), old.get("stop")
        if r["status"] == "ENTRY TODAY" and old_status != "ENTRY TODAY":
            trig.append(f" - {t} ({r['name']}): breakout triggered, entry about {r['entry_px']:,.2f}, "
                        f"stop {r['stop']:,.2f}. If you use buy-stop orders you may already be in.")
        elif r["status"] == "NEAR ENTRY" and old_status == "WATCH":
            near.append(f" - {t} ({r['name']}): place buy-stop above {r['entry_level']:,.2f} "
                        f"({r['dist_pct']:+.1f}% from close), stop {r['entry_level'] - ATR_MULT * r['atr']:,.2f}{units_text(r)}")
        elif old_status in ("IN TRADE", "ENTRY TODAY") and r["status"] in ("NEAR ENTRY", "WATCH"):
            exits.append(f" - {t} ({r['name']}): no longer in a trade (stop was hit). Last stop {old_stop}.")
        if r["status"] == "IN TRADE" and old_status in ("IN TRADE", "ENTRY TODAY") and old_stop is not None \
                and r["stop"] > float(old_stop) * 1.0001:
            stops.append(f" - {t}: raise stop to {r['stop']:,.2f} (was {float(old_stop):,.2f})")
    blocks = []
    for title, items in (("BREAKOUT TRIGGERED", trig), ("NEAR ENTRY (buy-stop candidates)", near),
                         ("EXITED", exits), ("TRAILING STOP UPDATES", stops)):
        if items:
            blocks.append(title + "\n" + "\n".join(items))
    digest = ""
    if first_run or ALWAYS_DIGEST:
        live = [r for r in rows if r["status"] != "WATCH"]
        digest = "CURRENT STATUS\n" + ("\n".join(f" - {r['ticker']}: {r['status'].lower()}" for r in live) or " - nothing active")
    return blocks, digest


# ----------------------------------------------------------------------------- main
def main():
    if "--test-alert" in sys.argv:
        notify("Turtle scanner test", "If you can read this, alerts are working.")
        return
    tickers = [t for t, v in UNIVERSE.items() if v[2] in TIERS]
    prices = load_prices(tickers)
    rows, missing = [], []
    for t in tickers:
        if t not in prices:
            missing.append(t)
            continue
        try:
            s, _ = scan_asset(prices[t], ENTRY_N, TRAIL_N, ATR_N, ATR_MULT, NEAR_PCT)
        except Exception:
            missing.append(t)
            continue
        name, grp, tier, pf = UNIVERSE[t]
        rows.append({"ticker": t, "name": name, "group": grp, "pf": pf, **s})
    if not rows:
        print("No data downloaded; leaving the previous page in place.")
        sys.exit(1)
    order = {"ENTRY TODAY": 0, "IN TRADE": 1, "NEAR ENTRY": 2, "WATCH": 3}
    rows.sort(key=lambda r: (order[r["status"]], r["dist_pct"]))
    last_bar = max(p.index[-1] for p in prices.values())

    OUT.mkdir(parents=True, exist_ok=True)
    state_file = OUT / "state.json"
    prev = None
    if state_file.exists():
        try:
            prev = json.loads(state_file.read_text())["assets"]
        except Exception:
            prev = None
    blocks, digest = build_alerts(rows, prev)

    (OUT / "index.html").write_text(build_page(rows, last_bar), encoding="utf-8")
    snap = [{k: (None if isinstance(v, float) and np.isnan(v) else v) for k, v in r.items()} for r in rows]
    (OUT / "scan.json").write_text(json.dumps({"last_bar": str(last_bar.date()), "missing": missing, "rows": snap}, indent=1, default=str))
    state_file.write_text(json.dumps({"last_bar": str(last_bar.date()), "assets": {
        r["ticker"]: {"status": r["status"], "stop": None if np.isnan(r["stop"]) else float(r["stop"])} for r in rows}}, indent=1))

    if blocks or digest:
        head = f"Turtle scanner - last bar {last_bar.date()}"
        body = "\n\n".join(blocks + ([digest] if digest else []))
        if SITE_URL:
            body += f"\n\n{SITE_URL}"
        notify(head, body)
    else:
        print("No changes worth an alert.")
    print(f"Scanned {len(rows)} assets; missing: {missing or 'none'}")


if __name__ == "__main__":
    main()
