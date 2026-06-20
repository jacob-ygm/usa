"""
Polygon.io 기반 실시간 급등락 스캐너.
yfinance 대신 Polygon REST API를 사용합니다.

무료 플랜: 15분 지연 데이터
유료 플랜: 실시간 데이터

주요 엔드포인트:
  - /v2/snapshot/locale/us/markets/stocks/tickers  (배치 스냅샷)
  - /v2/aggs/ticker/{ticker}/prev                  (전일 OHLCV)
  - /v3/reference/tickers/{ticker}                 (기업 정보/시총)
"""
import logging
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, List, Optional, Tuple

import requests
import pytz

from config.settings import ScannerConfig
from src.scanner.movers import MoverType, StockQuote

logger = logging.getLogger(__name__)
ET = pytz.timezone("America/New_York")

BASE_URL = "https://api.polygon.io"


class PolygonClient:
    """Thin wrapper around Polygon REST API with rate-limit handling."""

    def __init__(self, api_key: str):
        if not api_key:
            raise ValueError("POLYGON_API_KEY가 설정되지 않았습니다. .env 파일을 확인하세요.")
        self.api_key = api_key
        self.session = requests.Session()
        self.session.params = {"apiKey": api_key}  # type: ignore[assignment]
        self._last_call = 0.0
        # 무료 플랜: 5 calls/min → 간격 12초 (여유 있게)
        # 유료 플랜: Unlimited → 0초
        self.min_interval = 1.0  # 보수적으로 1초

    def get(self, path: str, **params) -> dict:
        now = time.time()
        wait = self.min_interval - (now - self._last_call)
        if wait > 0:
            time.sleep(wait)

        url = f"{BASE_URL}{path}"
        try:
            resp = self.session.get(url, params=params, timeout=15)
            self._last_call = time.time()

            if resp.status_code == 429:
                logger.warning("Polygon rate limit hit — waiting 60s")
                time.sleep(60)
                resp = self.session.get(url, params=params, timeout=15)

            resp.raise_for_status()
            return resp.json()
        except requests.exceptions.HTTPError as e:
            logger.error("Polygon HTTP error %s for %s", resp.status_code, path)
            raise
        except Exception as e:
            logger.error("Polygon request failed: %s", e)
            raise

    def snapshot_batch(self, tickers: List[str]) -> List[dict]:
        """
        배치로 여러 종목 스냅샷을 가져옵니다.
        Polygon은 한 번에 250개까지 지원합니다.
        """
        results = []
        # 250개 단위로 청크
        chunk_size = 250
        for i in range(0, len(tickers), chunk_size):
            chunk = tickers[i : i + chunk_size]
            try:
                data = self.get(
                    "/v2/snapshot/locale/us/markets/stocks/tickers",
                    tickers=",".join(chunk),
                )
                results.extend(data.get("tickers", []))
            except Exception as e:
                logger.warning("Snapshot batch failed for chunk %d: %s", i, e)
        return results

    def snapshot_single(self, ticker: str) -> Optional[dict]:
        try:
            data = self.get(
                f"/v2/snapshot/locale/us/markets/stocks/tickers/{ticker}"
            )
            tickers = data.get("ticker")
            return tickers
        except Exception as e:
            logger.debug("Single snapshot failed for %s: %s", ticker, e)
            return None

    def prev_close(self, ticker: str) -> Optional[dict]:
        try:
            data = self.get(f"/v2/aggs/ticker/{ticker}/prev", adjusted=True)
            results = data.get("results", [])
            return results[0] if results else None
        except Exception:
            return None

    def ticker_details(self, ticker: str) -> dict:
        try:
            data = self.get(f"/v3/reference/tickers/{ticker}")
            return data.get("results", {})
        except Exception:
            return {}

    def grouped_daily(self, date: str = "2024-01-01") -> List[dict]:
        """전체 시장 일별 데이터 (gainers/losers 스캔용)."""
        try:
            data = self.get(
                f"/v2/aggs/grouped/locale/us/market/stocks/{date}",
                adjusted=True,
                include_otc=False,
            )
            return data.get("results", [])
        except Exception:
            return []

    def market_movers(self, direction: str = "gainers", include_otc: bool = False) -> List[dict]:
        """
        오늘 기준 상위 급등(gainers) / 급락(losers) 종목 가져오기.
        direction: "gainers" | "losers"
        """
        try:
            data = self.get(
                f"/v2/snapshot/locale/us/markets/stocks/{direction}",
                include_otc=str(include_otc).lower(),
            )
            return data.get("tickers", [])
        except Exception as e:
            logger.warning("market_movers failed (%s): %s", direction, e)
            return []


