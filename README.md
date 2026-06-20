# 🇺🇸 미국 주식 장중 급등락 분석 시스템

미국 증시 장 중 실시간으로 급등/급락 종목을 탐지하고,  
**뉴스 심리도 + FOMC 정책 컨텍스트**를 결합한 투자 분석 신호를 제공합니다.

---

## 주요 기능

| 모듈 | 설명 |
|------|------|
| **급등락 스캐너** | 전체 관심 종목 중 ±3% 이상 급변 종목 자동 탐지, 거래량 비율 분석 |
| **뉴스 심리 분석** | Yahoo Finance RSS / Finviz / Google News 뉴스 수집 → VADER + 금융 키워드 감성 점수화 |
| **FOMC 캘린더** | 2025-2026 FOMC 일정, 기준금리 추정, 매파/비둘기파 환경 판단 |
| **경제 캘린더** | CPI, NFP, PCE, GDP 등 주요 발표 일정 및 영향도 표시 |
| **투자 신호 엔진** | 가격 모멘텀 × 거래량 × 심리 × 매크로 → 매수/매도/관망 신호 + 손익비 계산 |
| **터미널 대시보드** | Rich 기반 컬러 대시보드 (급등락 테이블, 신호 카드, 이벤트 캘린더) |

---

## 설치

```bash
pip install -r requirements.txt
python -m nltk.downloader vader_lexicon  # VADER 사전 다운로드 (최초 1회)
```

---

## 실행

```bash
# 1회 전체 스캔 + 분석
python main.py

# 60초 간격 반복 스캔 (모니터링 모드)
python main.py --loop

# 특정 종목 심층 분석
python main.py --ticker NVDA

# 급등락 기준 조정 (기본 3%)
python main.py --threshold 2.0

# 상위 20개 분석
python main.py --top 20

# 장외시간도 강제 실행 (최근 종가 기준)
python main.py --force
```

---

## 투자 신호 등급

| 등급 | 설명 |
|------|------|
| **강력 매수** | 신뢰도 75점+ : 가격 급등 + 거래량 폭증 + 뉴스 긍정 |
| **매수 고려** | 신뢰도 62-75점 |
| **모니터링** | 신뢰도 45-62점 : 추가 확인 후 판단 |
| **관망** | 신뢰도 35-45점 : 고위험 구간 |
| **매도 고려** | 신뢰도 25-35점 |
| **강력 매도** | 신뢰도 25점 미만 : 가격 급락 + 거래량 폭증 + 뉴스 부정 |

---

## FOMC 분석 로직

- **기준금리 추적**: 2022년 이후 모든 FOMC 결정 이력 내재화 → 현재 FFR 자동 추정
- **FOMC 주간 경고**: 발표 7일 전부터 변동성 상승 경고
- **금리 환경 바이어스**:
  - 고금리(≥4.5%): 성장주 불리, 가치주·배당주 선호
  - 저금리(≤2.0%): 기술주·성장주 유리
- **FOMC 당일**: 변동성 최고 등급, 포지션 축소 권장

---

## 심리 분석 소스

1. **Yahoo Finance RSS** — 티커별 최신 뉴스
2. **Finviz** — 실시간 금융 뉴스
3. **Google News RSS** — 광범위 뉴스
4. **NewsAPI** (선택) — `NEWSAPI_KEY` 환경변수 설정 시 활성화

### VADER + 금융 키워드 부스트

기본 VADER 감성 점수에 금융 도메인 특화 키워드 점수를 추가합니다:
- 긍정: `beat`, `surge`, `upgrade`, `bullish`, `rate cut`, `dovish` 등
- 부정: `miss`, `plunge`, `downgrade`, `bearish`, `recession`, `hawkish` 등

---

## 테스트

```bash
python -m pytest tests/ -v
```

---

## 주의사항

> **이 시스템은 교육/참고 목적의 분석 도구입니다.**  
> 실제 투자 결정은 본인의 판단과 책임하에 이루어져야 하며,  
> 과거 데이터 및 심리 분석이 미래 수익을 보장하지 않습니다.

---

## 아키텍처

```
main.py
├── config/
│   └── settings.py          # 전체 설정 (임계값, FOMC 날짜 등)
└── src/
    ├── scanner/
    │   ├── movers.py         # 급등락 스캐너 (yfinance)
    │   └── technicals.py     # RSI, VWAP, 볼린저밴드
    ├── sentiment/
    │   └── analyzer.py       # 뉴스 수집 + VADER 감성 분석
    ├── events/
    │   └── calendar.py       # FOMC + 경제 캘린더
    ├── analysis/
    │   └── engine.py         # 투자 신호 엔진 (종합 점수화)
    └── display/
        └── terminal.py       # Rich 터미널 대시보드
```
