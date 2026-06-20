"""
Unit tests for sentiment analyzer (offline — no network calls).
"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.sentiment.analyzer import SentimentAnalyzer, NewsArticle


def make_article(title: str, source: str = "Test") -> NewsArticle:
    return NewsArticle(title=title, source=source, url="")


def get_analyzer() -> SentimentAnalyzer:
    return SentimentAnalyzer()


def test_bullish_article():
    a = make_article("NVDA beats earnings, stock surges to record high")
    analyzer = get_analyzer()
    scored = analyzer._score_article(a)
    assert scored.boosted_score > 0.2


def test_bearish_article():
    a = make_article("Company misses revenue forecast, lays off 10% of workforce")
    analyzer = get_analyzer()
    scored = analyzer._score_article(a)
    assert scored.boosted_score < -0.1


def test_neutral_article():
    a = make_article("Company releases quarterly earnings report")
    analyzer = get_analyzer()
    scored = analyzer._score_article(a)
    assert -0.5 < scored.boosted_score < 0.5


def test_fomc_dovish_boost():
    a = make_article("Fed signals rate cut ahead, dovish pivot expected")
    analyzer = get_analyzer()
    scored = analyzer._score_article(a)
    assert scored.boosted_score > 0.0


def test_recession_bearish():
    a = make_article("Economists warn of recession risk amid tightening policy")
    analyzer = get_analyzer()
    scored = analyzer._score_article(a)
    assert scored.boosted_score < 0.0


def test_keywords_found():
    a = make_article("Stock surges after earnings beat and upgrade")
    analyzer = get_analyzer()
    scored = analyzer._score_article(a)
    assert len(scored.keywords_found) >= 2


def test_sentiment_result_label():
    from src.sentiment.analyzer import SentimentResult
    r = SentimentResult(
        ticker="AAPL", avg_score=0.35, article_count=5,
        bullish_count=4, bearish_count=0, neutral_count=1, top_articles=[]
    )
    assert "Bullish" in r.label or "강세" in r.label

    r2 = SentimentResult(
        ticker="AAPL", avg_score=-0.35, article_count=5,
        bullish_count=0, bearish_count=4, neutral_count=1, top_articles=[]
    )
    assert "Bearish" in r2.label or "약세" in r2.label


def test_score_bounds():
    for title in [
        "This is the greatest company ever! Buy buy buy!",
        "Total disaster, fraud, bankruptcy, crash, default",
        "Stock trading update",
    ]:
        a = make_article(title)
        analyzer = get_analyzer()
        scored = analyzer._score_article(a)
        assert -1.0 <= scored.boosted_score <= 1.0


if __name__ == "__main__":
    import pytest
    pytest.main([__file__, "-v"])
