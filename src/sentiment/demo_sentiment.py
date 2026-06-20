"""
Demo sentiment data for network-restricted environments.
Simulates news articles and sentiment results for 2026-06-20 NFP 발표일 scenario.
"""
from src.sentiment.analyzer import NewsArticle, SentimentResult


DEMO_NEWS: dict[str, list[tuple[str, str, float]]] = {
    "XOM": [
        ("Exxon surges as strong NFP boosts energy demand outlook", "Reuters", 0.52),
        ("Oil prices rally 3% after better-than-expected jobs data", "Bloomberg", 0.48),
        ("Energy sector leads market gains on economic strength", "CNBC", 0.41),
    ],
    "JPM": [
        ("JPMorgan climbs as strong jobs data supports rate hike narrative", "WSJ", 0.38),
        ("Bank stocks rally: higher rates boost net interest income outlook", "Financial Times", 0.44),
        ("JPM Q2 trading revenue expected to beat estimates", "Goldman Research", 0.35),
    ],
    "NVDA": [
        ("NVIDIA plunges as surging bond yields pressure growth valuations", "Bloomberg", -0.55),
        ("Tech selloff deepens: AI stocks hit as 10Y yield spikes to 4.8%", "Reuters", -0.48),
        ("NVDA downgrade: analysts cut target on higher-for-longer rate risk", "Morgan Stanley", -0.42),
        ("Semiconductor stocks face headwinds amid tightening financial conditions", "Barron's", -0.38),
    ],
    "TSLA": [
        ("Tesla shares tumble as rising rates hurt EV demand financing costs", "CNBC", -0.52),
        ("TSLA misses delivery estimates; production concern weighs on stock", "Bloomberg", -0.45),
        ("Rate hike fears slam growth stocks, Tesla leads losses", "Reuters", -0.40),
    ],
    "AMD": [
        ("AMD falls sharply as tech sector rotates out on NFP surprise", "CNBC", -0.44),
        ("Semiconductor downcycle fears resurface amid hawkish Fed outlook", "Seeking Alpha", -0.38),
        ("AMD: competition from NVDA and Intel intensifies in data center", "Barron's", -0.35),
    ],
    "COIN": [
        ("Coinbase tumbles as Bitcoin drops below $60K on rate spike fears", "CoinDesk", -0.58),
        ("Crypto selloff: risk assets hit hard as NFP fuels hawkish Fed bets", "Bloomberg", -0.50),
        ("COIN regulatory uncertainty adds to rate-driven pressure", "Reuters", -0.42),
    ],
    "GS": [
        ("Goldman Sachs rallies as bond yields surge, boosting trading revenue", "FT", 0.46),
        ("Investment banks gain as volatility spikes post-NFP", "WSJ", 0.40),
    ],
    "CVX": [
        ("Chevron advances with crude oil above $80 on robust jobs data", "Reuters", 0.50),
        ("Energy stocks outperform as jobs beat signals strong demand", "Bloomberg", 0.43),
    ],
    "TLT": [
        ("Treasury bonds plunge as jobs data crushes rate cut hopes", "Bloomberg", -0.62),
        ("Long-dated bonds fall sharply: 10Y yield hits multi-month high", "Reuters", -0.55),
        ("TLT in freefall: NFP surprise pushes back Fed pivot timeline", "CNBC", -0.58),
    ],
    "MSTR": [
        ("MicroStrategy drops as Bitcoin sells off on risk-off sentiment", "CoinDesk", -0.52),
        ("MSTR leveraged Bitcoin exposure amplifies crypto losses", "Bloomberg", -0.48),
    ],
    "MARKET": [
        ("NFP beats: 280K jobs added vs 185K forecast; wage growth hot", "BLS/Bloomberg", -0.10),
        ("Fed rate cut odds plummet after blockbuster jobs report", "Reuters", -0.35),
        ("S&P 500 drops 1.8%: rate-sensitive sectors lead decline", "CNBC", -0.30),
        ("Dollar surges to 3-month high after NFP; bonds sell off sharply", "FT", -0.25),
        ("Wall Street split: financials/energy up, tech/growth down sharply", "WSJ", 0.05),
        ("10-year Treasury yield spikes to 4.82% — highest since November", "Bloomberg", -0.20),
    ],
}


def get_demo_sentiment(ticker: str) -> SentimentResult:
    articles_data = DEMO_NEWS.get(ticker, DEMO_NEWS.get("MARKET", []))

    articles = []
    for title, source, score in articles_data:
        art = NewsArticle(title=title, source=source, url="")
        art.raw_score = round(score * 0.7, 3)
        art.boosted_score = round(score, 3)
        articles.append(art)

    if not articles:
        return SentimentResult(
            ticker=ticker, avg_score=0.0, article_count=0,
            bullish_count=0, bearish_count=0, neutral_count=0, top_articles=[]
        )

    avg = sum(a.boosted_score for a in articles) / len(articles)
    bullish = sum(1 for a in articles if a.boosted_score >= 0.2)
    bearish = sum(1 for a in articles if a.boosted_score <= -0.2)
    neutral = len(articles) - bullish - bearish

    return SentimentResult(
        ticker=ticker,
        avg_score=round(avg, 3),
        article_count=len(articles),
        bullish_count=bullish,
        bearish_count=bearish,
        neutral_count=neutral,
        top_articles=sorted(articles, key=lambda a: abs(a.boosted_score), reverse=True)[:5],
    )
