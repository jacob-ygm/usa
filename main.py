"""
미국 주식 장중 급등락 분석 시스템
US Stock Intraday Mover & Investment Analysis System

Usage:
    python main.py               # 1회 스캔 + 분석
    python main.py --loop        # 60초 간격 반복 스캔
    python main.py --ticker NVDA # 특정 종목 상세 분석
    python main.py --top 20      # 상위 20개 표시
    python main.py --threshold 2 # 급등락 기준 2%
"""
import argparse
import logging
import sys
import time
from datetime import datetime
from typing import List, Optional

import pytz

from config.settings import CONFIG
from src.scanner.movers import MoverScanner, StockQuote
from src.sentiment.analyzer import SentimentAnalyzer
from src.events.calendar import EventCalendar
from src.analysis.engine import AnalysisEngine, InvestmentSignal
from src.display.terminal import TerminalDisplay

ET = pytz.timezone("America/New_York")
logging.basicConfig(
    level=logging.WARNING,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)


def is_market_hours() -> bool:
    now = datetime.now(ET)
    if now.weekday() >= 5:
        return False
    open_h, open_m = 9, 30
    close_h, close_m = 16, 0
    t = (now.hour, now.minute)
    return (open_h, open_m) <= t < (close_h, close_m)


def run_scan(
    scanner: MoverScanner,
    sentiment_analyzer: SentimentAnalyzer,
    analysis_engine: AnalysisEngine,
    display: TerminalDisplay,
    calendar: EventCalendar,
    args: argparse.Namespace,
) -> None:
    display.print_header(calendar)

    # Today's events
    today_events = calendar.get_today()
    if today_events:
        display.print_today_events(today_events)

    # Check market hours
    if not is_market_hours() and not args.force:
        display.print_market_closed()
        display.console.print(
            "[dim]--force 플래그를 추가하면 장외시간에도 최근 종가 기준으로 실행됩니다.[/dim]\n"
        )
        # Still show upcoming events
        display.print_upcoming_events(calendar.get_upcoming(14))
        fomc = calendar.get_fomc_context()
        for note in fomc.get("notes", []):
            display.console.print(f"  [cyan]•[/cyan] {note}")
        return

    # Scan
    display.print_scanning()
    surges, plunges = scanner.scan()

    display.print_movers_table(surges, plunges)

    all_movers: List[StockQuote] = surges + plunges
    if not all_movers:
        display.console.print("[yellow]현재 급등락 기준 조건 충족 종목 없음[/yellow]")
        display.print_upcoming_events(calendar.get_upcoming(14))
        return

    # Sentiment + analysis for top movers
    signals: List[InvestmentSignal] = []
    sentiments = {}

    top_movers = all_movers[: args.top]
    display.print_rule(f"상위 {len(top_movers)}개 종목 심층 분석")

    for q in top_movers:
        sentiment = sentiment_analyzer.analyze(q.ticker)
        sentiments[q.ticker] = sentiment
        sig = analysis_engine.analyze(q, sentiment)
        signals.append(sig)

    ranked = analysis_engine.rank_opportunities(signals)

    # Summary table
    display.print_signals_summary(ranked)

    # Detailed cards for high-confidence signals
    high_confidence = [s for s in ranked if s.confidence >= 60]
    if high_confidence:
        display.print_rule(f"고신뢰 신호 ({len(high_confidence)}개) 상세 분석")
        for sig in high_confidence[:5]:
            display.print_signal_card(sig, sentiments.get(sig.ticker))
            display.console.print()

    # Upcoming events
    display.print_upcoming_events(calendar.get_upcoming(14))

    # FOMC context
    fomc = calendar.get_fomc_context()
    display.console.print("[bold yellow]📌 FOMC 투자 전략 노트:[/bold yellow]")
    for note in fomc.get("notes", []):
        display.console.print(f"  [cyan]•[/cyan] {note}")
    display.console.print()


