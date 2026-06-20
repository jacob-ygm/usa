"""
Streamlit 기반 미국 주식 장중 급등락 분석 대시보드

실행:
    streamlit run streamlit_app.py

사이드바에서:
  - 데모 모드 / 실시간(Polygon) 전환
  - 급등락 기준 % 조정
  - 자동 새로고침 간격 설정
"""

import os
from datetime import datetime, date
from typing import List, Optional

import pandas as pd
import plotly.graph_objects as go
import pytz
import streamlit as st
from dotenv import load_dotenv
from streamlit_autorefresh import st_autorefresh

load_dotenv()

from config.settings import CONFIG
from src.scanner.movers import MoverType, StockQuote
from src.sentiment.analyzer import SentimentAnalyzer, SentimentResult
from src.events.calendar import EventCalendar, MarketEvent
from src.analysis.engine import AnalysisEngine, InvestmentSignal, SignalType

ET = pytz.timezone("America/New_York")

# ── Page config ──────────────────────────────────────────────────────────
st.set_page_config(
    page_title="🇺🇸 미국 주식 급등락 분석",
    page_icon="📈",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ── Custom CSS ────────────────────────────────────────────────────────────
st.markdown("""
<style>
  .metric-card {
    background: #1e1e2e;
    border-radius: 10px;
    padding: 16px 20px;
    border-left: 4px solid;
    margin-bottom: 8px;
  }
  .surge-card  { border-color: #00d26a; }
  .plunge-card { border-color: #f7454f; }
  .neutral-card{ border-color: #f4c542; }
  .big-num { font-size: 1.6rem; font-weight: 700; }
  .ticker-label { font-size: 1.1rem; color: #aaa; }
  .signal-STRONG_BUY   { color: #00d26a; font-weight: 700; }
  .signal-BUY          { color: #4ade80; }
  .signal-WATCH        { color: #f4c542; }
  .signal-AVOID        { color: #fb923c; }
  .signal-SELL         { color: #f87171; }
  .signal-STRONG_SELL  { color: #f7454f; font-weight: 700; }
  div[data-testid="stExpander"] { border: 1px solid #333; border-radius: 8px; margin-bottom: 6px; }
</style>
""", unsafe_allow_html=True)


# ── Shared singletons ─────────────────────────────────────────────────────
@st.cache_resource
def get_calendar():
    return EventCalendar(CONFIG.fomc)

@st.cache_resource
def get_engine():
    return AnalysisEngine(get_calendar())

@st.cache_resource
def get_sentiment_analyzer():
    return SentimentAnalyzer(os.getenv("NEWSAPI_KEY", ""))


# ── Data fetch (cached per interval) ─────────────────────────────────────
@st.cache_data(ttl=60)
def fetch_live_data(threshold: float, top_n: int, api_key: str):
    from src.scanner.polygon_scanner import PolygonMoverScanner
    CONFIG.scanner.surge_threshold = threshold
    CONFIG.scanner.plunge_threshold = -threshold
    CONFIG.scanner.top_n = top_n
    scanner = PolygonMoverScanner(CONFIG.scanner, api_key)
    return scanner.scan()

@st.cache_data(ttl=300)
def fetch_demo_data(threshold: float, top_n: int):
    from src.scanner.demo_data import get_demo_quotes
    CONFIG.scanner.surge_threshold = threshold
    CONFIG.scanner.plunge_threshold = -threshold
    all_q = get_demo_quotes()
    surges = sorted([q for q in all_q if q.mover_type == MoverType.SURGE], key=lambda q: q.urgency_score, reverse=True)
    plunges = sorted([q for q in all_q if q.mover_type == MoverType.PLUNGE], key=lambda q: q.urgency_score, reverse=True)
    return surges[:top_n], plunges[:top_n]

@st.cache_data(ttl=600)
def fetch_sentiment_demo(ticker: str):
    from src.sentiment.demo_sentiment import get_demo_sentiment
    return get_demo_sentiment(ticker)

@st.cache_data(ttl=600)
def fetch_sentiment_live(ticker: str):
    analyzer = get_sentiment_analyzer()
    return analyzer.analyze(ticker)


def is_market_open() -> bool:
    now = datetime.now(ET)
    if now.weekday() >= 5:
        return False
    return (9, 30) <= (now.hour, now.minute) < (16, 0)


# ═══════════════════════════════════════════════════════════════════════════
#  SIDEBAR
# ═══════════════════════════════════════════════════════════════════════════
def render_sidebar() -> dict:
    with st.sidebar:
        st.title("⚙️ 설정")
        st.divider()

        mode = st.radio(
            "데이터 소스",
            options=["🔴 실시간 (Polygon.io)", "🟡 데모 (시뮬레이션)"],
            index=1,
            help="실시간: Polygon.io API 키 필요 / 데모: 오프라인 시뮬레이션"
        )
        is_demo = "데모" in mode

        api_key = ""
        if not is_demo:
            api_key = st.text_input(
                "Polygon API Key",
                value=os.getenv("POLYGON_API_KEY", ""),
                type="password",
                help=".env 파일의 POLYGON_API_KEY 값이 자동으로 입력됩니다",
            )

        st.divider()
        threshold = st.slider("급등락 기준 (%)", 1.0, 10.0, 3.0, 0.5,
                              help="이 % 이상 움직인 종목을 급등/급락으로 분류")
        top_n = st.slider("상위 종목 수", 5, 20, 10)

        st.divider()
        auto_refresh = st.checkbox("자동 새로고침", value=True)
        refresh_sec = 60
        if auto_refresh:
            refresh_sec = st.select_slider(
                "새로고침 간격",
                options=[30, 60, 120, 300],
                value=60,
                format_func=lambda s: f"{s}초" if s < 60 else f"{s//60}분",
            )

        st.divider()
        st.caption("📌 면책고지")
        st.caption("본 시스템은 교육·참고 목적입니다. 실제 투자 결정은 본인 책임입니다.")

    return {
        "is_demo": is_demo,
        "api_key": api_key,
        "threshold": threshold,
        "top_n": top_n,
        "auto_refresh": auto_refresh,
        "refresh_sec": refresh_sec,
    }


# ═══════════════════════════════════════════════════════════════════════════
#  HEADER — 시장 상태 + FOMC
# ═══════════════════════════════════════════════════════════════════════════
def render_header(calendar: EventCalendar, is_demo: bool) -> None:
    now_et = datetime.now(ET)
    market_open = is_market_open()

    col_title, col_time, col_market = st.columns([3, 2, 2])
    with col_title:
        st.markdown("## 🇺🇸 미국 주식 장중 급등락 분석")
    with col_time:
        st.metric("현재 시각 (ET)", now_et.strftime("%H:%M:%S"))
    with col_market:
        if is_demo:
            st.metric("모드", "🟡 데모 시뮬레이션")
        elif market_open:
            st.metric("시장 상태", "🟢 개장 중")
        else:
            st.metric("시장 상태", "🔴 장 마감")

    # FOMC 배너
    ctx = calendar.get_fomc_context()
    status = ctx.get("fomc_status", {})
    rate = ctx.get("current_rate_est", 0)
    vol = ctx.get("volatility_level", "normal")
    next_mtg = status.get("next_meeting", "-")
    days = status.get("days_to_next", "-")

    vol_badge = {
        "very_high": "🔴 매우 높음", "high": "🟠 높음",
        "elevated": "🟡 상승", "normal": "🟢 보통",
    }.get(vol, "보통")

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("FFR 기준금리 (추정)", f"{rate:.2f}%")
    c2.metric("FOMC 변동성", vol_badge)
    c3.metric("다음 FOMC", str(next_mtg))
    c4.metric("D-Day", f"D-{days}" if isinstance(days, int) else "-")

    # FOMC 노트
    notes = ctx.get("notes", [])
    if notes:
        st.info("  |  ".join(notes[:2]))


# ═══════════════════════════════════════════════════════════════════════════
#  TODAY'S EVENTS
# ═══════════════════════════════════════════════════════════════════════════
def render_today_events(calendar: EventCalendar) -> None:
    events = calendar.get_today()
    if not events:
        return
    st.divider()
    st.markdown("### ⚠️ 오늘의 주요 이벤트")
    for ev in events:
        impact_color = {"HIGH": "🔴", "MEDIUM": "🟡", "LOW": "🟢"}.get(ev.impact, "")
        st.warning(f"{impact_color} **{ev.title}** ({ev.time_et} ET) — {ev.description}")


# ═══════════════════════════════════════════════════════════════════════════
#  MOVER TABLES
# ═══════════════════════════════════════════════════════════════════════════
def quotes_to_df(quotes: List[StockQuote]) -> pd.DataFrame:
    rows = []
    for q in quotes:
        cap = q.market_cap
        if cap >= 1e12:
            cap_str = f"${cap/1e12:.1f}T"
        elif cap >= 1e9:
            cap_str = f"${cap/1e9:.1f}B"
        else:
            cap_str = "-"
        rows.append({
            "티커": q.ticker,
            "현재가": f"${q.price:,.2f}",
            "등락률": q.change_pct,
            "시가대비": q.change_from_open_pct,
            "거래량비율": q.volume_ratio,
            "시총": cap_str,
            "신호강도": q.urgency_score,
        })
    return pd.DataFrame(rows)


def render_mover_tables(surges: List[StockQuote], plunges: List[StockQuote]) -> None:
    st.divider()
    col_s, col_p = st.columns(2)

    with col_s:
        st.markdown(f"### 🔺 급등 TOP {len(surges)}")
        if surges:
            df = quotes_to_df(surges)
            st.dataframe(
                df.style
                  .background_gradient(subset=["등락률"], cmap="Greens")
                  .format({"등락률": "{:+.2f}%", "시가대비": "{:+.2f}%",
                           "거래량비율": "{:.1f}x", "신호강도": "{:.1f}"}),
                use_container_width=True,
                hide_index=True,
            )
        else:
            st.info("급등 종목 없음")

    with col_p:
        st.markdown(f"### 🔻 급락 TOP {len(plunges)}")
        if plunges:
            df = quotes_to_df(plunges)
            st.dataframe(
                df.style
                  .background_gradient(subset=["등락률"], cmap="Reds_r")
                  .format({"등락률": "{:+.2f}%", "시가대비": "{:+.2f}%",
                           "거래량비율": "{:.1f}x", "신호강도": "{:.1f}"}),
                use_container_width=True,
                hide_index=True,
            )
        else:
            st.info("급락 종목 없음")


# ═══════════════════════════════════════════════════════════════════════════
#  SIGNAL BAR CHART
# ═══════════════════════════════════════════════════════════════════════════
def render_signal_chart(signals: List[InvestmentSignal]) -> None:
    if not signals:
        return

    tickers = [s.ticker for s in signals]
    changes = [s.price_change_pct for s in signals]
    confidences = [s.confidence for s in signals]
    colors = [
        "#00d26a" if c > 0 else "#f7454f" for c in changes
    ]

    fig = go.Figure()
    fig.add_trace(go.Bar(
        x=tickers, y=changes,
        name="등락률 (%)",
        marker_color=colors,
        text=[f"{v:+.1f}%" for v in changes],
        textposition="outside",
        yaxis="y",
    ))
    fig.add_trace(go.Scatter(
        x=tickers, y=confidences,
        name="신뢰도 (점)",
        mode="lines+markers",
        marker=dict(size=10, color="#f4c542"),
        line=dict(color="#f4c542", width=2, dash="dot"),
        yaxis="y2",
    ))
    fig.update_layout(
        title="종목별 등락률 & 신호 신뢰도",
        yaxis=dict(title="등락률 (%)", zeroline=True, zerolinecolor="#555"),
        yaxis2=dict(title="신뢰도 (점)", overlaying="y", side="right",
                    range=[0, 100]),
        legend=dict(orientation="h", y=1.1),
        height=350,
        paper_bgcolor="#0e1117",
        plot_bgcolor="#0e1117",
        font=dict(color="#fff"),
        margin=dict(t=60, b=20),
    )
    st.plotly_chart(fig, use_container_width=True)


# ═══════════════════════════════════════════════════════════════════════════
#  SIGNAL CARDS
# ═══════════════════════════════════════════════════════════════════════════
_SIGNAL_CSS = {
    SignalType.STRONG_BUY:  ("#00d26a", "강력 매수 💚"),
    SignalType.BUY:         ("#4ade80", "매수 고려 🟢"),
    SignalType.WATCH:       ("#f4c542", "모니터링 🟡"),
    SignalType.AVOID:       ("#fb923c", "관망 🟠"),
    SignalType.SELL:        ("#f87171", "매도 고려 🔴"),
    SignalType.STRONG_SELL: ("#f7454f", "강력 매도 ❌"),
}

def render_signal_cards(
    signals: List[InvestmentSignal],
    sentiments: dict,
) -> None:
    st.divider()
    st.markdown("### 📋 투자 신호 상세")

    for sig in signals:
        color, label = _SIGNAL_CSS.get(sig.signal, ("#888", sig.signal.value))
        sent = sentiments.get(sig.ticker)
        sent_score = sent.avg_score if sent else 0
        sent_label = sent.label if sent else "-"

        with st.expander(
            f"**{sig.ticker}** — {label}  |  신뢰도 {sig.confidence:.0f}점  |  {sig.price_change_pct:+.2f}%",
            expanded=(sig.confidence >= 70),
        ):
            c1, c2, c3, c4 = st.columns(4)
            c1.metric("진입가", f"${sig.entry_price:,.2f}")
            c2.metric("손절가", f"${sig.stop_loss:,.2f}", delta=f"{sig.stop_loss - sig.entry_price:+.2f}")
            c3.metric("목표가", f"${sig.target_price:,.2f}", delta=f"{sig.target_price - sig.entry_price:+.2f}")
            c4.metric("손익비", f"{sig.risk_reward:.1f} : 1")

            col_a, col_b = st.columns(2)

            with col_a:
                st.markdown("**✅ 매수 근거**")
                for r in sig.reasons:
                    st.markdown(f"- {r}")

            with col_b:
                st.markdown("**⚠️ 리스크 요인**")
                for r in sig.risks:
                    st.markdown(f"- {r}")

            # 심리 분석
            if sent:
                st.markdown("---")
                sc1, sc2, sc3, sc4 = st.columns(4)
                sc1.metric("심리 점수", f"{sent_score:+.2f}", help="-1(매우 부정) ~ +1(매우 긍정)")
                sc2.metric("심리 판단", sent_label)
                sc3.metric("강세 기사", f"{sent.bullish_count}건")
                sc4.metric("약세 기사", f"{sent.bearish_count}건")

                if sent.top_articles:
                    st.markdown("**📰 주요 뉴스**")
                    for art in sent.top_articles[:4]:
                        badge = "🟢" if art.boosted_score > 0.1 else ("🔴" if art.boosted_score < -0.1 else "⚪")
                        st.markdown(
                            f"{badge} `{art.boosted_score:+.2f}` &nbsp; **[{art.source}]** {art.title}",
                            unsafe_allow_html=True,
                        )

            st.markdown(f"<small style='color:#888'>거시 환경: {sig.fomc_impact}</small>", unsafe_allow_html=True)


# ═══════════════════════════════════════════════════════════════════════════
#  UPCOMING EVENTS TABLE
# ═══════════════════════════════════════════════════════════════════════════
def render_upcoming_events(calendar: EventCalendar) -> None:
    events = calendar.get_upcoming(14)
    if not events:
        return
    st.divider()
    st.markdown("### 📅 향후 14일 주요 이벤트")
    rows = []
    for ev in events[:12]:
        d = ev.days_until
        d_str = "🔴 오늘" if d == 0 else (f"🟡 D-{d}" if d <= 3 else f"D-{d}")
        impact_icon = {"HIGH": "🔴 높음", "MEDIUM": "🟡 중간", "LOW": "🟢 낮음"}.get(ev.impact, "")
        rows.append({
            "날짜": str(ev.date),
            "D-Day": d_str,
            "이벤트": ev.title,
            "시간(ET)": ev.time_et or "-",
            "영향도": impact_icon,
        })
    st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)


