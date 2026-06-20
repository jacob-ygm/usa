"""
Rich terminal display: dashboards, tables, signal cards.
"""
import sys
from datetime import datetime
from typing import Dict, List, Optional

import pytz
from rich import box
from rich.align import Align
from rich.columns import Columns
from rich.console import Console
from rich.panel import Panel
from rich.progress import BarColumn, Progress, SpinnerColumn, TextColumn
from rich.rule import Rule
from rich.table import Table
from rich.text import Text

from src.scanner.movers import MoverType, StockQuote
from src.sentiment.analyzer import NewsArticle, SentimentResult
from src.events.calendar import EventCalendar, MarketEvent
from src.analysis.engine import InvestmentSignal, SignalType

ET = pytz.timezone("America/New_York")
console = Console()


class TerminalDisplay:

    def __init__(self):
        self.console = Console()

    # ------------------------------------------------------------------ #
    #  Header                                                              #
    # ------------------------------------------------------------------ #

    def print_header(self, calendar: Optional[EventCalendar] = None) -> None:
        now_et = datetime.now(ET)
        time_str = now_et.strftime("%Y-%m-%d %H:%M:%S ET")

        title = Text()
        title.append("🇺🇸  ", style="bold")
        title.append("미국 주식 장중 급등락 분석 시스템", style="bold white")
        title.append("  🇺🇸", style="bold")

        self.console.print(Panel(
            Align.center(title),
            subtitle=f"[dim]{time_str}[/dim]",
            border_style="bright_blue",
            padding=(0, 2),
        ))

        # FOMC context banner
        if calendar:
            ctx = calendar.get_fomc_context()
            rate = ctx.get("current_rate_est", 0)
            vol = ctx.get("volatility_level", "normal")
            notes = ctx.get("notes", [])
            vol_color = {"very_high": "bold red", "high": "red", "elevated": "yellow"}.get(vol, "green")
            vol_label = {"very_high": "⚡ 매우 높음", "high": "⚡ 높음", "elevated": "△ 상승", "normal": "● 보통"}.get(vol, "보통")

            fomc_status = ctx.get("fomc_status", {})
            next_mtg = fomc_status.get("next_meeting")
            days = fomc_status.get("days_to_next", "-")

            lines = [
                f"[bold]FFR(기준금리):[/bold] [cyan]{rate:.2f}%[/cyan]  |  "
                f"[bold]FOMC 변동성:[/bold] [{vol_color}]{vol_label}[/{vol_color}]  |  "
                f"[bold]다음 FOMC:[/bold] [cyan]{next_mtg} ({days}일 후)[/cyan]"
            ]
            if notes:
                lines.append(f"[dim]{' | '.join(notes[:2])}[/dim]")

            self.console.print(Panel(
                "\n".join(lines),
                title="[bold yellow]📊 FOMC / 거시 환경[/bold yellow]",
                border_style="yellow",
                padding=(0, 2),
            ))

    # ------------------------------------------------------------------ #
    #  Today's events                                                      #
    # ------------------------------------------------------------------ #

    def print_today_events(self, events: List[MarketEvent]) -> None:
        if not events:
            self.console.print("[dim]오늘 주요 경제 지표 발표 없음[/dim]\n")
            return

        table = Table(
            title="[bold red]⚠ 오늘의 주요 이벤트[/bold red]",
            box=box.ROUNDED,
            border_style="red",
            show_lines=True,
        )
        table.add_column("시간(ET)", style="cyan", width=10)
        table.add_column("이벤트", style="bold white", width=25)
        table.add_column("설명", width=40)
        table.add_column("영향도", width=14)

        for ev in events:
            table.add_row(
                ev.time_et or "-",
                ev.title,
                ev.description,
                ev.impact_emoji,
            )
        self.console.print(table)
        self.console.print()

    # ------------------------------------------------------------------ #
    #  Mover tables                                                        #
    # ------------------------------------------------------------------ #

    def print_movers_table(
        self, surges: List[StockQuote], plunges: List[StockQuote]
    ) -> None:
        if surges:
            self.console.print(self._build_mover_table(surges, MoverType.SURGE))
        else:
            self.console.print("[dim]급등 종목 없음[/dim]")
        self.console.print()

        if plunges:
            self.console.print(self._build_mover_table(plunges, MoverType.PLUNGE))
        else:
            self.console.print("[dim]급락 종목 없음[/dim]")
        self.console.print()

    def _build_mover_table(self, quotes: List[StockQuote], mtype: MoverType) -> Table:
        is_surge = mtype == MoverType.SURGE
        color = "green" if is_surge else "red"
        icon = "🔺" if is_surge else "🔻"
        title = f"{icon} 급등 종목 TOP {len(quotes)}" if is_surge else f"{icon} 급락 종목 TOP {len(quotes)}"

        table = Table(
            title=f"[bold {color}]{title}[/bold {color}]",
            box=box.SIMPLE_HEAVY,
            border_style=color,
            show_lines=False,
        )
        table.add_column("티커", style="bold white", width=7)
        table.add_column("현재가", justify="right", width=10)
        table.add_column("등락률", justify="right", width=9)
        table.add_column("시가대비", justify="right", width=9)
        table.add_column("거래량비율", justify="right", width=10)
        table.add_column("시총", justify="right", width=12)
        table.add_column("신호강도", width=18)

        for q in quotes:
            chg_str = f"{q.change_pct:+.2f}%"
            open_str = f"{q.change_from_open_pct:+.2f}%"
            vol_str = f"{q.volume_ratio:.1f}x"
            cap_str = self._fmt_cap(q.market_cap)

            chg_style = "bold green" if q.change_pct > 0 else "bold red"
            vol_style = "bold yellow" if q.is_volume_surge else "white"

            table.add_row(
                q.ticker,
                f"${q.price:,.2f}",
                Text(chg_str, style=chg_style),
                Text(open_str, style=chg_style),
                Text(vol_str, style=vol_style),
                cap_str,
                q.signal_strength,
            )

        return table

    # ------------------------------------------------------------------ #
    #  Signal cards                                                        #
    # ------------------------------------------------------------------ #

    def print_signal_card(
        self,
        signal: InvestmentSignal,
        sentiment: Optional[SentimentResult] = None,
    ) -> None:
        color = signal.signal_color
        sig_label = signal.signal.value

        header = f"[{color}]{sig_label}[/{color}]  [{color}]{signal.confidence_bar}[/{color}]  {signal.confidence:.0f}점"

        lines = [
            f"[bold]진입가:[/bold]  ${signal.entry_price:,.2f}  |  "
            f"[bold]손절가:[/bold]  [red]${signal.stop_loss:,.2f}[/red]  |  "
            f"[bold]목표가:[/bold]  [green]${signal.target_price:,.2f}[/green]  |  "
            f"[bold]손익비:[/bold]  {signal.risk_reward:.1f}:1",
            "",
        ]

        if signal.reasons:
            lines.append("[bold green]▶ 매수 근거:[/bold green]")
            for r in signal.reasons:
                lines.append(f"  [green]✓[/green] {r}")

        if signal.risks:
            lines.append("")
            lines.append("[bold red]▶ 리스크 요인:[/bold red]")
            for r in signal.risks:
                lines.append(f"  [red]![/red] {r}")

        lines.append("")
        lines.append(f"[dim]거시 환경: {signal.fomc_impact}[/dim]")

        if sentiment and sentiment.top_articles:
            lines.append("")
            lines.append("[bold]▶ 주요 뉴스:[/bold]")
            for art in sentiment.top_articles[:3]:
                sent_color = "green" if art.boosted_score > 0.1 else ("red" if art.boosted_score < -0.1 else "white")
                score_str = f"{art.boosted_score:+.2f}"
                lines.append(f"  [{sent_color}]{score_str}[/{sent_color}]  [{art.source}] {art.title[:70]}")

        self.console.print(Panel(
            "\n".join(lines),
            title=f"[bold white]  {signal.ticker}  [/bold white]{header}",
            border_style=color,
            padding=(0, 2),
        ))

    # ------------------------------------------------------------------ #
    #  Summary table                                                       #
    # ------------------------------------------------------------------ #

    def print_signals_summary(self, signals: List[InvestmentSignal]) -> None:
        if not signals:
            self.console.print("[dim]분석된 신호 없음[/dim]")
            return

        table = Table(
            title="[bold white]📋 투자 신호 종합[/bold white]",
            box=box.ROUNDED,
            border_style="bright_blue",
            show_lines=True,
        )
        table.add_column("티커", style="bold white", width=7)
        table.add_column("신호", width=16)
        table.add_column("신뢰도", justify="center", width=14)
        table.add_column("등락률", justify="right", width=9)
        table.add_column("거래량비율", justify="right", width=10)
        table.add_column("심리점수", justify="right", width=10)
        table.add_column("손익비", justify="right", width=8)
        table.add_column("목표가", justify="right", width=10)

        for s in signals:
            color = s.signal_color
            chg_style = "green" if s.price_change_pct > 0 else "red"
            sent_style = "green" if s.sentiment_score > 0.1 else ("red" if s.sentiment_score < -0.1 else "white")

            table.add_row(
                s.ticker,
                Text(s.signal.value, style=color),
                f"{s.confidence:.0f}% {s.confidence_bar[:5]}",
                Text(f"{s.price_change_pct:+.2f}%", style=chg_style),
                f"{s.volume_ratio:.1f}x",
                Text(f"{s.sentiment_score:+.3f}", style=sent_style),
                f"{s.risk_reward:.1f}:1",
                f"${s.target_price:,.2f}",
            )

        self.console.print(table)
        self.console.print()

    # ------------------------------------------------------------------ #
    #  Upcoming events                                                     #
    # ------------------------------------------------------------------ #

    def print_upcoming_events(self, events: List[MarketEvent]) -> None:
        if not events:
            return

        table = Table(
            title="[bold cyan]📅 향후 주요 이벤트 (14일)[/bold cyan]",
            box=box.SIMPLE,
            border_style="cyan",
        )
        table.add_column("날짜", style="cyan", width=12)
        table.add_column("D-Day", justify="center", width=8)
        table.add_column("이벤트", width=28)
        table.add_column("시간(ET)", width=10)
        table.add_column("영향도", width=14)

        for ev in events[:10]:
            d = ev.days_until
            d_str = "오늘" if d == 0 else f"D-{d}" if d > 0 else f"D+{abs(d)}"
            d_color = "red" if d == 0 else ("yellow" if d <= 3 else "white")
            table.add_row(
                str(ev.date),
                Text(d_str, style=d_color),
                ev.title,
                ev.time_et or "-",
                ev.impact_emoji,
            )

        self.console.print(table)
        self.console.print()

    # ------------------------------------------------------------------ #
    #  Helpers                                                             #
    # ------------------------------------------------------------------ #

    def print_rule(self, title: str = "") -> None:
        self.console.print(Rule(title, style="bright_blue"))

    def print_scanning(self) -> None:
        self.console.print("[bold yellow]⟳ 스캔 중 — 데이터 수신 대기...[/bold yellow]")

    def print_market_closed(self) -> None:
        self.console.print(Panel(
            "[yellow]미국 시장 장 마감 (09:30-16:00 ET 외)[/yellow]\n"
            "[dim]pre-market / after-hours 데이터는 변동성이 크므로 참고용으로만 활용하세요.[/dim]",
            border_style="yellow",
            title="[yellow]시장 상태[/yellow]",
        ))

    @staticmethod
    def _fmt_cap(cap: float) -> str:
        if cap >= 1e12:
            return f"${cap/1e12:.1f}T"
        if cap >= 1e9:
            return f"${cap/1e9:.1f}B"
        if cap >= 1e6:
            return f"${cap/1e6:.0f}M"
        return "-"