def run_single_ticker(
    ticker: str,
    scanner: MoverScanner,
    sentiment_analyzer: SentimentAnalyzer,
    analysis_engine: AnalysisEngine,
    display: TerminalDisplay,
    calendar: EventCalendar,
) -> None:
    """Deep-dive analysis for a single ticker."""
    display.print_header(calendar)
    display.print_rule(f"{ticker} 심층 분석")

    # Temporarily set watchlist to just this ticker
    original_watchlist = scanner.config.watchlist[:]
    scanner.config.watchlist = [ticker]
    scanner.config.surge_threshold = 0.0
    scanner.config.plunge_threshold = 0.0

    surges, plunges = scanner.scan()
    all_quotes = surges + plunges

    scanner.config.watchlist = original_watchlist

    if not all_quotes:
        display.console.print(f"[red]{ticker} 데이터를 불러올 수 없습니다.[/red]")
        return

    q = all_quotes[0]
    display.print_movers_table([q] if q.change_pct >= 0 else [], [q] if q.change_pct < 0 else [])

    sentiment = sentiment_analyzer.analyze(ticker)
    sig = analysis_engine.analyze(q, sentiment)

    display.print_signal_card(sig, sentiment)

    # Show all news articles
    if sentiment.top_articles:
        display.print_rule("뉴스 기사 전체")
        for art in sentiment.top_articles:
            sent_color = "green" if art.boosted_score > 0.1 else ("red" if art.boosted_score < -0.1 else "white")
            display.console.print(
                f"  [{sent_color}]{art.boosted_score:+.2f}[/{sent_color}]  "
                f"[dim]{art.source}[/dim]  {art.title}"
            )
        display.console.print()

    display.print_upcoming_events(calendar.get_upcoming(7))


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="미국 주식 장중 급등락 분석 시스템",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
예시:
  python main.py                    # 1회 분석
  python main.py --loop             # 60초 간격 반복
  python main.py --ticker NVDA      # NVDA 상세 분석
  python main.py --threshold 2.0    # 급등락 기준 2%
  python main.py --top 20           # 상위 20개 분석
  python main.py --force            # 장외시간도 실행
        """,
    )
    parser.add_argument("--ticker", "-t", type=str, help="특정 종목 상세 분석")
    parser.add_argument("--loop", "-l", action="store_true", help="반복 스캔 모드")
    parser.add_argument("--interval", "-i", type=int, default=60, help="반복 간격(초), 기본 60")
    parser.add_argument("--threshold", type=float, default=3.0, help="급등락 % 기준 (기본 3.0)")
    parser.add_argument("--top", type=int, default=10, help="상위 N개 분석 (기본 10)")
    parser.add_argument("--force", "-f", action="store_true", help="장외시간도 강제 실행")
    parser.add_argument("--verbose", "-v", action="store_true", help="상세 로그")
    return parser.parse_args()


def main() -> None:
    args = parse_args()

    if args.verbose:
        logging.getLogger().setLevel(logging.DEBUG)

    # Apply CLI overrides to config
    CONFIG.scanner.surge_threshold = args.threshold
    CONFIG.scanner.plunge_threshold = -args.threshold
    CONFIG.scanner.top_n = args.top

    # Build components
    scanner = MoverScanner(CONFIG.scanner)
    sentiment_analyzer = SentimentAnalyzer(CONFIG.sentiment.newsapi_key)
    calendar = EventCalendar(CONFIG.fomc)
    engine = AnalysisEngine(calendar)
    display = TerminalDisplay()

    if args.ticker:
        run_single_ticker(args.ticker.upper(), scanner, sentiment_analyzer, engine, display, calendar)
        return

    if args.loop:
        display.console.print(f"[bold green]루프 모드: {args.interval}초 간격 스캔[/bold green]")
        while True:
            try:
                run_scan(scanner, sentiment_analyzer, engine, display, calendar, args)
                display.console.print(f"[dim]다음 스캔: {args.interval}초 후...[/dim]\n")
                time.sleep(args.interval)
            except KeyboardInterrupt:
                display.console.print("\n[yellow]스캔 종료[/yellow]")
                sys.exit(0)
    else:
        run_scan(scanner, sentiment_analyzer, engine, display, calendar, args)


if __name__ == "__main__":
    main()