class PolygonMoverScanner:
    """
    Polygon.io 기반 급등락 스캐너.
    MoverScanner (yfinance)와 동일한 인터페이스를 제공합니다.
    """

    def __init__(self, config: ScannerConfig, api_key: str):
        self.config = config
        self.client = PolygonClient(api_key)
        self._cache: Dict[str, StockQuote] = {}

    # ------------------------------------------------------------------ #
    #  Public interface                                                     #
    # ------------------------------------------------------------------ #

    def scan(self) -> Tuple[List[StockQuote], List[StockQuote]]:
        """
        Returns (surges, plunges) sorted by urgency_score.
        Polygon gainers/losers 엔드포인트를 우선 사용하고,
        watchlist 스냅샷으로 보완합니다.
        """
        quotes = self._fetch_all()
        surges = sorted(
            [q for q in quotes if q.mover_type == MoverType.SURGE],
            key=lambda q: q.urgency_score, reverse=True,
        )
        plunges = sorted(
            [q for q in quotes if q.mover_type == MoverType.PLUNGE],
            key=lambda q: q.urgency_score, reverse=True,
        )
        self._cache = {q.ticker: q for q in quotes}
        return surges[: self.config.top_n], plunges[: self.config.top_n]

    def get_all_quotes(self) -> List[StockQuote]:
        if not self._cache:
            self.scan()
        return list(self._cache.values())

    # ------------------------------------------------------------------ #
    #  Internal fetch logic                                                #
    # ------------------------------------------------------------------ #

    def _fetch_all(self) -> List[StockQuote]:
        quotes_map: Dict[str, StockQuote] = {}

        # 1) Polygon 자체 gainers/losers (시장 전체 기준)
        for raw in self.client.market_movers("gainers"):
            q = self._parse_snapshot(raw)
            if q:
                quotes_map[q.ticker] = q

        for raw in self.client.market_movers("losers"):
            q = self._parse_snapshot(raw)
            if q:
                quotes_map[q.ticker] = q

        # 2) 관심 종목 watchlist 스냅샷으로 보완
        missing = [t for t in self.config.watchlist if t not in quotes_map]
        if missing:
            for raw in self.client.snapshot_batch(missing):
                q = self._parse_snapshot(raw)
                if q and q.ticker not in quotes_map:
                    quotes_map[q.ticker] = q

        return list(quotes_map.values())

    def _parse_snapshot(self, raw: dict) -> Optional[StockQuote]:
        """
        Polygon snapshot 응답 → StockQuote 변환.

        raw 구조:
        {
          "ticker": "AAPL",
          "todaysChangePerc": 1.23,
          "todaysChange": 2.34,
          "day": { "o", "h", "l", "c", "v", "vw" },
          "prevDay": { "o", "h", "l", "c", "v", "vw" },
          "lastTrade": { "p": price, ... },
          "min": { ... }
        }
        """
        try:
            ticker = raw.get("ticker", "")
            if not ticker:
                return None

            day = raw.get("day", {})
            prev_day = raw.get("prevDay", {})
            last_trade = raw.get("lastTrade", {})

            # 현재가: lastTrade 또는 day.c
            price = float(last_trade.get("p") or day.get("c") or 0)
            if price <= 0:
                return None

            prev_close = float(prev_day.get("c") or 0)
            if prev_close <= 0:
                return None

            open_price = float(day.get("o") or price)
            day_high = float(day.get("h") or price)
            day_low = float(day.get("l") or price)
            volume = int(day.get("v") or 0)
            prev_volume = int(prev_day.get("v") or 0)

            # 등락률: Polygon이 직접 제공
            change_pct = float(raw.get("todaysChangePerc") or 0)
            # 시가 대비 등락률
            change_from_open = ((price - open_price) / open_price * 100) if open_price > 0 else 0.0
            # 거래량 비율: 오늘 / 전일 (평균의 근사치)
            volume_ratio = (volume / prev_volume) if prev_volume > 0 else 1.0

            if change_pct >= self.config.surge_threshold:
                mover_type = MoverType.SURGE
            elif change_pct <= self.config.plunge_threshold:
                mover_type = MoverType.PLUNGE
            else:
                mover_type = MoverType.NEUTRAL

            return StockQuote(
                ticker=ticker,
                price=round(price, 2),
                prev_close=round(prev_close, 2),
                open_price=round(open_price, 2),
                day_high=round(day_high, 2),
                day_low=round(day_low, 2),
                volume=volume,
                avg_volume=prev_volume,  # 전일 거래량을 근사 평균으로 사용
                market_cap=0,            # 별도 호출 비용 절감을 위해 생략
                change_pct=round(change_pct, 2),
                change_from_open_pct=round(change_from_open, 2),
                volume_ratio=round(volume_ratio, 2),
                mover_type=mover_type,
                timestamp=datetime.now(ET),
            )
        except Exception as e:
            logger.debug("_parse_snapshot error: %s", e)
            return None

    def enrich_market_cap(self, quotes: List[StockQuote]) -> List[StockQuote]:
        """
        시총 정보를 추가로 가져옵니다 (API 호출 비용이 있어 선택적 사용).
        상위 N개에만 적용 권장.
        """
        for q in quotes:
            try:
                details = self.client.ticker_details(q.ticker)
                q.market_cap = details.get("market_cap") or 0
            except Exception:
                pass
        return quotes
