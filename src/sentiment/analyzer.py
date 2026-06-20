"""
News sentiment analysis for stock tickers.
Sources: Yahoo Finance RSS, finviz, Google News RSS.
Scoring: VADER (financial domain tuned) + keyword boosts.
"""
import logging
import re
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Dict, List, Optional
from urllib.parse import quote_plus

import requests
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

# Lazy-import VADER to avoid startup penalty
_vader = None

def _get_vader():
    global _vader
    if _vader is None:
        try:
            from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer
            _vader = SentimentIntensityAnalyzer()
        except ImportError:
            logger.warning("vaderSentiment not installed — sentiment scoring disabled")
    return _vader


# Financial domain lexicon boosts (additive to VADER)
FINANCIAL_BOOSTS: Dict[str, float] = {
    # Bullish keywords
    "beat": 0.3, "beats": 0.3, "surge": 0.4, "surges": 0.4, "soar": 0.4,
    "rally": 0.3, "upgrade": 0.35, "raised": 0.2, "record": 0.25,
    "breakout": 0.35, "bullish": 0.4, "buy": 0.2, "outperform": 0.35,
    "strong": 0.2, "positive": 0.15, "growth": 0.2, "profit": 0.25,
    "revenue": 0.1, "acquisition": 0.15, "partnership": 0.2, "dividend": 0.1,
    # Bearish keywords
    "miss": -0.3, "misses": -0.3, "plunge": -0.4, "crash": -0.5,
    "downgrade": -0.35, "lowered": -0.2, "warning": -0.3, "concern": -0.2,
    "bearish": -0.4, "sell": -0.2, "underperform": -0.35, "cut": -0.25,
    "loss": -0.3, "layoff": -0.35, "recall": -0.3, "fraud": -0.5,
    "investigation": -0.35, "lawsuit": -0.3, "bankruptcy": -0.6,
    "default": -0.4, "inflation": -0.15, "recession": -0.35,
    "rate hike": -0.25, "hawkish": -0.3, "tightening": -0.2,
    # FOMC/Fed specific
    "fed cut": 0.35, "rate cut": 0.35, "dovish": 0.3, "pivot": 0.25,
    "pause": 0.15, "hold": 0.05, "fed hike": -0.25,
}

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    )
}


@dataclass
class NewsArticle:
    title: str
    source: str
    url: str
    published: Optional[datetime] = None
    raw_score: float = 0.0           # VADER compound [-1, 1]
    boosted_score: float = 0.0       # after financial keyword boost
    keywords_found: List[str] = field(default_factory=list)

    @property
    def sentiment_label(self) -> str:
        s = self.boosted_score
        if s >= 0.3:
            return "긍정 (Bullish)"
        if s <= -0.3:
            return "부정 (Bearish)"
        return "중립 (Neutral)"


@dataclass
class SentimentResult:
    ticker: str
    avg_score: float                 # [-1, 1]
    article_count: int
    bullish_count: int
    bearish_count: int
    neutral_count: int
    top_articles: List[NewsArticle]
    timestamp: datetime = field(default_factory=datetime.now)

    @property
    def label(self) -> str:
        if self.avg_score >= 0.2:
            return "강세 (Bullish)"
        if self.avg_score >= 0.05:
            return "약강세"
        if self.avg_score <= -0.2:
            return "약세 (Bearish)"
        if self.avg_score <= -0.05:
            return "약약세"
        return "중립 (Neutral)"

    @property
    def emoji(self) -> str:
        if self.avg_score >= 0.2:
            return "[green]▲ 긍정[/green]"
        if self.avg_score <= -0.2:
            return "[red]▼ 부정[/red]"
        return "[yellow]― 중립[/yellow]"


