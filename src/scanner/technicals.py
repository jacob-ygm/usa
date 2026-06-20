"""
Technical indicator helpers for intraday analysis.
RSI, VWAP, Bollinger Bands computed from yfinance OHLCV data.
"""
import numpy as np
import pandas as pd


def compute_rsi(closes: pd.Series, period: int = 14) -> float:
    if len(closes) < period + 1:
        return 50.0
    delta = closes.diff().dropna()
    gain = delta.clip(lower=0).rolling(period).mean()
    loss = (-delta.clip(upper=0)).rolling(period).mean()
    rs = gain / loss.replace(0, np.nan)
    rsi = 100 - (100 / (1 + rs))
    return float(rsi.iloc[-1]) if not rsi.empty else 50.0


def compute_vwap(df: pd.DataFrame) -> float:
    """Intraday VWAP from OHLCV dataframe."""
    if df.empty or "Volume" not in df.columns:
        return 0.0
    typical = (df["High"] + df["Low"] + df["Close"]) / 3
    vol = df["Volume"].replace(0, np.nan)
    vwap = (typical * vol).cumsum() / vol.cumsum()
    return float(vwap.iloc[-1]) if not vwap.empty else 0.0


def compute_bollinger(closes: pd.Series, period: int = 20) -> dict:
    if len(closes) < period:
        mid = float(closes.iloc[-1])
        return {"upper": mid, "mid": mid, "lower": mid, "pct_b": 0.5}
    sma = closes.rolling(period).mean().iloc[-1]
    std = closes.rolling(period).std().iloc[-1]
    upper = sma + 2 * std
    lower = sma - 2 * std
    price = closes.iloc[-1]
    pct_b = (price - lower) / (upper - lower) if (upper - lower) > 0 else 0.5
    return {
        "upper": round(float(upper), 2),
        "mid": round(float(sma), 2),
        "lower": round(float(lower), 2),
        "pct_b": round(float(pct_b), 3),
    }


def compute_momentum(closes: pd.Series, period: int = 10) -> float:
    """Rate of change (%) over period."""
    if len(closes) < period + 1:
        return 0.0
    roc = ((closes.iloc[-1] - closes.iloc[-period - 1]) / closes.iloc[-period - 1]) * 100
    return round(float(roc), 2)
