"""Turtle Breakout Scanner - Streamlit app. Run locally:  streamlit run app.py"""
import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
import yfinance as yf

from turtle_core import UNIVERSE, scan_asset, size_position

st.set_page_config(page_title="Turtle Breakout Scanner", page_icon="🐢", layout="wide")


def stretch(fn, *args, **kwargs):
    """Full-width helper that works across Streamlit versions."""
    try:
        return fn(*args, width="stretch", **kwargs)
    except TypeError:
        return fn(*args, use_container_width=True, **kwargs)


@st.cache_data(ttl=1800, show_spinner=False)
def load_prices(tickers: tuple, period: str = "2y"):
    raw = yf.download(list(tickers), period=period, interval="1d", auto_adjust=True,
                      group_by="ticker", progress=False, threads=True)
    out = {}
    for t in tickers:
        try:
            df = raw[t][["Open", "High", "Low", "Close"]].dropna()
            df = df[df["Close"] > 0]
            if len(df) > 80:
                out[t] = df
        except Exception:
            pass
    return out


# ------------------------------------------------------------------ sidebar
st.sidebar.header("Scanner settings")
universe_choice = st.sidebar.radio(
    "Assets to scan",
    ["Robust (19): passed in and out of sample", "Traded set (25)", "All 48 tested"], index=0)
tiers = {"Robust (19): passed in and out of sample": ["robust"],
         "Traded set (25)": ["robust", "traded"],
         "All 48 tested": ["robust", "traded", "other"]}[universe_choice]
tickers = tuple(t for t, v in UNIVERSE.items() if v[2] in tiers)

st.sidebar.subheader("Position sizing")
account = st.sidebar.number_input("Account size", min_value=1000.0, value=100000.0, step=1000.0)
risk_pct = st.sidebar.number_input("Risk per trade (%)", min_value=0.05, max_value=2.0, value=0.25, step=0.05) / 100
notional_cap = st.sidebar.number_input("Max position size (x account)", min_value=0.5, max_value=5.0, value=2.0, step=0.5)

with st.sidebar.expander("Strategy parameters (tested defaults)"):
    entry_n = st.number_input("Breakout days (highest high)", 5, 100, 20)
    trail_n = st.number_input("Trailing stop days (lowest low)", 3, 50, 10)
    atr_n = st.number_input("ATR days", 5, 50, 20)
    atr_mult = st.number_input("Fixed stop (x ATR)", 0.5, 5.0, 2.0, step=0.5)
    near_pct = st.number_input("'Near entry' within (%)", 0.5, 10.0, 2.0, step=0.5)

if st.sidebar.button("Refresh data"):
    st.cache_data.clear()
    st.rerun()

# ------------------------------------------------------------------ data + scan
st.title("🐢 Turtle Breakout Scanner")
with st.spinner("Downloading daily prices..."):
    prices = load_prices(tickers)

rows, details, missing = [], {}, []
for t in tickers:
    if t not in prices:
        missing.append(t)
        continue
    try:
        s, trades = scan_asset(prices[t], entry_n, trail_n, atr_n, atr_mult, near_pct)
    except Exception:
        missing.append(t)
        continue
    name, grp, tier, pf = UNIVERSE[t]
    units = notional_pct = np.nan
    if s["status"] in ("NEAR ENTRY", "WATCH"):
        z = size_position(account, risk_pct, s["entry_level"], s["entry_level"] - atr_mult * s["atr"], notional_cap)
        if z:
            units, notional_pct = z["units"], z["notional"] / account * 100
    details[t] = (s, trades)
    rows.append({"Ticker": t, "Asset": name, "Group": grp, "Tier": tier, "Status": s["status"],
                 "Close": s["close"], "Buy above": s["entry_level"], "To entry %": s["dist_pct"],
                 "Stop now": s["stop"], "Risk to stop %": s["risk_to_stop_pct"], "Open R": s["open_R"],
                 "Days in trade": s["days_held"], "ATR %": s["atr_pct"],
                 "Units at entry": units, "Position % acct": notional_pct, "Backtest PF": pf})

if not rows:
    st.error("No price data came back from Yahoo Finance. Try 'Refresh data' in a minute.")
    st.stop()

df = pd.DataFrame(rows)
order = {"ENTRY TODAY": 0, "IN TRADE": 1, "NEAR ENTRY": 2, "WATCH": 3}
df["_o"] = df["Status"].map(order)
df = df.sort_values(["_o", "To entry %"]).drop(columns="_o").reset_index(drop=True)
last_bar = max(p.index[-1] for p in prices.values())
st.caption(f"Latest daily bar: {last_bar.date()} (Yahoo Finance, auto-adjusted). A bar dated today may still be forming, "
           f"so 'ENTRY TODAY' can change before the close. Not financial advice.")

c1, c2, c3, c4 = st.columns(4)
c1.metric("Entry today", int((df.Status == "ENTRY TODAY").sum()))
c2.metric("In trade", int((df.Status == "IN TRADE").sum()))
c3.metric("Near entry", int((df.Status == "NEAR ENTRY").sum()))
c4.metric("Scanned", len(df))
if missing:
    st.warning("No data for: " + ", ".join(missing))

hot = df[df.Status.isin(["ENTRY TODAY", "NEAR ENTRY"])]
if len(hot):
    st.success("**Watch list:** " + " | ".join(
        f"{r.Ticker} ({r.Status.lower()}, buy above {r['Buy above']:,.2f})" for _, r in hot.iterrows()))

tab_scan, tab_chart, tab_rules = st.tabs(["Scanner", "Chart and trades", "Rules and tested stats"])

