"""Core logic for the Turtle breakout scanner (no Streamlit imports, so it can be tested alone)."""
import numpy as np
import pandas as pd

# ticker: (name, group, tier, backtest profit factor 2014-2026 single-asset run)
# tier: "robust" = passed in-sample AND out-of-sample, "traded" = passed in-sample only, "other" = failed
UNIVERSE = {
    "BTC-USD": ("Bitcoin", "Crypto", "robust", 4.16), "ETH-USD": ("Ethereum", "Crypto", "robust", 3.54),
    "XRP-USD": ("XRP", "Crypto", "robust", 3.22), "AAPL": ("Apple", "Equities", "robust", 3.19),
    "^GSPC": ("S&P 500", "Indices", "robust", 2.64), "TSLA": ("Tesla", "Equities", "robust", 2.59),
    "NVDA": ("Nvidia", "Equities", "robust", 2.45), "SMH": ("Semiconductor ETF", "Equities", "robust", 2.42),
    "LLY": ("Eli Lilly", "Equities", "robust", 2.00), "^N225": ("Nikkei 225", "Indices", "robust", 1.91),
    "JPM": ("JPMorgan", "Equities", "robust", 1.89), "NFLX": ("Netflix", "Equities", "robust", 1.80),
    "XLK": ("Tech ETF", "Equities", "robust", 1.74), "ZS=F": ("Soybeans", "Commodities", "robust", 1.70),
    "ZC=F": ("Corn", "Commodities", "robust", 1.59), "MSFT": ("Microsoft", "Equities", "robust", 1.56),
    "^NDX": ("NASDAQ 100", "Indices", "robust", 1.53), "GC=F": ("Gold", "Commodities", "robust", 1.34),
    "XLE": ("Energy ETF", "Commodities", "robust", 1.31),
    "AMZN": ("Amazon", "Equities", "traded", 1.47), "^DJI": ("Dow Jones", "Indices", "traded", 1.70),
    "^RUT": ("Russell 2000", "Indices", "traded", 1.30), "GDX": ("Gold Miners ETF", "Commodities", "traded", 1.25),
    "TLT": ("20Y Treasury ETF", "FX and bonds", "traded", 1.21), "USDCAD=X": ("USD/CAD", "FX and bonds", "traded", 1.10),
    "SOL-USD": ("Solana", "Crypto", "other", 3.76), "AVGO": ("Broadcom", "Equities", "other", 1.71),
    "USO": ("Crude Oil ETF", "Commodities", "other", 1.57), "XLF": ("Financials ETF", "Equities", "other", 1.41),
    "USDJPY=X": ("USD/JPY", "FX and bonds", "other", 1.29), "HG=F": ("Copper", "Commodities", "other", 1.24),
    "CC=F": ("Cocoa", "Commodities", "other", 1.16), "GOOGL": ("Alphabet", "Equities", "other", 1.13),
    "SI=F": ("Silver", "Commodities", "other", 1.12), "KC=F": ("Coffee", "Commodities", "other", 1.12),
    "META": ("Meta", "Equities", "other", 1.12), "XOM": ("Exxon", "Commodities", "other", 1.04),
    "EEM": ("Emerging Markets ETF", "Indices", "other", 1.01), "^GDAXI": ("DAX", "Indices", "other", 1.01),
    "DX-Y.NYB": ("US Dollar Index", "FX and bonds", "other", 0.95), "PL=F": ("Platinum", "Commodities", "other", 0.92),
    "ZW=F": ("Wheat", "Commodities", "other", 0.88), "SB=F": ("Sugar", "Commodities", "other", 0.80),
    "USDCHF=X": ("USD/CHF", "FX and bonds", "other", 0.80), "NG=F": ("Natural Gas", "Commodities", "other", 0.72),
    "GBPUSD=X": ("GBP/USD", "FX and bonds", "other", 0.60), "EURUSD=X": ("EUR/USD", "FX and bonds", "other", 0.57),
    "AUDUSD=X": ("AUD/USD", "FX and bonds", "other", 0.56),
}


