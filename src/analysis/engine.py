"""
Investment analysis engine.
Combines: price momentum + volume surge + news sentiment + FOMC context.
Generates actionable intraday signals with risk notes.
"""
import logging
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import List, Optional

import pytz

from src.scanner.movers import StockQuote, MoverType
from src.sentiment.analyzer import SentimentResult
from src.events.calendar import EventCalendar, MarketEvent

logger = logging.getLogger(__name__)
ET = pytz.timezone("America/New_York")


class SignalType(Enum):
    STRONG_BUY = "강력 매수"
    BUY = "매수 고려"
    WATCH = "모니터링"
    AVOID = "관망 (고위험)"
    STRONG_SELL = "강력 매도 고려"
    SELL = "매도 고려"


@dataclass
class InvestmentSignal:
    ticker: str
    signal: SignalType
    confidence: float          # 0-100
    entry_price: float
    stop_loss: float
    target_price: float
    risk_reward: float
    reasons: List[str]
    risks: List[str]
    sentiment_score: float
    price_change_pct: float
    volume_ratio: float
    fomc_impact: str
    timestamp: datetime = field(default_factory=lambda: datetime.now(ET))

    @property
    def signal_color(self) -> str:
        colors = {
            SignalType.STRONG_BUY: "bold green",
            SignalType.BUY: "green",
            SignalType.WATCH: "yellow",
            SignalType.AVOID: "red",
            SignalType.STRONG_SELL: "bold red",
            SignalType.SELL: "red",
        }
        return colors.get(self.signal, "white")

    @property
    def confidence_bar(self) -> str:
        filled = int(self.confidence / 10)
        return "█" * filled + "░" * (10 - filled)


