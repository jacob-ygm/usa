"""
Market event calendar: FOMC, CPI, NFP, earnings windows.
Provides market-context signals that affect intraday volatility.
"""
import logging
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from enum import Enum
from typing import List, Optional

import pytz

from config.settings import FOMCConfig

logger = logging.getLogger(__name__)
ET = pytz.timezone("America/New_York")


class EventType(Enum):
    FOMC_DECISION = "FOMC 금리결정"
    FOMC_MINUTES = "FOMC 의사록"
    CPI = "CPI (소비자물가)"
    PPI = "PPI (생산자물가)"
    NFP = "비농업고용(NFP)"
    PCE = "PCE 물가"
    GDP = "GDP 발표"
    RETAIL_SALES = "소매판매"
    JOLTS = "JOLTS 구인"
    EARNINGS = "실적발표"
    FED_SPEAK = "연준 발언"
    OTHER = "기타"


@dataclass
class MarketEvent:
    event_type: EventType
    date: date
    title: str
    description: str
    impact: str        # "HIGH" | "MEDIUM" | "LOW"
    time_et: str = ""  # e.g. "14:00"
    actual: str = ""
    forecast: str = ""
    previous: str = ""

    @property
    def days_until(self) -> int:
        return (self.date - date.today()).days

    @property
    def is_today(self) -> bool:
        return self.date == date.today()

    @property
    def is_imminent(self) -> bool:
        """Within 2 calendar days."""
        return -1 <= self.days_until <= 2

    @property
    def impact_emoji(self) -> str:
        return {"HIGH": "[red]●●● 높음[/red]", "MEDIUM": "[yellow]●●○ 중간[/yellow]", "LOW": "[green]●○○ 낮음[/green]"}.get(self.impact, "")


class FOMCAnalyzer:
    """
    Tracks FOMC meeting windows and generates policy-related signals.
    """

    # Historical rate decisions (date → action, rate)
    RATE_HISTORY = [
        ("2022-03-16", "hike", 0.25),
        ("2022-05-04", "hike", 0.50),
        ("2022-06-15", "hike", 0.75),
        ("2022-07-27", "hike", 0.75),
        ("2022-09-21", "hike", 0.75),
        ("2022-11-02", "hike", 0.75),
        ("2022-12-14", "hike", 0.50),
        ("2023-02-01", "hike", 0.25),
        ("2023-03-22", "hike", 0.25),
        ("2023-05-03", "hike", 0.25),
        ("2023-06-14", "hold", 0.00),
        ("2023-07-26", "hike", 0.25),
        ("2023-09-20", "hold", 0.00),
        ("2023-11-01", "hold", 0.00),
        ("2023-12-13", "hold", 0.00),
        ("2024-01-31", "hold", 0.00),
        ("2024-03-20", "hold", 0.00),
        ("2024-05-01", "hold", 0.00),
        ("2024-06-12", "hold", 0.00),
        ("2024-07-31", "hold", 0.00),
        ("2024-09-18", "cut",  0.50),
        ("2024-11-07", "cut",  0.25),
        ("2024-12-18", "cut",  0.25),
        ("2025-01-29", "hold", 0.00),
        ("2025-03-19", "hold", 0.00),
        ("2025-05-07", "hold", 0.00),
        ("2025-06-18", "hold", 0.00),
    ]

    def __init__(self, config: FOMCConfig):
        self.config = config
        self.current_rate: float = 5.25   # Fed Funds Rate (%)

    def get_current_rate(self) -> float:
        """Estimate current FFR from history."""
        rate = 0.25
        for date_str, action, delta in self.RATE_HISTORY:
            if action == "hike":
                rate += delta
            elif action == "cut":
                rate -= delta
        return round(max(0.0, rate), 2)

    def get_fomc_status(self, check_date: Optional[date] = None) -> dict:
        today = check_date or date.today()
        meeting_dates = [
            datetime.strptime(d, "%Y-%m-%d").date()
            for d in self.config.meeting_dates
        ]

        upcoming = [d for d in meeting_dates if d >= today]
        past = [d for d in meeting_dates if d < today]

        next_meeting = upcoming[0] if upcoming else None
        last_meeting = past[-1] if past else None

        days_to_next = (next_meeting - today).days if next_meeting else None

        is_fomc_week = next_meeting and days_to_next is not None and days_to_next <= 7
        is_fomc_day = next_meeting == today
        is_post_fomc = last_meeting and (today - last_meeting).days <= self.config.post_fomc_days

        # Compute rate from history
        rate = 0.25
        for date_str, action, delta in self.RATE_HISTORY:
            dt = datetime.strptime(date_str, "%Y-%m-%d").date()
            if dt <= today:
                if action == "hike":
                    rate += delta
                elif action == "cut":
                    rate -= delta

        return {
            "next_meeting": next_meeting,
            "last_meeting": last_meeting,
            "days_to_next": days_to_next,
            "is_fomc_week": is_fomc_week,
            "is_fomc_day": is_fomc_day,
            "is_post_fomc": is_post_fomc,
            "current_rate_est": round(max(0.0, rate), 2),
            "total_meetings_scheduled": len(meeting_dates),
        }

    def get_fomc_market_bias(self) -> dict:
        """
        Based on FOMC context, return a volatility/bias signal.
        """
        status = self.get_fomc_status()
        bias = "neutral"
        volatility = "normal"
        notes = []

        rate = status["current_rate_est"]
        days = status.get("days_to_next")

        if status["is_fomc_day"]:
            volatility = "very_high"
            notes.append(f"오늘 FOMC 발표일 — 14:00 ET 결정 발표 예정")
            notes.append(f"현재 추정 기준금리: {rate:.2f}%")
        elif status["is_fomc_week"]:
            volatility = "high"
            notes.append(f"FOMC 주간 — {days}일 후 결정 발표")
            notes.append("시장 변동성 확대 경향")
        elif status["is_post_fomc"]:
            volatility = "elevated"
            notes.append("FOMC 직후 — 시장이 정책 신호 소화 중")

        # Rate environment bias
        if rate >= 4.5:
            notes.append(f"고금리 환경({rate:.2f}%): 성장주 밸류에이션 압박, 배당주/가치주 선호")
            bias = "value_over_growth"
        elif rate <= 2.0:
            notes.append(f"저금리 환경({rate:.2f}%): 성장주·기술주 유리")
            bias = "growth_favorable"
        else:
            notes.append(f"중립 금리({rate:.2f}%)")

        return {
            "bias": bias,
            "volatility_level": volatility,
            "current_rate_est": rate,
            "notes": notes,
            "fomc_status": status,
        }


