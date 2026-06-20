"""
미국 주식 장중 급등락 분석 시스템 (Polygon.io 실시간 데이터)
US Stock Intraday Mover & Investment Analysis System

Usage:
    python main.py               # 1회 스캔 + 분석
    python main.py --loop        # 60초 간격 반복 스캔
    python main.py --ticker NVDA # 특정 종목 상세 분석
    python main.py --top 20      # 상위 20개 표시
    python main.py --threshold 2 # 급등락 기준 2%
    python main.py --demo        # 오프라인 데모 모드
"""
import argparse
import logging
import sys
import time
from datetime import datetime
from typing import List, Optional

import pytz

from config.settings import CONFIG
from src.scanner.movers import MoverType, StockQuote
from src.scanner.polygon_scanner import PolygonMoverScanner
from src.sentiment.analyzer import SentimentAnalyzer, SentimentResult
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
    t = (now.hour, now.minute)
    return (9, 30) <= t < (16, 0)


def analyze_movers(
    movers: List[StockQuote],
    sentiment_analyzer: SentimentAnalyzer,
    engine: AnalysisEngine,
    display: TerminalDisplay,
    top_n: int,
) -> tuple[List[InvestmentSignal], dict]:
    """공통 분석 로직: 심리 분석 + 투자 신호 생성."""
    signals: List[InvestmentSignal] = []
    sentiments = {}

    for q in movers[:top_n]:
        sentiment = sentiment_analyzer.analyze(q.ticker)
        sentiments[q.ticker] = sentiment
        sig = engine.analyze(q, sentiment)
        signals.append(sig)

    return signals, sentiments


def run_scan(
    scanner: PolygonMoverScanner,
    sentiment_analyzer: SentimentAnalyzer,
    engine: AnalysisEngine,
    display: TerminalDisplay,
    calendar: EventCalendar,
    args: argparse.Namespace,
) -> None:
    display.print_header(calendar)

    today_events = calendar.get_today()
    if today_events:
        display.print_today_events(today_events)

    if not is_market_hours() and not args.force:
        display.print_market_closed()
        display.console.print(
            "[dim]--force 플래그를 추가하면 장외시간에도 실행됩니다.[/dim]\n"
        )
        display.print_upcoming_events(calendar.get_upcoming(14))
        _print_fomc_notes(display, calendar)
        return

    display.print_scanning()

    try:
        surges, plunges = scanner.scan()
    except Exception as e:
        display.console.print(f"[red]스캔 실패: {e}[/red]")
        display.console.print("[dim]API 키와 네트워크 상태를 확인하세요.[/dim]")
        return

    display.print_movers_table(surges, plunges)

    all_movers = surges + plunges
    if not all_movers:
        display.console.print("[yellow]현재 급등락 기준 조건 충족 종목 없음[/yellow]")
        display.print_upcoming_events(calendar.get_upcoming(14))
        return

    display.print_rule(f"상위 {min(args.top, len(all_movers))}개 종목 심층 분석")
    signals, sentiments = analyze_movers(all_movers, sentiment_analyzer, engine, display, args.top)

    ranked = engine.rank_opportunities(signals)
    display.print_signals_summary(ranked)

    high_conf = [s for s in ranked if s.confidence >= 60]
    if high_conf:
        display.print_rule(f"고신뢰 신호 ({len(high_conf)}개) 상세")
        for sig in high_conf[:5]:
            display.print_signal_card(sig, sentiments.get(sig.ticker))
            display.console.print()

    display.print_upcoming_events(calendar.get_upcoming(14))
    _print_fomc_notes(display, calendar)


def run_single_ticker(
    ticker: str,
    scanner: PolygonMoverScanner,
    sentiment_analyzer: SentimentAnalyzer,
    engine: AnalysisEngine,
    display: TerminalDisplay,
    calendar: EventCalendar,
) -> None:
    display.print_header(calendar)
    display.print_rule(f"{ticker} 심층 분석")

    raw = scanner.client.snapshot_single(ticker)
    if not raw:
        display.console.print(f"[red]{ticker} 데이터를 불러올 수 없습니다.[/red]")
        return

    # snapshot_single 응답을 파싱
    orig_thresh = (scanner.config.surge_threshold, scanner.config.plunge_threshold)
    scanner.config.surge_threshold = 0.0
    scanner.config.plunge_threshold = 0.0
    q = scanner._parse_snapshot(raw)
    scanner.config.surge_threshold, scanner.config.plunge_threshold = orig_thresh

    if not q:
        display.console.print(f"[red]{ticker} 파싱 실패[/red]")
        return

    display.print_movers_table(
        [q] if q.change_pct >= 0 else [],
        [q] if q.change_pct < 0 else [],
    )

    sentiment = sentiment_analyzer.analyze(ticker)
    sig = engine.analyze(q, sentiment)
    display.print_signal_card(sig, sentiment)

    if sentiment.top_articles:
        display.print_rule("뉴스 기사 분석")
        for art in sentiment.top_articles:
            c = "green" if art.boosted_score > 0.1 else ("red" if art.boosted_score < -0.1 else "white")
            display.console.print(
                f"  [{c}]{art.boosted_score:+.2f}[/{c}]  [dim]{art.source}[/dim]  {art.title}"
            )

    display.print_upcoming_events(calendar.get_upcoming(7))
    _print_fomc_notes(display, calendar)


