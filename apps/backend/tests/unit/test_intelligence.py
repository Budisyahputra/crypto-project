from __future__ import annotations

from app.modules.intelligence.collectors import parse_rss_xml
from app.modules.intelligence.gemini_ai import (
    AICoinDeepDiveSchema,
    AISwingMarketBriefSchema,
    NewsSentimentBatchSchema,
)
from app.modules.intelligence.sentiment import analyze_crypto_text


def test_gemini_structured_output_schemas_generate_valid_json_schema() -> None:
    for cls in (NewsSentimentBatchSchema, AISwingMarketBriefSchema, AICoinDeepDiveSchema):
        schema = cls.model_json_schema()
        assert schema["type"] == "object"
        assert "properties" in schema


def test_crypto_sentiment_analyzer_scores_bullish_and_bearish_accurately() -> None:
    bull = analyze_crypto_text(
        "Bitcoin Spot ETF approved as institutional inflows surge to record high",
        "BlackRock and Fidelity lead BTC accumulation rally.",
    )
    assert bull.label == "bullish"
    assert bull.score > 0.5
    assert "BTC" in bull.mentioned_coins
    assert "ETF" in bull.catalysts
    assert "Institutional" in bull.catalysts

    bear = analyze_crypto_text(
        "Major Solana DeFi protocol hacked and drained in $40M exploit",
        "SOL drops sharply amid security warning and liquidations.",
    )
    assert bear.label == "bearish"
    assert bear.score < -0.5
    assert "SOL" in bear.mentioned_coins
    assert "Security/Hack" in bear.catalysts
    assert "DeFi/TVL" in bear.catalysts


def test_rss_xml_parser_extracts_clean_articles_and_scores_sentiment() -> None:
    sample_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0"><channel>
      <item>
        <title>Ethereum &amp; Chainlink Expand Institutional DeFi Partnership</title>
        <link>https://example.com/news/eth-link-partnership</link>
        <description>&lt;p&gt;ETH and LINK adoption grows across major banks.&lt;/p&gt;</description>
        <pubDate>Thu, 03 Dec 2026 12:00:00 GMT</pubDate>
      </item>
    </channel></rss>"""

    items = parse_rss_xml("CoinDesk", sample_xml)
    assert len(items) == 1
    art = items[0]
    assert art["source"] == "CoinDesk"
    assert "&" in art["title"]
    assert "<p>" not in art["summary"]
    assert "ETH" in art["mentioned_coins"]
    assert "LINK" in art["mentioned_coins"]
    assert art["sentiment_label"] == "bullish"