class AnalysisEngine:
    """
    Combines technical (price/volume), fundamental (sentiment), and macro
    (FOMC/policy) signals to generate intraday investment recommendations.
    """

    def __init__(self, calendar: EventCalendar):
        self.calendar = calendar

    def analyze(
        self,
        quote: StockQuote,
        sentiment: Optional[SentimentResult] = None,
    ) -> InvestmentSignal:
        fomc_ctx = self.calendar.get_fomc_context()
        today_events = self.calendar.get_high_impact_today()

        reasons: List[str] = []
        risks: List[str] = []
        score = 50.0   # start neutral

        # ── 1. Price momentum ──────────────────────────────────────────
        chg = quote.change_pct
        if chg >= 8:
            score += 20
            reasons.append(f"가격 급등 +{chg:.1f}% (강한 상승 모멘텀)")
        elif chg >= 5:
            score += 14
            reasons.append(f"가격 급등 +{chg:.1f}%")
        elif chg >= 3:
            score += 8
            reasons.append(f"가격 상승 +{chg:.1f}%")
        elif chg <= -8:
            score -= 20
            reasons.append(f"가격 급락 {chg:.1f}% (강한 하락 모멘텀)")
        elif chg <= -5:
            score -= 14
            reasons.append(f"가격 급락 {chg:.1f}%")
        elif chg <= -3:
            score -= 8
            reasons.append(f"가격 하락 {chg:.1f}%")

        # ── 2. Volume surge ────────────────────────────────────────────
        vr = quote.volume_ratio
        if vr >= 5:
            vol_boost = 15 if chg > 0 else -15
            reasons.append(f"거래량 폭증 {vr:.1f}x 평균 (기관/세력 개입 신호)")
        elif vr >= 3:
            vol_boost = 10 if chg > 0 else -10
            reasons.append(f"거래량 급증 {vr:.1f}x 평균")
        elif vr >= 1.5:
            vol_boost = 5 if chg > 0 else -5
            reasons.append(f"거래량 증가 {vr:.1f}x 평균")
        else:
            vol_boost = 0
            if abs(chg) >= 3:
                risks.append("거래량 수반 없는 가격 변동 — 신뢰도 낮음")
        score += vol_boost

        # ── 3. Sentiment ───────────────────────────────────────────────
        sent_score = 0.0
        if sentiment:
            sent_score = sentiment.avg_score
            if sent_score >= 0.3:
                score += 12
                reasons.append(f"뉴스 심리 긍정적 ({sent_score:+.2f}): {sentiment.bullish_count}개 강세 기사")
            elif sent_score >= 0.1:
                score += 6
                reasons.append(f"뉴스 심리 약강세 ({sent_score:+.2f})")
            elif sent_score <= -0.3:
                score -= 12
                reasons.append(f"뉴스 심리 부정적 ({sent_score:+.2f}): {sentiment.bearish_count}개 약세 기사")
            elif sent_score <= -0.1:
                score -= 6
                reasons.append(f"뉴스 심리 약약세 ({sent_score:+.2f})")
            else:
                reasons.append(f"뉴스 심리 중립 ({sent_score:+.2f})")

            if sentiment.article_count == 0:
                risks.append("분석 가능한 뉴스 없음 — 정보 공백")

        # ── 4. FOMC / Macro context ────────────────────────────────────
        vol_level = fomc_ctx.get("volatility_level", "normal")
        bias = fomc_ctx.get("bias", "neutral")
        fomc_notes = fomc_ctx.get("notes", [])
        fomc_impact_str = " | ".join(fomc_notes[:2]) if fomc_notes else "정상 환경"

        if vol_level in ("very_high", "high"):
            risks.append(f"FOMC 주간 — 시장 변동성 매우 높음, 포지션 크기 축소 권장")
            score -= 5  # volatility penalty

        if bias == "value_over_growth":
            # Penalize pure growth/tech on rate environment
            growth_tickers = {"NVDA", "AMD", "TSLA", "COIN", "MSTR", "RBLX", "RIVN", "PLTR", "SNAP"}
            if quote.ticker in growth_tickers:
                score -= 5
                risks.append(f"고금리 환경({fomc_ctx['current_rate_est']:.2f}%) — 성장주 밸류에이션 압박")
        elif bias == "growth_favorable":
            growth_tickers = {"NVDA", "AMD", "TSLA", "COIN", "AAPL", "MSFT", "GOOGL", "META"}
            if quote.ticker in growth_tickers:
                score += 5
                reasons.append("저금리 환경 — 기술·성장주 유리")

        # ── 5. Today's high-impact events ─────────────────────────────
        for event in today_events:
            risks.append(f"오늘 주요 발표: {event.title} ({event.time_et} ET) — 급격한 시장 반응 주의")

        # ── 6. Intraday momentum alignment ────────────────────────────
        if quote.change_from_open_pct > 0 and chg > 0:
            score += 4
            reasons.append(f"장 중 모멘텀 지속: 시가 대비 +{quote.change_from_open_pct:.1f}%")
        elif quote.change_from_open_pct < 0 and chg < 0:
            score -= 4
            reasons.append(f"장 중 하락 지속: 시가 대비 {quote.change_from_open_pct:.1f}%")

        # ── 7. Classify signal ─────────────────────────────────────────
        score = max(0.0, min(100.0, score))
        confidence = score

        if score >= 75:
            signal = SignalType.STRONG_BUY
        elif score >= 62:
            signal = SignalType.BUY
        elif score >= 45:
            signal = SignalType.WATCH
        elif score >= 35:
            signal = SignalType.AVOID
        elif score >= 25:
            signal = SignalType.SELL
        else:
            signal = SignalType.STRONG_SELL

        # ── 8. Price targets ──────────────────────────────────────────
        entry = quote.price
        atr_est = (quote.day_high - quote.day_low) if (quote.day_high > quote.day_low) else entry * 0.02

        if chg >= 0:
            stop_loss = max(quote.day_low, entry - atr_est * 1.5)
            target = entry + atr_est * 2.0
        else:
            stop_loss = min(quote.day_high, entry + atr_est * 1.5)
            target = entry - atr_est * 2.0

        risk = abs(entry - stop_loss)
        reward = abs(target - entry)
        rr = round(reward / risk, 2) if risk > 0 else 0.0

        return InvestmentSignal(
            ticker=quote.ticker,
            signal=signal,
            confidence=round(confidence, 1),
            entry_price=round(entry, 2),
            stop_loss=round(stop_loss, 2),
            target_price=round(target, 2),
            risk_reward=rr,
            reasons=reasons,
            risks=risks,
            sentiment_score=round(sent_score, 3),
            price_change_pct=chg,
            volume_ratio=vr,
            fomc_impact=fomc_impact_str,
        )

    def rank_opportunities(
        self,
        signals: List[InvestmentSignal],
    ) -> List[InvestmentSignal]:
        """Sort by confidence, then risk-reward."""
        return sorted(signals, key=lambda s: (s.confidence, s.risk_reward), reverse=True)