# ------------------------------------------------------------------ scanner table
with tab_scan:
    colors = {"ENTRY TODAY": "background-color:#d9f0ea;color:#0e7a6b;font-weight:700",
              "IN TRADE": "background-color:#dbe8f6;color:#1d4f7a;font-weight:700",
              "NEAR ENTRY": "background-color:#fbeccb;color:#a56a00;font-weight:700",
              "WATCH": "color:#7a8794"}
    styler = df.style.format({"Close": "{:,.2f}", "Buy above": "{:,.2f}", "To entry %": "{:+.2f}",
                              "Stop now": "{:,.2f}", "Risk to stop %": "{:.2f}", "Open R": "{:+.2f}",
                              "Days in trade": "{:.0f}", "ATR %": "{:.2f}", "Units at entry": "{:,.2f}",
                              "Position % acct": "{:.0f}", "Backtest PF": "{:.2f}"}, na_rep="")
    cell_style = getattr(styler, "map", None) or styler.applymap
    styler = cell_style(lambda v: colors.get(v, ""), subset=["Status"])
    stretch(st.dataframe, styler, hide_index=True, height=min(900, 40 + 35 * len(df)))
    st.download_button("Download table (CSV)", df.to_csv(index=False), "turtle_scan.csv", "text/csv")
    st.caption(f"'Units at entry' risks {risk_pct*100:.2f}% of the account between the buy level and a "
               f"{atr_mult:g} x ATR stop, capped at {notional_cap:g}x the account. 'Stop now' is the higher of the "
               f"fixed stop and the {trail_n}-day low for open trades. Open positions are re-created by replaying the rules "
               f"over the last 2 years, so check them against your actual fills.")

# ------------------------------------------------------------------ chart + trades
with tab_chart:
    pick = st.selectbox("Asset", list(df.Ticker), format_func=lambda t: f"{t}  -  {UNIVERSE[t][0]}")
    d = prices[pick]
    s, trades = details[pick]
    w = d.tail(160)
    hiE = d["High"].rolling(entry_n).max().shift(1).reindex(w.index)
    loT = d["Low"].rolling(trail_n).min().shift(1).reindex(w.index)
    fig = go.Figure(go.Candlestick(x=w.index, open=w.Open, high=w.High, low=w.Low, close=w.Close, name="Price"))
    fig.add_trace(go.Scatter(x=w.index, y=hiE, name=f"{entry_n}-day high (entry)", line=dict(color="#0e7a6b", width=1.2)))
    fig.add_trace(go.Scatter(x=w.index, y=loT, name=f"{trail_n}-day low (trail)", line=dict(color="#a56a00", width=1.2)))
    fig.add_hline(y=s["entry_level"], line_dash="dot", line_color="#0e7a6b", annotation_text="buy above")
    if s["status"] in ("IN TRADE", "ENTRY TODAY"):
        fig.add_hline(y=s["entry_px"], line_dash="dash", line_color="#1d4f7a", annotation_text="entry")
        fig.add_hline(y=s["stop"], line_dash="dash", line_color="#a3302a", annotation_text="stop now")
    fig.update_layout(height=520, xaxis_rangeslider_visible=False, margin=dict(l=10, r=10, t=30, b=10),
                      legend=dict(orientation="h", y=1.05))
    stretch(st.plotly_chart, fig)
    st.markdown(f"**{UNIVERSE[pick][0]}**: status **{s['status']}**, ATR {s['atr_pct']:.2f}% of price. "
                f"Replay over the last 2 years: {s['sim_trades']} trades, win rate "
                f"{(s['sim_win'] if s['sim_trades'] else 0):.0f}%, average {(s['sim_avg_R'] if s['sim_trades'] else 0):+.2f} R.")
    if len(trades):
        t = trades.tail(15).iloc[::-1].copy()
        t["date_in"] = pd.to_datetime(t["date_in"]).dt.date
        t["date_out"] = pd.to_datetime(t["date_out"]).dt.date
        stretch(st.dataframe, t.rename(columns={"date_in": "Entry date", "date_out": "Exit date", "entry": "Entry",
                                                "exit": "Exit", "R": "R"}).round(2), hide_index=True)

# ------------------------------------------------------------------ rules
with tab_rules:
    st.markdown(f"""
### Rules (long only, daily bars)
1. **Entry:** buy when price trades above the highest high of the previous {entry_n} days (at the open if it gaps above).
2. **Fixed stop:** {atr_mult:g} x ATR({atr_n}) below entry. It never moves.
3. **Trailing stop:** lowest low of the previous {trail_n} days, recalculated daily.
4. **Exit:** at whichever stop is higher. One position per asset, no adding.
5. **Size:** risk {risk_pct*100:.2f}% of the account between entry and the fixed stop.

### Tested results (backtest, assets chosen on 2014-2020 data, traded 2021 to Dec 2026)
| Metric | Result |
|---|---|
| CAGR | about 13% |
| Max drawdown | about -8.8% |
| Profit factor | 1.74 over 984 trades (about 166 a year) |
| Worst day | -4.2% |
| Simulated chance of passing a 2-step eval (+10%, +5%; 5% daily and 10% max loss) | about 81% |
| With costs doubled | CAGR 9.3%, drawdown -10.8%, pass chance 69% |

The 'robust' tier means an asset had a profit factor of at least 1.2 and positive expectancy in both 2014-2020 and 2021-2026.

**Limits:** these are backtest results from one market regime, using daily bars, and some single stocks were chosen from today's winners
(survivorship bias). Real results will likely be lower. The backtest ran with no cap on open positions, so a full signal day can
mean many simultaneous trades; use the sizing column and your firm's limits. Forward-test on a demo account before risking real money.
""")
