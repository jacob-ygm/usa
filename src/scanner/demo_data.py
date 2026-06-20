"""
Demo/mock data for environments where yfinance is network-blocked.
Simulates realistic intraday mover data based on 2026-06-20 scenario.
"""
from datetime import datetime
from src.scanner.movers import StockQuote, MoverType
import pytz

ET = pytz.timezone("America/New_York")


def get_demo_quotes() -> list[StockQuote]:
    """
    Simulated intraday movers for 2026-06-20 (NFP 발표일).
    Prices reflect a scenario where NFP > 예상 → 금리 상승 우려 → 성장주 하락, 에너지 강세.
    """
    ts = datetime.now(ET)
    data = [
        # 급등 종목 (surges) — NFP 호조 → 에너지, 금융주 강세
        ("XOM",  118.40, 109.80, 110.20, 119.50, 108.90,  48_000_000, 24_000_000, 4.68e11,  +7.83, +7.40, 2.0, MoverType.SURGE),
        ("CVX",   98.30,  91.20,  91.80,  99.10,  90.50,  38_000_000, 19_000_000, 2.95e11,  +7.78, +7.08, 2.0, MoverType.SURGE),
        ("JPM",  224.50, 210.80, 211.00, 225.80, 210.20,  22_000_000, 10_000_000, 6.48e11,  +6.48, +6.40, 2.2, MoverType.SURGE),
        ("GS",   498.20, 470.00, 471.50, 500.10, 469.80,  5_200_000,  2_800_000,  1.64e11,  +5.99, +5.65, 1.86, MoverType.SURGE),
        ("MS",   128.40, 121.30, 121.80, 129.50, 121.00,  14_500_000, 7_200_000,  2.10e11,  +5.85, +5.42, 2.01, MoverType.SURGE),
        ("SLB",   56.80,  53.90,  54.10,  57.20,  53.50,  18_000_000, 9_500_000,  8.20e10,  +5.38, +4.99, 1.89, MoverType.SURGE),
        ("OXY",   68.40,  65.10,  65.40,  69.00,  64.80,  25_000_000, 13_000_000, 6.15e10,  +5.07, +4.59, 1.92, MoverType.SURGE),
        ("BAC",   47.80,  45.60,  45.80,  48.10,  45.40,  65_000_000, 32_000_000, 3.75e11,  +4.82, +4.37, 2.03, MoverType.SURGE),
        ("C",     81.20,  77.60,  77.90,  81.70,  77.20,  32_000_000, 15_500_000, 1.56e11,  +4.64, +4.24, 2.06, MoverType.SURGE),
        ("WFC",   80.50,  77.20,  77.50,  81.10,  77.00,  28_000_000, 14_000_000, 2.88e11,  +4.27, +3.87, 2.0,  MoverType.SURGE),

        # 급락 종목 (plunges) — 고금리 우려 → 기술·성장주, 채권 대리 하락
        ("NVDA",  128.60, 142.10, 141.80, 142.50, 127.80, 95_000_000, 44_000_000, 3.14e12,  -9.50, -9.31, 2.16, MoverType.PLUNGE),
        ("AMD",    174.30, 190.50, 190.20, 191.00, 173.90, 55_000_000, 28_000_000, 2.83e11,  -8.50, -8.36, 1.96, MoverType.PLUNGE),
        ("TSLA",   295.40, 321.80, 321.20, 322.80, 294.60, 88_000_000, 43_000_000, 9.44e11,  -8.20, -8.04, 2.05, MoverType.PLUNGE),
        ("COIN",   288.50, 311.20, 310.80, 312.00, 287.90, 18_000_000, 8_500_000,  6.92e10,  -7.30, -7.17, 2.12, MoverType.PLUNGE),
        ("ARKK",   58.40,  62.90,  62.70,  63.10,  58.10, 42_000_000, 20_000_000, 0,         -7.16, -6.86, 2.1,  MoverType.PLUNGE),
        ("PLTR",   98.20, 105.20, 104.90, 105.50,  97.80, 68_000_000, 34_000_000, 2.21e11,  -6.65, -6.39, 2.0,  MoverType.PLUNGE),
        ("MSTR",  428.60, 458.10, 457.80, 459.00, 427.90, 12_000_000, 5_800_000,  8.25e10,  -6.45, -6.39, 2.07, MoverType.PLUNGE),
        ("MRNA",   68.40,  72.90,  72.70,  73.10,  68.10, 22_000_000, 10_800_000, 2.71e10,  -6.17, -5.91, 2.04, MoverType.PLUNGE),
        ("TLT",    88.50,  93.80,  93.60,  94.00,  88.20, 85_000_000, 40_000_000, 0,         -5.65, -5.45, 2.13, MoverType.PLUNGE),
        ("SNAP",   12.80,  13.55,  13.50,  13.60,  12.70, 58_000_000, 28_000_000, 2.13e10,  -5.54, -5.19, 2.07, MoverType.PLUNGE),
    ]

    quotes = []
    for row in data:
        (ticker, price, prev_close, open_p, high, low,
         volume, avg_vol, cap, chg_pct, chg_open, vol_ratio, mtype) = row
        quotes.append(StockQuote(
            ticker=ticker,
            price=price,
            prev_close=prev_close,
            open_price=open_p,
            day_high=high,
            day_low=low,
            volume=volume,
            avg_volume=avg_vol,
            market_cap=cap,
            change_pct=round(chg_pct, 2),
            change_from_open_pct=round(chg_open, 2),
            volume_ratio=round(vol_ratio, 2),
            mover_type=mtype,
            timestamp=ts,
        ))
    return quotes
