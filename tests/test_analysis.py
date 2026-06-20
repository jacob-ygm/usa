"""
Unit tests for analysis engine and event calendar (no network calls).
"""
import sys
import os
from datetime import date, datetime
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config.settings import CONFIG, FOMCConfig
from src.scanner.movers import MoverType, StockQuote
from src.sentiment.analyzer import SentimentResult
from src.events.calendar import EventCalendar, FOMCAnalyzer
from src.analysis.engine import AnalysisEngine, SignalType


def make_quote(ticker="AAPL", chg=5.0, vol_ratio=3.0, price=180.0) -> StockQuote:
    return StockQuote(
        ticker=ticker,
        price=price,
        prev_close=price / (1 + chg / 100),
        open_price=price * 0.99,
        day_high=price * 1.02,
        day_low=price * 0.97,
        volume=int(1e7 * vol_ratio),
        avg_volume=int(1e7),
        market_cap=2.8e12,
        change_pct=chg,
        change_from_open_pct=chg * 0.6,
        volume_ratio=vol_ratio,
        mover_type=MoverType.SURGE if chg > 0 else MoverType.PLUNGE,
    )


def make_sentiment(score=0.3, articles=5) -> SentimentResult:
    return SentimentResult(
        ticker="AAPL",
        avg_score=score,
        article_count=articles,
        bullish_count=int(articles * 0.6),
        bearish_count=int(articles * 0.2),
        neutral_count=int(articles * 0.2),
        top_articles=[],
    )


def test_strong_buy_signal():
    calendar = EventCalendar(CONFIG.fomc)
    engine = AnalysisEngine(calendar)
    q = make_quote(chg=8.0, vol_ratio=5.0)
    s = make_sentiment(score=0.4)
    sig = engine.analyze(q, s)
    assert sig.signal in (SignalType.STRONG_BUY, SignalType.BUY)
    assert sig.confidence > 70


def test_strong_sell_signal():
    calendar = EventCalendar(CONFIG.fomc)
    engine = AnalysisEngine(calendar)
    q = make_quote(chg=-8.0, vol_ratio=5.0)
    s = make_sentiment(score=-0.4)
    sig = engine.analyze(q, s)
    assert sig.signal in (SignalType.STRONG_SELL, SignalType.SELL)
    assert sig.confidence < 35


def test_no_sentiment_neutral():
    calendar = EventCalendar(CONFIG.fomc)
    engine = AnalysisEngine(calendar)
    q = make_quote(chg=1.0, vol_ratio=0.8)
    q.mover_type = MoverType.NEUTRAL
    sig = engine.analyze(q, None)
    assert sig.signal in (SignalType.WATCH, SignalType.AVOID, SignalType.BUY)


def test_fomc_rate_estimate():
    analyzer = FOMCAnalyzer(CONFIG.fomc)
    rate = analyzer.get_current_rate()
    assert 0 <= rate <= 10


def test_fomc_status_today():
    calendar = EventCalendar(CONFIG.fomc)
    ctx = calendar.get_fomc_context()
    assert "current_rate_est" in ctx
    assert "volatility_level" in ctx
    assert "notes" in ctx


def test_today_events():
    calendar = EventCalendar(CONFIG.fomc)
    events = calendar.get_today()
    # Just checks it returns a list (may or may not have events)
    assert isinstance(events, list)


def test_upcoming_events():
    calendar = EventCalendar(CONFIG.fomc)
    events = calendar.get_upcoming(14)
    assert isinstance(events, list)
    for e in events:
        assert e.days_until >= 0


def test_signal_confidence_bar():
    calendar = EventCalendar(CONFIG.fomc)
    engine = AnalysisEngine(calendar)
    q = make_quote(chg=5.0, vol_ratio=2.0)
    sig = engine.analyze(q)
    bar = sig.confidence_bar
    assert len(bar) == 10
    assert all(c in ("█", "░") for c in bar)


def test_rank_opportunities():
    calendar = EventCalendar(CONFIG.fomc)
    engine = AnalysisEngine(calendar)
    quotes = [make_quote("AAPL", 8.0, 5.0), make_quote("TSLA", 3.0, 1.2)]
    signals = [engine.analyze(q) for q in quotes]
    ranked = engine.rank_opportunities(signals)
    assert ranked[0].confidence >= ranked[1].confidence


def test_mover_type_classification():
    q_surge = make_quote(chg=5.0)
    assert q_surge.mover_type == MoverType.SURGE
    q_plunge = make_quote(chg=-5.0)
    assert q_plunge.mover_type == MoverType.PLUNGE


if __name__ == "__main__":
    import pytest
    pytest.main([__file__, "-v"])