def true_range(df):
    c = df["Close"].shift()
    return pd.concat([df["High"] - df["Low"], (df["High"] - c).abs(), (df["Low"] - c).abs()], axis=1).max(axis=1)


def simulate(df, entry_n=20, trail_n=10, atr_n=20, atr_mult=2.0):
    """Run the Turtle rules over daily bars (same logic as the backtest).
    Returns (closed_trades_df, open_position_or_None)."""
    o, h, l = df["Open"].values, df["High"].values, df["Low"].values
    atr = true_range(df).rolling(atr_n).mean().shift(1).values
    hiE = df["High"].rolling(entry_n).max().shift(1).values
    loT = df["Low"].rolling(trail_n).min().shift(1).values
    idx, n = df.index, len(df)
    trades, pos = [], None

    def close(i, px):
        nonlocal pos
        risk = pos["entry"] - pos["fixed"]
        trades.append(dict(date_in=pos["date"], date_out=idx[i], entry=pos["entry"], exit=px,
                           R=(px - pos["entry"]) / risk if risk > 0 else np.nan))
        pos = None

    for i in range(max(entry_n, trail_n, atr_n) + 1, n):
        if pos is not None:
            stop = max(pos["fixed"], loT[i])
            if o[i] <= stop:
                close(i, o[i])
            elif l[i] <= stop:
                close(i, stop)
        if pos is None and h[i] > hiE[i] and atr[i] > 0:
            entry = max(o[i], hiE[i])
            pos = dict(i=i, date=idx[i], entry=entry, fixed=entry - atr_mult * atr[i])
            if l[i] <= pos["fixed"]:          # same-day stop-out (pessimistic, as in the backtest)
                close(i, pos["fixed"])
    return pd.DataFrame(trades), pos


def scan_asset(df, entry_n=20, trail_n=10, atr_n=20, atr_mult=2.0, near_pct=2.0):
    """Current state of one asset as of the latest bar."""
    trades, pos = simulate(df, entry_n, trail_n, atr_n, atr_mult)
    n = len(df)
    close = float(df["Close"].iloc[-1])
    atr_now = float(true_range(df).rolling(atr_n).mean().iloc[-1])      # includes latest bar
    next_entry = float(df["High"].iloc[-entry_n:].max())                # level for the next session
    trail_next = float(df["Low"].iloc[-trail_n:].min())
    out = dict(close=close, atr=atr_now, atr_pct=atr_now / close * 100, sim_trades=len(trades),
               sim_win=(trades["R"] > 0).mean() * 100 if len(trades) else np.nan,
               sim_avg_R=trades["R"].mean() if len(trades) else np.nan,
               entry_level=next_entry, dist_pct=(next_entry / close - 1) * 100,
               entry_px=np.nan, fixed_stop=np.nan, stop=np.nan, risk_to_stop_pct=np.nan,
               open_R=np.nan, days_held=np.nan)
    if pos is not None:
        stop = max(pos["fixed"], trail_next)
        risk = pos["entry"] - pos["fixed"]
        out.update(status="ENTRY TODAY" if pos["i"] == n - 1 else "IN TRADE",
                   entry_px=pos["entry"], fixed_stop=pos["fixed"], stop=stop,
                   risk_to_stop_pct=(close - stop) / close * 100,
                   open_R=(close - pos["entry"]) / risk if risk > 0 else np.nan,
                   days_held=n - 1 - pos["i"])
    else:
        out["status"] = "NEAR ENTRY" if out["dist_pct"] <= near_pct else "WATCH"
    return out, trades


def size_position(account, risk_pct, entry, stop, notional_cap=2.0):
    """Units so that a stop-out loses risk_pct of the account; notional capped at notional_cap x account."""
    dist = entry - stop
    if not (dist > 0 and entry > 0):
        return None
    units = account * risk_pct / dist
    notional = units * entry
    cap = notional_cap * account
    if notional > cap:
        units, notional = cap / entry, cap
    return dict(units=units, notional=notional, risk_pct=units * dist / account * 100)