def _print_fomc_notes(display: TerminalDisplay, calendar: EventCalendar) -> None:
    fomc = calendar.get_fomc_context()
    display.console.print("[bold yellow]📌 FOMC 투자 전략 노트:[/bold yellow]")
    for note in fomc.get("notes", []):
        display.console.print(f"  [cyan]•[/cyan] {note}")
    display.console.print()


def run_demo(args: argparse.Namespace) -> None:
    """네트워크 없이 시뮬레이션 데이터로 실행."""
    from src.scanner.demo_data import get_demo_quotes
    from src.sentiment.demo_sentiment import get_demo_sentiment

    calendar = EventCalendar(CONFIG.fomc)
    engine = AnalysisEngine(calendar)
    display = TerminalDisplay()

    display.print_header(calendar)
    today_events = calendar.get_today()
    if today_events:
        display.print_today_events(today_events)

    all_quotes = get_demo_quotes()

    if args.ticker:
        t = args.ticker.upper()
        q = next((x for x in all_quotes if x.ticker == t), None)
        if not q:
            display.console.print(f"[red]데모 데이터에 {t} 없음[/red]")
            display.console.print(f"[dim]사용 가능: {', '.join(x.ticker for x in all_quotes)}[/dim]")
            return
        sentiment = get_demo_sentiment(t)
        sig = engine.analyze(q, sentiment)
        display.print_movers_table(
            [q] if q.mover_type == MoverType.SURGE else [],
            [q] if q.mover_type == MoverType.PLUNGE else [],
        )
        display.print_signal_card(sig, sentiment)
        if sentiment.top_articles:
            display.print_rule("뉴스 분석")
            for art in sentiment.top_articles:
                c = "green" if art.boosted_score > 0.1 else ("red" if art.boosted_score < -0.1 else "white")
                display.console.print(f"  [{c}]{art.boosted_score:+.2f}[/{c}]  [dim]{art.source}[/dim]  {art.title}")
        display.print_upcoming_events(calendar.get_upcoming(7))
        return

    surges = sorted([q for q in all_quotes if q.mover_type == MoverType.SURGE], key=lambda q: q.urgency_score, reverse=True)
    plunges = sorted([q for q in all_quotes if q.mover_type == MoverType.PLUNGE], key=lambda q: q.urgency_score, reverse=True)
    display.print_movers_table(surges, plunges)

    top_movers = (surges + plunges)[:args.top]
    display.print_rule(f"상위 {len(top_movers)}개 심층 분석")
    signals, sentiments = [], {}
    for q in top_movers:
        s = get_demo_sentiment(q.ticker)
        sentiments[q.ticker] = s
        signals.append(engine.analyze(q, s))

    ranked = engine.rank_opportunities(signals)
    display.print_signals_summary(ranked)

    for sig in [s for s in ranked if s.confidence >= 60][:4]:
        display.print_signal_card(sig, sentiments.get(sig.ticker))
        display.console.print()

    display.print_upcoming_events(calendar.get_upcoming(14))
    _print_fomc_notes(display, calendar)
    display.console.print("[dim]※ 데모 모드 — 실제 거래 시 --demo 없이 실행하세요.[/dim]")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="미국 주식 장중 급등락 분석 시스템 (Polygon.io)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
예시:
  python main.py                    # 1회 분석 (실시간)
  python main.py --loop             # 60초 간격 반복
  python main.py --ticker NVDA      # NVDA 상세 분석
  python main.py --threshold 2.0    # 급등락 기준 2%
  python main.py --top 20           # 상위 20개 분석
  python main.py --force            # 장외시간도 실행
  python main.py --demo             # 오프라인 데모 모드
        """,
    )
    parser.add_argument("--ticker", "-t", type=str, help="특정 종목 상세 분석")
    parser.add_argument("--loop", "-l", action="store_true", help="반복 스캔 모드")
    parser.add_argument("--interval", "-i", type=int, default=60, help="반복 간격(초)")
    parser.add_argument("--threshold", type=float, default=3.0, help="급등락 기준 % (기본 3.0)")
    parser.add_argument("--top", type=int, default=10, help="상위 N개 분석 (기본 10)")
    parser.add_argument("--force", "-f", action="store_true", help="장외시간도 강제 실행")
    parser.add_argument("--demo", action="store_true", help="오프라인 데모 모드")
    parser.add_argument("--verbose", "-v", action="store_true", help="상세 로그")
    return parser.parse_args()


def main() -> None:
    args = parse_args()

    if args.verbose:
        logging.getLogger().setLevel(logging.DEBUG)

    # 데모 모드
    if args.demo:
        run_demo(args)
        return

    # API 키 확인
    api_key = CONFIG.polygon.api_key
    if not api_key:
        print(
            "오류: POLYGON_API_KEY가 설정되지 않았습니다.\n"
            ".env 파일에 POLYGON_API_KEY=<키> 를 추가하거나\n"
            "환경변수로 설정하세요.\n\n"
            "데모 모드 실행: python main.py --demo"
        )
        sys.exit(1)

    CONFIG.scanner.surge_threshold = args.threshold
    CONFIG.scanner.plunge_threshold = -args.threshold
    CONFIG.scanner.top_n = args.top

    scanner = PolygonMoverScanner(CONFIG.scanner, api_key)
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
