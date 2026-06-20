"""
Global configuration and constants.
API 키는 .env 파일에서 로드합니다.
"""
import os
from dataclasses import dataclass, field
from typing import List

from dotenv import load_dotenv

load_dotenv()  # .env 파일 자동 로드


@dataclass
class ScannerConfig:
    # Minimum % change to flag as mover
    surge_threshold: float = 3.0        # +3% → 급등
    plunge_threshold: float = -3.0      # -3% → 급락
    # Volume surge: current vol > avg_vol * multiplier
    volume_multiplier: float = 2.0
    # Scan interval in seconds
    scan_interval: int = 60
    # Top N movers to display
    top_n: int = 15
    # Universe: broad market scan tickers (S&P500 sample + known movers)
    watchlist: List[str] = field(default_factory=lambda: [
        # Large cap
        "AAPL", "MSFT", "NVDA", "AMZN", "GOOGL", "META", "TSLA", "BRK-B",
        "JPM", "V", "UNH", "JNJ", "XOM", "WMT", "PG", "MA", "HD", "CVX",
        "MRK", "ABBV", "PEP", "KO", "AVGO", "LLY", "COST", "TMO", "MCD",
        # Tech/Growth
        "AMD", "INTC", "QCOM", "CRM", "ADBE", "NFLX", "PYPL", "UBER",
        "SNAP", "PINS", "TWLO", "ROKU", "PLTR", "COIN", "MSTR", "RBLX",
        "HOOD", "RIVN", "LCID", "NIO", "XPEV", "LI",
        # Financials
        "GS", "MS", "BAC", "C", "WFC", "AXP", "BLK", "SCHW", "COF",
        # Healthcare/Biotech
        "PFE", "MRNA", "BNTX", "GILD", "REGN", "BIIB", "BMY", "AMGN",
        # Energy
        "SLB", "HAL", "OXY", "DVN", "MPC", "VLO", "PSX",
        # ETFs
        "SPY", "QQQ", "IWM", "DIA", "ARKK", "SQQQ", "TQQQ", "SPXU",
        "GLD", "TLT", "HYG", "VXX",
    ])


@dataclass
class SentimentConfig:
    newsapi_key: str = field(default_factory=lambda: os.getenv("NEWSAPI_KEY", ""))
    articles_per_ticker: int = 5
    bullish_threshold: float = 0.2
    bearish_threshold: float = -0.2


@dataclass
class PolygonConfig:
    api_key: str = field(default_factory=lambda: os.getenv("POLYGON_API_KEY", ""))
    # 무료 플랜: 15분 지연. 유료 플랜: 실시간
    plan: str = "free"  # "free" | "paid"


@dataclass
class FOMCConfig:
    # Known 2025-2026 FOMC meeting dates (announcement day)
    meeting_dates: List[str] = field(default_factory=lambda: [
        "2025-01-29", "2025-03-19", "2025-05-07", "2025-06-18",
        "2025-07-30", "2025-09-17", "2025-11-07", "2025-12-17",
        "2026-01-28", "2026-03-18", "2026-04-29", "2026-06-17",
        "2026-07-29", "2026-09-16", "2026-11-04", "2026-12-16",
    ])
    # Days before/after FOMC to flag heightened volatility
    pre_fomc_days: int = 2
    post_fomc_days: int = 1
    # Time of announcement (ET)
    announcement_time: str = "14:00"


@dataclass
class AppConfig:
    scanner: ScannerConfig = field(default_factory=ScannerConfig)
    sentiment: SentimentConfig = field(default_factory=SentimentConfig)
    fomc: FOMCConfig = field(default_factory=FOMCConfig)
    polygon: PolygonConfig = field(default_factory=PolygonConfig)
    market_open: str = "09:30"
    market_close: str = "16:00"
    timezone: str = "America/New_York"


CONFIG = AppConfig()