class SentimentAnalyzer:
    """
    Multi-source news fetcher + VADER-based sentiment scorer.
    Falls back gracefully when network is unavailable.
    """

    def __init__(self, newsapi_key: str = ""):
        self.newsapi_key = newsapi_key
        self._cache: Dict[str, SentimentResult] = {}
        self._cache_ttl: Dict[str, datetime] = {}
        self._cache_duration = timedelta(minutes=15)

    def analyze(self, ticker: str, company_name: str = "") -> SentimentResult:
        if self._is_cached(ticker):
            return self._cache[ticker]

        articles = self._fetch_articles(ticker, company_name)
        scored = [self._score_article(a) for a in articles]

        if not scored:
            result = SentimentResult(
                ticker=ticker,
                avg_score=0.0,
                article_count=0,
                bullish_count=0,
                bearish_count=0,
                neutral_count=0,
                top_articles=[],
            )
        else:
            avg_score = sum(a.boosted_score for a in scored) / len(scored)
            avg_score = max(-1.0, min(1.0, avg_score))
            bullish = sum(1 for a in scored if a.boosted_score >= 0.2)
            bearish = sum(1 for a in scored if a.boosted_score <= -0.2)
            neutral = len(scored) - bullish - bearish
            result = SentimentResult(
                ticker=ticker,
                avg_score=round(avg_score, 3),
                article_count=len(scored),
                bullish_count=bullish,
                bearish_count=bearish,
                neutral_count=neutral,
                top_articles=sorted(scored, key=lambda a: abs(a.boosted_score), reverse=True)[:5],
            )

        self._cache[ticker] = result
        self._cache_ttl[ticker] = datetime.now()
        return result

    def analyze_market_sentiment(self) -> SentimentResult:
        """Macro market sentiment using broad market news."""
        return self.analyze("MARKET", "S&P 500 stock market economy")

    # ------------------------------------------------------------------ #
    #  Article fetching                                                    #
    # ------------------------------------------------------------------ #

    def _fetch_articles(self, ticker: str, company_name: str) -> List[NewsArticle]:
        articles: List[NewsArticle] = []

        # Source 1: Yahoo Finance RSS
        articles.extend(self._fetch_yahoo_rss(ticker))

        # Source 2: Finviz news
        if len(articles) < 3:
            articles.extend(self._fetch_finviz(ticker))

        # Source 3: Google News RSS (broader)
        if len(articles) < 3:
            query = f"{ticker} stock {company_name}".strip()
            articles.extend(self._fetch_google_news_rss(query))

        # Source 4: NewsAPI (optional — requires key)
        if self.newsapi_key and len(articles) < 5:
            articles.extend(self._fetch_newsapi(ticker, company_name))

        # Deduplicate by title similarity
        seen: set = set()
        unique = []
        for a in articles:
            key = a.title[:60].lower().strip()
            if key not in seen:
                seen.add(key)
                unique.append(a)

        return unique[:15]

    def _fetch_yahoo_rss(self, ticker: str) -> List[NewsArticle]:
        url = f"https://feeds.finance.yahoo.com/rss/2.0/headline?s={ticker}&region=US&lang=en-US"
        try:
            resp = requests.get(url, headers=HEADERS, timeout=8)
            soup = BeautifulSoup(resp.content, "xml")
            items = soup.find_all("item")[:10]
            articles = []
            for item in items:
                title = item.find("title")
                link = item.find("link")
                pub = item.find("pubDate")
                if title:
                    articles.append(NewsArticle(
                        title=title.text.strip(),
                        source="Yahoo Finance",
                        url=link.text.strip() if link else "",
                        published=self._parse_date(pub.text if pub else ""),
                    ))
            return articles
        except Exception as e:
            logger.debug("Yahoo RSS failed for %s: %s", ticker, e)
            return []

    def _fetch_finviz(self, ticker: str) -> List[NewsArticle]:
        url = f"https://finviz.com/quote.ashx?t={ticker}"
        try:
            resp = requests.get(url, headers=HEADERS, timeout=10)
            soup = BeautifulSoup(resp.text, "lxml")
            news_table = soup.find("table", {"id": "news-table"})
            if not news_table:
                return []
            articles = []
            for row in news_table.find_all("tr")[:10]:
                a_tag = row.find("a")
                if a_tag:
                    articles.append(NewsArticle(
                        title=a_tag.text.strip(),
                        source="Finviz",
                        url=a_tag.get("href", ""),
                    ))
            return articles
        except Exception as e:
            logger.debug("Finviz failed for %s: %s", ticker, e)
            return []

    def _fetch_google_news_rss(self, query: str) -> List[NewsArticle]:
        encoded = quote_plus(query)
        url = f"https://news.google.com/rss/search?q={encoded}&hl=en-US&gl=US&ceid=US:en"
        try:
            resp = requests.get(url, headers=HEADERS, timeout=8)
            soup = BeautifulSoup(resp.content, "xml")
            items = soup.find_all("item")[:8]
            articles = []
            for item in items:
                title = item.find("title")
                link = item.find("link")
                pub = item.find("pubDate")
                source_tag = item.find("source")
                if title:
                    articles.append(NewsArticle(
                        title=title.text.strip(),
                        source=source_tag.text if source_tag else "Google News",
                        url=link.text.strip() if link else "",
                        published=self._parse_date(pub.text if pub else ""),
                    ))
            return articles
        except Exception as e:
            logger.debug("Google News RSS failed: %s", e)
            return []

    def _fetch_newsapi(self, ticker: str, company_name: str) -> List[NewsArticle]:
        query = f"{ticker} OR {company_name}" if company_name else ticker
        url = (
            f"https://newsapi.org/v2/everything?q={quote_plus(query)}"
            f"&language=en&sortBy=publishedAt&pageSize=10"
            f"&apiKey={self.newsapi_key}"
        )
        try:
            resp = requests.get(url, headers=HEADERS, timeout=8)
            data = resp.json()
            articles = []
            for art in data.get("articles", [])[:10]:
                title = art.get("title") or ""
                if "[Removed]" in title:
                    continue
                articles.append(NewsArticle(
                    title=title,
                    source=art.get("source", {}).get("name", "NewsAPI"),
                    url=art.get("url", ""),
                    published=self._parse_date(art.get("publishedAt", "")),
                ))
            return articles
        except Exception as e:
            logger.debug("NewsAPI failed: %s", e)
            return []

    # ------------------------------------------------------------------ #
    #  Scoring                                                             #
    # ------------------------------------------------------------------ #

    def _score_article(self, article: NewsArticle) -> NewsArticle:
        text = article.title.lower()
        vader = _get_vader()
        if vader:
            scores = vader.polarity_scores(article.title)
            raw = scores["compound"]
        else:
            raw = 0.0

        # Apply financial domain boosts
        boost = 0.0
        found_keywords = []
        for kw, delta in FINANCIAL_BOOSTS.items():
            if kw in text:
                boost += delta
                found_keywords.append(kw)

        boosted = max(-1.0, min(1.0, raw + boost))
        article.raw_score = round(raw, 3)
        article.boosted_score = round(boosted, 3)
        article.keywords_found = found_keywords
        return article

    # ------------------------------------------------------------------ #
    #  Helpers                                                             #
    # ------------------------------------------------------------------ #

    def _is_cached(self, ticker: str) -> bool:
        if ticker not in self._cache:
            return False
        age = datetime.now() - self._cache_ttl.get(ticker, datetime.min)
        return age < self._cache_duration

    @staticmethod
    def _parse_date(date_str: str) -> Optional[datetime]:
        if not date_str:
            return None
        formats = [
            "%a, %d %b %Y %H:%M:%S %z",
            "%Y-%m-%dT%H:%M:%SZ",
            "%Y-%m-%dT%H:%M:%S%z",
        ]
        for fmt in formats:
            try:
                return datetime.strptime(date_str.strip(), fmt)
            except ValueError:
                continue
        return None