class EventCalendar:
    """
    Aggregates key US economic events for the current week.
    Provides hard-coded calendar + FOMC integration.
    """

    # 2025-2026 major economic events (주요 지표 일정)
    ECONOMIC_EVENTS = [
        # ---- 2025 ----
        ("2025-06-25", EventType.CPI, "5월 CPI", "미국 소비자물가지수 (YoY 예상 2.4%)", "HIGH", "08:30"),
        ("2025-06-27", EventType.PCE, "5월 PCE", "연준 선호 인플레이션 지표", "HIGH", "08:30"),
        ("2025-07-02", EventType.NFP, "6월 NFP", "비농업 고용지수 (예상 +185K)", "HIGH", "08:30"),
        ("2025-07-10", EventType.CPI, "6월 CPI", "소비자물가지수", "HIGH", "08:30"),
        ("2025-07-30", EventType.FOMC_DECISION, "FOMC 7월 결정", "금리 동결 예상 (5.25-5.50%)", "HIGH", "14:00"),
        ("2025-08-01", EventType.NFP, "7월 NFP", "비농업 고용", "HIGH", "08:30"),
        ("2025-08-13", EventType.CPI, "7월 CPI", "소비자물가지수", "HIGH", "08:30"),
        ("2025-09-03", EventType.NFP, "8월 NFP", "비농업 고용", "HIGH", "08:30"),
        ("2025-09-17", EventType.FOMC_DECISION, "FOMC 9월 결정", "금리 인하 가능성 검토", "HIGH", "14:00"),
        # ---- 2026 ----
        ("2026-01-07", EventType.NFP, "12월 NFP", "비농업 고용", "HIGH", "08:30"),
        ("2026-01-14", EventType.CPI, "12월 CPI", "소비자물가지수", "HIGH", "08:30"),
        ("2026-01-28", EventType.FOMC_DECISION, "FOMC 1월 결정", "2026년 첫 금리결정", "HIGH", "14:00"),
        ("2026-06-17", EventType.FOMC_DECISION, "FOMC 6월 결정", "2026년 6월 금리결정", "HIGH", "14:00"),
        ("2026-06-20", EventType.NFP, "5월 NFP", "비농업 고용 (오늘)", "HIGH", "08:30"),
    ]

    def __init__(self, fomc_config: FOMCConfig):
        self.fomc_analyzer = FOMCAnalyzer(fomc_config)
        self._events = self._build_events()

    def _build_events(self) -> List[MarketEvent]:
        events = []
        for row in self.ECONOMIC_EVENTS:
            dt = datetime.strptime(row[0], "%Y-%m-%d").date()
            events.append(MarketEvent(
                date=dt,
                event_type=row[1],
                title=row[2],
                description=row[3],
                impact=row[4],
                time_et=row[5] if len(row) > 5 else "",
            ))
        # Add all FOMC dates
        for date_str in self.fomc_analyzer.config.meeting_dates:
            dt = datetime.strptime(date_str, "%Y-%m-%d").date()
            if not any(e.date == dt and e.event_type == EventType.FOMC_DECISION for e in events):
                events.append(MarketEvent(
                    date=dt,
                    event_type=EventType.FOMC_DECISION,
                    title=f"FOMC 금리결정",
                    description="연준 연방공개시장위원회 금리 결정",
                    impact="HIGH",
                    time_et="14:00",
                ))
        return sorted(events, key=lambda e: e.date)

    def get_upcoming(self, days_ahead: int = 14) -> List[MarketEvent]:
        today = date.today()
        cutoff = today + timedelta(days=days_ahead)
        return [e for e in self._events if today <= e.date <= cutoff]

    def get_today(self) -> List[MarketEvent]:
        today = date.today()
        return [e for e in self._events if e.date == today]

    def get_this_week(self) -> List[MarketEvent]:
        today = date.today()
        week_end = today + timedelta(days=7 - today.weekday())
        return [e for e in self._events if today <= e.date <= week_end]

    def get_fomc_context(self) -> dict:
        return self.fomc_analyzer.get_fomc_market_bias()

    def get_high_impact_today(self) -> List[MarketEvent]:
        return [e for e in self.get_today() if e.impact == "HIGH"]
