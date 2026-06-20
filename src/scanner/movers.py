"""
Real-time intraday mover scanner.
Detects stocks with significant % change, volume surges, and price acceleration.
"""
import logging
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
import yfinance as yf
import pytz

from config.settings import ScannerConfig

logger = logging.getLogger(__name__)
ET = pytz.timezone("America/New_York")


class MoverType(Enum):
    SURGE = "급등"
    PLUNGE = "급락"
    NEUTRAL = "보합"


@dataclass
class StockQuote:
    ticker: str
    price: float
    prev_close: float
    open_price: float
    day_high: float
    day_low: float
    volume: int
    avg_volume: int
    market_cap: float
    change_pct: float              # % vs prev close
    change_from_open_pct: float    # % vs open (intraday move)
    volume_ratio: float            # current vol / avg vol
    mover_type: MoverType
    timestamp: datetime = field(default_factory=lambda: datetime.now(ET))

    @property
    def is_volume_surge(self) -> bool:
        return self.volume_ratio >= 1.5

    @property
    def urgency_score(self) -> float:
        """Combined score: magnitude × volume × recency."""
        mag = abs(self.change_pct)
        vol_boost = min(self.volume_ratio, 5.0) / 5.0
        return round(mag * (1 + vol_boost), 2)

    @property
    def signal_strength(self) -> str:
        s = self.urgency_score
        if s >= 8:
            return "★★★ 매우 강함"
        if s >= 5:
            return "★★  강함"
        if s >= 3:
            return "★   보통"
        return "    약함"