# ═══════════════════════════════════════════════════════════════════════════
#  MAIN
# ═══════════════════════════════════════════════════════════════════════════
def main():
    cfg = render_sidebar()
    calendar = get_calendar()
    engine = get_engine()

    # 자동 새로고침
    if cfg["auto_refresh"]:
        st_autorefresh(interval=cfg["refresh_sec"] * 1000, key="autorefresh")

    render_header(calendar, cfg["is_demo"])
    render_today_events(calendar)

    # ── 데이터 로드 ───────────────────────────────────────────────────────
    with st.spinner("데이터 수신 중..."):
        try:
            if cfg["is_demo"]:
                surges, plunges = fetch_demo_data(cfg["threshold"], cfg["top_n"])
                get_sent = fetch_sentiment_demo
            else:
                if not cfg["api_key"]:
                    st.error("Polygon API 키를 사이드바에 입력하세요.")
                    st.stop()
                surges, plunges = fetch_live_data(cfg["threshold"], cfg["top_n"], cfg["api_key"])
                get_sent = fetch_sentiment_live
        except Exception as e:
            st.error(f"데이터 로드 실패: {e}")
            st.stop()

    # ── 핵심 지표 요약 ────────────────────────────────────────────────────
    total = len(surges) + len(plunges)
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("급등 종목", f"{len(surges)}개", delta=f"≥+{cfg['threshold']}%")
    m2.metric("급락 종목", f"{len(plunges)}개", delta=f"≤-{cfg['threshold']}%", delta_color="inverse")
    if surges:
        top_s = surges[0]
        m3.metric(f"최대 급등 ({top_s.ticker})", f"{top_s.change_pct:+.2f}%",
                  delta=f"거래량 {top_s.volume_ratio:.1f}x")
    if plunges:
        top_p = plunges[0]
        m4.metric(f"최대 급락 ({top_p.ticker})", f"{top_p.change_pct:+.2f}%",
                  delta=f"거래량 {top_p.volume_ratio:.1f}x", delta_color="inverse")

    render_mover_tables(surges, plunges)

    # ── 투자 신호 분석 ────────────────────────────────────────────────────
    all_movers = surges + plunges
    if not all_movers:
        st.info("현재 급등락 조건에 해당하는 종목이 없습니다. 기준 %를 낮춰보세요.")
        render_upcoming_events(calendar)
        return

    signals = []
    sentiments = {}
    for q in all_movers:
        sent = get_sent(q.ticker)
        sentiments[q.ticker] = sent
        sig = engine.analyze(q, sent)
        signals.append(sig)

    ranked = engine.rank_opportunities(signals)

    render_signal_chart(ranked)
    render_signal_cards(ranked, sentiments)
    render_upcoming_events(calendar)

    # 마지막 업데이트 시각
    st.divider()
    now_et = datetime.now(ET)
    st.caption(f"마지막 업데이트: {now_et.strftime('%Y-%m-%d %H:%M:%S ET')}  |  "
               f"{'데모 모드' if cfg['is_demo'] else 'Polygon.io 실시간'}")


if __name__ == "__main__":
    main()
