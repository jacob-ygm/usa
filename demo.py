"""
데모 실행 — 네트워크 없이 시스템 전체 기능을 시연합니다.
2026-06-20 NFP 발표일 시나리오 (에너지·금융 급등 / 기술·성장주 급락)

Usage:
    python demo.py
    python demo.py --ticker NVDA
    python demo.py --ticker XOM
"""
import argparse
import sys

from config.settings import CONFIG
from src.scanner.demo_data import get_demo_quotes
from src.scanner.movers import MoverType
from src.sentiment.demo_sentiment import get_demo_sentiment
from src.events.calendar import EventCalendar
from src.analysis.engine import AnalysisEngine
from src.display.terminal import TerminalDisplay


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="미국 주식 장중 분석 데모 (오프라인 모드)"
    )
    parser.add_argument("--ticker", "-t", type=str, help="특정 종목 상세 분석")
    parser.add_argument("--top", type=int, default=8, help="상위 N개 분석 (기본 8)")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    display = TerminalDisplay()
    calendar = EventCalendar(CONFIG.fomc)
    engine = AnalysisEngine(calendar)

    display.print_header(calendar)

    # Today's events
    today_events = calendar.get_today()
    if today_events:
        display.print_today_events(today_events)

    # Get demo quotes
    all_quotes = get_demo_quotes()

    if args.ticker:
        ticker = args.ticker.upper()
        match = next((q for q in all_quotes if q.ticker == ticker), None)
        if not match:
            display.console.print(f"[red]데모 데이터에 {ticker}가 없습니다.[/red]")
            display.console.print(
                f"[dim]사용 가능: {', '.join(q.ticker for q in all_quotes)}[/dim]"
            )
            sys.exit(1)

        sentiment = get_demo_sentiment(ticker)
        sig = engine.analyze(match, sentiment)

        display.print_rule(f"{ticker} 심층 분석 (NFP 발표일 시나리오)")
        display.print_movers_table(
            [match] if match.mover_type == MoverType.SURGE else [],
            [match] if match.mover_type == MoverType.PLUNGE else [],
        )
        display.print_signal_card(sig, sentiment)

        if sentiment.top_articles:
            display.print_rule("관련 뉴스 분석")
            for art in sentiment.top_articles:
                sent_color = "green" if art.boosted_score > 0.1 else ("red" if art.boosted_score < -0.1 else "white")
                display.console.print(
                    f"  [{sent_color}]{art.boosted_score:+.2f}[/{sent_color}]  "
                    f"[dim]{art.source}[/dim]  {art.title}"
                )
        display.print_upcoming_events(calendar.get_upcoming(14))
        return

    # Full scan
    surges = sorted(
        [q for q in all_quotes if q.mover_type == MoverType.SURGE],
        key=lambda q: q.urgency_score, reverse=True,
    )
    plunges = sorted(
        [q for q in all_quotes if q.mover_type == MoverType.PLUNGE],
        key=lambda q: q.urgency_score, reverse=True,
    )

    display.print_movers_table(surges, plunges)

    # Analyze top movers
    top_movers = (surges + plunges)[: args.top]
    display.print_rule(f"상위 {len(top_movers)}개 종목 심층 분석 (NFP 발표일: {calendar.get_today()[0].title if calendar.get_today() else ''})")

    signals = []
    sentiments = {}
    for q in top_movers:
        sentiment = get_demo_sentiment(q.ticker)
        sentiments[q.ticker] = sentiment
        sig = engine.analyze(q, sentiment)
        signals.append(sig)

    ranked = engine.rank_opportunities(signals)
    display.print_signals_summary(ranked)

    # Detailed signal cards for top signals
    high_conf = [s for s in ranked if s.confidence >= 60]
    if high_conf:
        display.print_rule(f"고신뢰 신호 ({len(high_conf)}개) 상세")
        for sig in high_conf[:4]:
            display.print_signal_card(sig, sentiments.get(sig.ticker))
            display.console.print()

    # Upcoming events
    display.print_upcoming_events(calendar.get_upcoming(14))

    # FOMC notes
    fomc = calendar.get_fomc_context()
    display.console.print("[bold yellow]📌 FOMC 투자 전략 노트:[/bold yellow]")
    for note in fomc.get("notes", []):
        display.console.print(f"  [cyan]•[/cyan] {note}")
    display.console.print()

    display.console.print(
        "[dim]※ 이 데이터는 2026-06-20 NFP 발표일 시나리오를 시뮬레이션한 것입니다. "
        "실제 거래 시 python main.py 를 사용하세요.[/dim]"
    )


if __name__ == "__main__":
    main()