class MoverScanner:
    """
    Scans a watchlist for intraday movers using yfinance.
    Batches downloads for efficiency.
    """

    def __init__(self, config: ScannerConfig):
        self.config = config
        self._cache: Dict[str, StockQuote] = {}

    def scan(self) -> Tuple[List[StockQuote], List[StockQuote]]:
        """
        Returns (surges, plunges) sorted by urgency_score descending.
        """
        quotes = self._fetch_quotes(self.config.watchlist)
        surges = sorted(
            [q for q in quotes if q.mover_type == MoverType.SURGE],
            key=lambda q: q.urgency_score, reverse=True
        )
        plunges = sorted(
            [q for q in quotes if q.mover_type == MoverType.PLUNGE],
            key=lambda q: q.urgency_score, reverse=True
        )
        self._cache = {q.ticker: q for q in quotes}
        return surges[: self.config.top_n], plunges[: self.config.top_n]

    def get_all_quotes(self) -> List[StockQuote]:
        """Return cached quotes from last scan (or fetch fresh)."""
        if not self._cache:
            self.scan()
        return list(self._cache.values())

    def _fetch_quotes(self, tickers: List[str]) -> List[StockQuote]:
        results = []
        # yfinance batch download (1d, 1m resolution for intraday)
        try:
            batch = " ".join(tickers)
            raw = yf.download(
                tickers=batch,
                period="5d",
                interval="1d",
                group_by="ticker",
                auto_adjust=True,
                progress=False,
                threads=True,
            )
            info_map = self._fetch_info_batch(tickers)

            for ticker in tickers:
                try:
                    quote = self._build_quote(ticker, raw, info_map.get(ticker, {}))
                    if quote:
                        results.append(quote)
                except Exception as e:
                    logger.debug("Failed to build quote for %s: %s", ticker, e)

        except Exception as e:
            logger.warning("Batch download failed: %s — falling back to single fetch", e)
            results = self._fetch_quotes_single(tickers)

        return results

    def _build_quote(self, ticker: str, raw: pd.DataFrame, info: dict) -> Optional[StockQuote]:
        try:
            if len(self.config.watchlist) == 1:
                df = raw
            else:
                df = raw[ticker] if ticker in raw.columns.get_level_values(0) else None

            if df is None or df.empty or len(df) < 2:
                return None

            df = df.dropna(subset=["Close"])
            today = df.iloc[-1]
            yesterday = df.iloc[-2]

            price = float(today["Close"])
            prev_close = float(yesterday["Close"])
            open_price = float(today.get("Open", price))
            day_high = float(today.get("High", price))
            day_low = float(today.get("Low", price))
            volume = int(today.get("Volume", 0))

            # Average volume from last 20 sessions
            avg_volume = int(df["Volume"].tail(20).mean()) if "Volume" in df else 0
            volume_ratio = (volume / avg_volume) if avg_volume > 0 else 1.0

            change_pct = ((price - prev_close) / prev_close) * 100 if prev_close else 0
            change_from_open = ((price - open_price) / open_price) * 100 if open_price else 0

            market_cap = info.get("marketCap", 0) or 0

            if change_pct >= self.config.surge_threshold:
                mover_type = MoverType.SURGE
            elif change_pct <= self.config.plunge_threshold:
                mover_type = MoverType.PLUNGE
            else:
                mover_type = MoverType.NEUTRAL

            return StockQuote(
                ticker=ticker,
                price=price,
                prev_close=prev_close,
                open_price=open_price,
                day_high=day_high,
                day_low=day_low,
                volume=volume,
                avg_volume=avg_volume,
                market_cap=market_cap,
                change_pct=round(change_pct, 2),
                change_from_open_pct=round(change_from_open, 2),
                volume_ratio=round(volume_ratio, 2),
                mover_type=mover_type,
            )
        except Exception as e:
            logger.debug("_build_quote error for %s: %s", ticker, e)
            return None

    def _fetch_info_batch(self, tickers: List[str]) -> Dict[str, dict]:
        """Fetch market cap info for each ticker (best effort)."""
        results = {}
        for ticker in tickers:
            try:
                t = yf.Ticker(ticker)
                info = t.fast_info
                results[ticker] = {
                    "marketCap": getattr(info, "market_cap", 0) or 0,
                }
            except Exception:
                results[ticker] = {}
        return results

    def _fetch_quotes_single(self, tickers: List[str]) -> List[StockQuote]:
        results = []
        for ticker in tickers:
            try:
                t = yf.Ticker(ticker)
                hist = t.history(period="5d", interval="1d", auto_adjust=True)
                if hist.empty or len(hist) < 2:
                    continue
                hist = hist.dropna(subset=["Close"])
                today = hist.iloc[-1]
                yesterday = hist.iloc[-2]

                price = float(today["Close"])
                prev_close = float(yesterday["Close"])
                open_price = float(today.get("Open", price))
                day_high = float(today.get("High", price))
                day_low = float(today.get("Low", price))
                volume = int(today.get("Volume", 0))
                avg_volume = int(hist["Volume"].tail(20).mean()) if "Volume" in hist else 0
                volume_ratio = (volume / avg_volume) if avg_volume > 0 else 1.0

                change_pct = ((price - prev_close) / prev_close) * 100 if prev_close else 0
                change_from_open = ((price - open_price) / open_price) * 100 if open_price else 0

                info = {}
                try:
                    info = {"marketCap": getattr(t.fast_info, "market_cap", 0) or 0}
                except Exception:
                    pass

                if change_pct >= self.config.surge_threshold:
                    mover_type = MoverType.SURGE
                elif change_pct <= self.config.plunge_threshold:
                    mover_type = MoverType.PLUNGE
                else:
                    mover_type = MoverType.NEUTRAL

                results.append(StockQuote(
                    ticker=ticker,
                    price=price,
                    prev_close=prev_close,
                    open_price=open_price,
                    day_high=day_high,
                    day_low=day_low,
                    volume=volume,
                    avg_volume=avg_volume,
                    market_cap=info.get("marketCap", 0),
                    change_pct=round(change_pct, 2),
                    change_from_open_pct=round(change_from_open, 2),
                    volume_ratio=round(volume_ratio, 2),
                    mover_type=mover_type,
                ))
            except Exception as e:
                logger.debug("Single fetch failed for %s: %s", ticker, e)
        return results
