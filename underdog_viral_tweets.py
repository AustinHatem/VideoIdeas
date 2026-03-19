"""
Johnny Harris Video Seed Scout
==============================
Finds small-account breakout tweets that can inspire documentary-style
short-form videos.

This script is tuned for tweets that have:
1. A clear systems angle: borders, laws, trade, infrastructure, conflict,
   climate, corruption, migration.
2. Documentary material: maps, satellite imagery, footage, documents,
   reports, data, court filings, or thread context.
3. Underdog breakout behavior: the author is relatively small, and the tweet
   materially outperforms their normal engagement.

Usage:
    pip install requests
    python3 underdog_viral_tweets.py --api-key YOUR_KEY

Useful flags:
    --min-followers         Min author followers to consider (default: 150)
    --max-followers         Max author followers to consider (default: 40000)
    --min-likes             Min likes to consider (default: 120)
    --min-retweets          Min retweets to consider (default: 15)
    --min-view-ratio        Min views/followers ratio (default: 1.0)
    --hours-back            Search window in hours (default: 72)
    --pages-per-bucket      Pages to fetch per search bucket (default: 4)
    --query-type            Search mode: Latest or Top (default: Latest)
    --author-check-limit    How many candidate authors to baseline-check
    --yolo                  Higher-recall preset for deeper daily scouting
    --top-n                 Number of final leads to show (default: 20)
    --output                Output format: table | json | csv (default: table)
"""

import argparse
import csv
import json
import math
import re
import statistics
import sys
import time
import unicodedata
from collections import Counter
from datetime import datetime, timedelta, timezone

import requests


BASE_URL = "https://api.twitterapi.io"
GLOBAL_QUERY_FILTERS = "lang:en -filter:replies -filter:retweets -filter:nativeretweets"
GLOBAL_NEGATIVE_QUERY_TERMS = (
    "-goal -touchdown -quarterback -nba -nfl -ipl -matchday -playoffs "
    "-album -song -trailer -concert -movie -episode -fancam -stan "
    "-giveaway -birthday -arena -playlist -boxoffice -jersey -coach"
)

DEFAULT_QUERY_TYPE = "Latest"
DEFAULT_MIN_FOLLOWERS = 150
DEFAULT_MAX_FOLLOWERS = 40_000
DEFAULT_MIN_LIKES = 120
DEFAULT_MIN_RETWEETS = 15
DEFAULT_MIN_VIEW_RATIO = 1.0
DEFAULT_HOURS_BACK = 72
DEFAULT_PAGES_PER_BUCKET = 4
DEFAULT_AUTHOR_CHECK_LIMIT = 16
DEFAULT_TOP_N = 20
MAX_SUPPORTING_TWEETS = 3


SEARCH_BUCKETS = [
    {
        "name": "Borders and sovereignty",
        "story_type": "Borders / sovereignty",
        "subjects": [
            "border",
            "territory",
            "enclave",
            "corridor",
            "checkpoint",
            "refugee",
            "asylum",
            "deportation",
            "migration route",
            "disputed island",
            "treaty",
        ],
        "events": [
            "crossing",
            "blockade",
            "rerouted",
            "closed",
            "opened",
            "seized",
            "evacuated",
            "deported",
            "expanded",
        ],
        "evidence": [
            "map",
            "satellite",
            "footage",
            "report",
            "documents",
            "thread",
            "route",
            "images",
        ],
    },
    {
        "name": "Law and power",
        "story_type": "Policy / legal shift",
        "subjects": [
            "law",
            "bill",
            "court",
            "ruling",
            "policy",
            "surveillance",
            "parliament",
            "congress",
            "senate",
            "ministry",
            "sanctions",
        ],
        "events": [
            "passed",
            "ruled",
            "blocked",
            "struck down",
            "filed",
            "challenged",
            "announced",
            "leaked",
        ],
        "evidence": [
            "court filing",
            "documents",
            "report",
            "data",
            "thread",
            "timeline",
            "memo",
        ],
    },
    {
        "name": "Infrastructure and trade",
        "story_type": "Infrastructure / logistics",
        "subjects": [
            "port",
            "canal",
            "pipeline",
            "railway",
            "bridge",
            "airport",
            "factory",
            "mine",
            "power grid",
            "blackout",
            "shipping",
            "trade",
            "tariff",
            "supply chain",
        ],
        "events": [
            "blocked",
            "rerouted",
            "expanded",
            "collapsed",
            "shut down",
            "seized",
            "outage",
            "shortage",
            "delay",
        ],
        "evidence": [
            "map",
            "satellite",
            "data",
            "report",
            "footage",
            "thread",
            "images",
        ],
    },
    {
        "name": "Conflict and flashpoints",
        "story_type": "Conflict / geopolitics",
        "subjects": [
            "drone",
            "missile",
            "ceasefire",
            "military",
            "blockade",
            "sanctions",
            "base",
            "convoy",
            "naval",
            "offensive",
            "airstrike",
        ],
        "events": [
            "launched",
            "hit",
            "advanced",
            "withdrew",
            "intercepted",
            "violated",
            "deployed",
            "seized",
        ],
        "evidence": [
            "footage",
            "satellite",
            "map",
            "report",
            "analysis",
            "thread",
            "images",
        ],
    },
    {
        "name": "Investigations and leaks",
        "story_type": "Documents / investigation",
        "subjects": [
            "investigation",
            "corruption",
            "audit",
            "fraud",
            "whistleblower",
            "leaked documents",
            "court filing",
            "procurement",
            "contract",
            "memo",
        ],
        "events": [
            "revealed",
            "exposed",
            "filed",
            "charged",
            "summoned",
            "arrested",
            "raided",
            "sanctioned",
        ],
        "evidence": [
            "documents",
            "report",
            "data",
            "thread",
            "screenshots",
            "filing",
            "timeline",
        ],
    },
    {
        "name": "Climate and resources",
        "story_type": "Climate / resources",
        "subjects": [
            "wildfire",
            "flood",
            "earthquake",
            "drought",
            "heatwave",
            "dam",
            "water",
            "oil",
            "gas",
            "lithium",
            "rare earths",
            "mine",
        ],
        "events": [
            "spread",
            "surged",
            "collapsed",
            "displaced",
            "evacuated",
            "discovered",
            "cut off",
            "rationed",
        ],
        "evidence": [
            "map",
            "satellite",
            "footage",
            "report",
            "data",
            "before and after",
            "images",
        ],
    },
]


BLOCKLIST_USERNAMES = {
    "cnn",
    "bbc",
    "nytimes",
    "washingtonpost",
    "foxnews",
    "msnbc",
    "reuters",
    "ap",
    "guardian",
    "axios",
    "politico",
    "thehill",
    "potus",
    "whitehouse",
    "elonmusk",
    "realdonaldtrump",
}


SYSTEM_TERMS = {
    "border",
    "territory",
    "corridor",
    "checkpoint",
    "enclave",
    "treaty",
    "law",
    "bill",
    "court",
    "ruling",
    "policy",
    "sanctions",
    "surveillance",
    "parliament",
    "congress",
    "senate",
    "ministry",
    "government",
    "port",
    "canal",
    "pipeline",
    "railway",
    "bridge",
    "airport",
    "factory",
    "mine",
    "power grid",
    "blackout",
    "shipping",
    "trade",
    "tariff",
    "supply chain",
    "drone",
    "missile",
    "ceasefire",
    "military",
    "blockade",
    "base",
    "convoy",
    "naval",
    "offensive",
    "airstrike",
    "investigation",
    "corruption",
    "audit",
    "fraud",
    "whistleblower",
    "court filing",
    "procurement",
    "contract",
    "wildfire",
    "flood",
    "earthquake",
    "drought",
    "heatwave",
    "dam",
    "water",
    "oil",
    "gas",
    "lithium",
    "rare earths",
    "evacuation",
    "deportation",
    "asylum",
    "refugee",
}

EVIDENCE_TERMS = {
    "map",
    "satellite",
    "footage",
    "video",
    "photos",
    "images",
    "documents",
    "document",
    "report",
    "data",
    "chart",
    "timeline",
    "thread",
    "court filing",
    "lawsuit",
    "audit",
    "memo",
    "filing",
    "analysis",
    "screenshots",
    "before and after",
    "investigation",
}

EVENT_TERMS = {
    "passed",
    "ruled",
    "blocked",
    "struck down",
    "filed",
    "challenged",
    "announced",
    "leaked",
    "revealed",
    "exposed",
    "charged",
    "summoned",
    "arrested",
    "raided",
    "sanctioned",
    "crossing",
    "rerouted",
    "closed",
    "opened",
    "seized",
    "evacuated",
    "expanded",
    "collapsed",
    "shut down",
    "outage",
    "shortage",
    "launched",
    "hit",
    "advanced",
    "withdrew",
    "intercepted",
    "violated",
    "deployed",
    "spread",
    "surged",
    "displaced",
    "discovered",
    "cut off",
    "rationed",
}

INSTITUTION_TERMS = {
    "government",
    "ministry",
    "parliament",
    "congress",
    "senate",
    "court",
    "supreme court",
    "high court",
    "police",
    "army",
    "navy",
    "air force",
    "fbi",
    "cbi",
    "nato",
    "eu",
    "un",
    "central bank",
    "commission",
    "agency",
}

GEO_TERMS = {
    "ukraine",
    "russia",
    "china",
    "taiwan",
    "gaza",
    "israel",
    "palestine",
    "iran",
    "syria",
    "lebanon",
    "sudan",
    "haiti",
    "congo",
    "venezuela",
    "mexico",
    "canada",
    "ireland",
    "india",
    "pakistan",
    "bangladesh",
    "africa",
    "asia",
    "europe",
    "middle east",
    "red sea",
    "south china sea",
}

VISUAL_TERMS = {
    "map",
    "satellite",
    "footage",
    "video",
    "photos",
    "images",
    "before and after",
}

COMMENTARY_TERMS = {
    "trend",
    "trending",
    "deserve",
    "proud",
    "support",
    "boycott",
    "hero",
    "queen",
    "king",
    "must watch",
    "crazy",
    "insane",
    "finally",
    "wake up",
    "thank you",
    "agenda",
    "propaganda",
    "terrorist",
    "revenge",
    "traitor",
    "omg",
    "stan",
    "stream",
    "viral",
}

PERSONAL_STORY_TERMS = {
    "father",
    "mother",
    "baby",
    "child",
    "husband",
    "wife",
    "family",
    "daughter",
    "son",
    "birthday",
    "newborn",
}

OFF_BRAND_TERMS = {
    "goal",
    "assist",
    "touchdown",
    "quarterback",
    "receiver",
    "draft",
    "transfer",
    "winger",
    "goalkeeper",
    "striker",
    "midfielder",
    "coach",
    "fixture",
    "lineup",
    "jersey",
    "playoffs",
    "tournament",
    "album",
    "trailer",
    "box office",
    "episode",
    "season finale",
    "concert",
    "tour",
    "movie",
    "film",
    "fancam",
    "playlist",
    "giveaway",
    "birthday",
    "arena",
    "idol",
    "kpop",
    "tracklist",
}

SYSTEM_LABELS = {
    "court filing": "court filing",
    "investigation": "investigation",
    "corruption": "corruption case",
    "whistleblower": "whistleblower story",
    "law": "law change",
    "bill": "bill",
    "ruling": "court ruling",
    "policy": "policy shift",
    "sanctions": "sanctions story",
    "border": "border story",
    "treaty": "treaty story",
    "corridor": "corridor story",
    "checkpoint": "checkpoint story",
    "supply chain": "supply-chain story",
    "trade": "trade story",
    "tariff": "tariff story",
    "port": "port story",
    "pipeline": "pipeline story",
    "blackout": "blackout story",
    "power grid": "power-grid story",
    "ceasefire": "ceasefire story",
    "drone": "drone story",
    "missile": "missile story",
    "blockade": "blockade story",
    "military": "military story",
    "wildfire": "wildfire story",
    "flood": "flood story",
    "earthquake": "earthquake story",
    "drought": "drought story",
    "lithium": "lithium story",
    "rare earths": "rare-earths story",
}

STOPWORDS = {
    "about",
    "after",
    "again",
    "against",
    "also",
    "amid",
    "around",
    "because",
    "before",
    "between",
    "could",
    "first",
    "from",
    "have",
    "into",
    "just",
    "many",
    "more",
    "most",
    "news",
    "over",
    "said",
    "says",
    "still",
    "than",
    "that",
    "their",
    "there",
    "these",
    "this",
    "those",
    "today",
    "very",
    "what",
    "when",
    "where",
    "which",
    "while",
    "with",
    "would",
    "your",
    "been",
    "http",
    "https",
    "tco",
}

WEAK_LABEL_TERMS = {
    "breaking",
    "report",
    "thread",
    "video",
    "footage",
    "images",
    "documents",
    "analysis",
    "map",
    "data",
    "timeline",
    "government",
    "policy",
    "court",
    "law",
}

GENERIC_PHRASE_LABELS = {
    "the constitutional court",
    "constitutional court",
    "the court",
    "court",
    "supreme court",
    "high court",
    "parliament",
    "government",
    "ministry",
    "ministry of external affairs",
    "u s ambassador",
    "us ambassador",
    "advocate",
}

TITLE_HINT_TERMS = {
    "act",
    "air base",
    "report",
    "strait",
    "canal",
    "port",
    "bridge",
    "pipeline",
    "corridor",
    "bill",
    "court",
    "ministry",
    "parliament",
    "base",
}

TITLE_DEMOTION_PREFIXES = (
    "the ",
    "advocate ",
    "sen ",
    "rep ",
    "minister ",
    "president ",
    "prime minister ",
)

CONFUSABLES = str.maketrans(
    {
        "£": "e",
        "€": "e",
        "¢": "c",
        "@": "a",
        "$": "s",
    }
)


class ApiAuthError(RuntimeError):
    pass


def log(message: str):
    print(message, file=sys.stderr)


def quote_term(term: str) -> str:
    return f"\"{term}\"" if " " in term else term


def build_or_clause(terms: list[str]) -> str:
    return "(" + " OR ".join(quote_term(term) for term in terms) + ")"


def bucket_query(bucket: dict, min_likes: int, min_retweets: int) -> str:
    seeded_likes = max(60, math.floor(min_likes * 0.5))
    seeded_retweets = max(8, math.floor(min_retweets * 0.5))
    subjects = build_or_clause(bucket["subjects"])
    events = build_or_clause(bucket["events"])
    evidence = build_or_clause(bucket["evidence"])
    return (
        f"{subjects} {events} {evidence} "
        f"{GLOBAL_NEGATIVE_QUERY_TERMS} "
        f"min_faves:{seeded_likes} min_retweets:{seeded_retweets}"
    )


def clean_text(text: str) -> str:
    text = re.sub(r"https?://\S+", "", text or "")
    return re.sub(r"\s+", " ", text).strip()


def normalize_for_matching(text: str) -> str:
    normalized = (text or "").translate(CONFUSABLES)
    normalized = unicodedata.normalize("NFKD", normalized)
    normalized = normalized.encode("ascii", "ignore").decode("ascii")
    normalized = normalized.lower()
    normalized = re.sub(r"https?://\S+", " ", normalized)
    normalized = re.sub(r"[^\w\s#@%/.'\"-]", " ", normalized)
    normalized = re.sub(r"\s+", " ", normalized)
    return normalized.strip()


def normalize_label(text: str) -> str:
    text = normalize_for_matching(text)
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def term_matches(text: str, terms: set[str]) -> set[str]:
    matches = set()
    for term in terms:
        if re.search(rf"\b{re.escape(term)}\b", text, flags=re.IGNORECASE):
            matches.add(term)
    return matches


def follower_count(tweet: dict) -> int:
    return tweet.get("author", {}).get("followers", 0) or 0


def weighted_engagement(tweet: dict) -> float:
    likes = tweet.get("likeCount", 0) or 0
    retweets = tweet.get("retweetCount", 0) or 0
    quotes = tweet.get("quoteCount", 0) or 0
    replies = tweet.get("replyCount", 0) or 0
    return likes + (retweets * 4) + (quotes * 3) + replies


def engagement_rate(tweet: dict) -> float:
    followers = max(follower_count(tweet), 1)
    return weighted_engagement(tweet) / followers


def view_ratio(tweet: dict) -> float:
    followers = max(follower_count(tweet), 1)
    return (tweet.get("viewCount", 0) or 0) / followers


def parse_created_at(created_at_str: str) -> datetime | None:
    try:
        created_at = datetime.strptime(created_at_str, "%a %b %d %H:%M:%S +0000 %Y")
        return created_at.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def recency_multiplier(created_at_str: str) -> float:
    created_at = parse_created_at(created_at_str)
    if created_at is None:
        return 0.75

    age_hours = max(
        0.0,
        (datetime.now(timezone.utc) - created_at).total_seconds() / 3600,
    )
    multiplier = 1.0 - min(age_hours, 72) / 72 * 0.40
    return max(0.60, min(1.0, multiplier))


def external_url_count(tweet: dict) -> int:
    count = 0
    for entry in tweet.get("entities", {}).get("urls", []) or []:
        expanded = (entry.get("expanded_url") or entry.get("url") or "").lower()
        if expanded and "twitter.com" not in expanded and "x.com" not in expanded:
            count += 1
    article = tweet.get("article")
    if article:
        count += 1
    return count


def media_count(tweet: dict) -> int:
    media = tweet.get("extendedEntities", {}).get("media", []) or []
    return len(media)


def extract_named_phrases(text: str) -> list[str]:
    phrases: list[str] = []
    seen = set()
    raw_text = clean_text(text)

    pattern = re.compile(
        r"\b(?:[A-Z][a-z]+|[A-Z]{2,6})(?:\s+(?:[A-Z][a-z]+|[A-Z]{2,6})){0,3}\b"
    )
    for match in pattern.findall(raw_text):
        label = normalize_label(match)
        if not label or label in seen:
            continue
        tokens = label.split()
        if not tokens or all(token in STOPWORDS for token in tokens):
            continue
        if len(tokens) == 1 and not match.isupper() and label not in GEO_TERMS:
            continue
        if label in WEAK_LABEL_TERMS or label in OFF_BRAND_TERMS:
            continue
        if len(label) < 3:
            continue
        seen.add(label)
        phrases.append(match.strip())

    hashtags = re.findall(r"#([A-Za-z][A-Za-z0-9_]{2,})", raw_text)
    for hashtag in hashtags:
        label = normalize_label(hashtag)
        if not label or label in seen or label in WEAK_LABEL_TERMS:
            continue
        seen.add(label)
        phrases.append(f"#{hashtag}")

    return phrases[:6]


def extract_keywords(text: str) -> list[str]:
    tokens = re.findall(r"\b[a-z][a-z0-9'-]{3,}\b", text)
    keywords = []
    seen = set()
    for token in tokens:
        if token in STOPWORDS:
            continue
        if token in SYSTEM_TERMS or token in EVIDENCE_TERMS or token in OFF_BRAND_TERMS:
            continue
        if token in COMMENTARY_TERMS or token in WEAK_LABEL_TERMS:
            continue
        if token not in seen:
            seen.add(token)
            keywords.append(token)
    return keywords[:10]


def classify_story_type(analysis: dict, matched_buckets: list[str]) -> str:
    evidence = analysis["evidence_matches"]
    systems = analysis["system_matches"]

    if evidence & {"documents", "document", "court filing", "lawsuit", "memo", "audit", "screenshots"}:
        return "Documents / investigation"
    if systems & {"law", "bill", "court", "ruling", "policy", "sanctions"}:
        return "Policy / legal shift"
    if systems & {"port", "canal", "pipeline", "railway", "bridge", "airport", "power grid", "blackout", "shipping", "trade", "tariff", "supply chain"}:
        return "Infrastructure / logistics"
    if systems & {"drone", "missile", "ceasefire", "military", "blockade", "base", "convoy", "naval", "offensive", "airstrike"}:
        return "Conflict / geopolitics"
    if systems & {"wildfire", "flood", "earthquake", "drought", "heatwave", "oil", "gas", "lithium", "rare earths"}:
        return "Climate / resources"
    if analysis["has_media"] or evidence & {"map", "satellite", "footage", "photos", "images", "before and after"}:
        return "Visual evidence"

    if matched_buckets:
        return matched_buckets[0]
    return "System story"


def analyze_tweet(tweet: dict) -> dict:
    raw_text = clean_text(tweet.get("text", ""))
    match_text = normalize_for_matching(raw_text)
    system_matches = term_matches(match_text, SYSTEM_TERMS)
    evidence_matches = term_matches(match_text, EVIDENCE_TERMS)
    event_matches = term_matches(match_text, EVENT_TERMS)
    institution_matches = term_matches(match_text, INSTITUTION_TERMS)
    geo_matches = term_matches(match_text, GEO_TERMS)
    commentary_matches = term_matches(match_text, COMMENTARY_TERMS)
    personal_matches = term_matches(match_text, PERSONAL_STORY_TERMS)
    off_brand_matches = term_matches(match_text, OFF_BRAND_TERMS)
    named_phrases = extract_named_phrases(raw_text)
    keywords = extract_keywords(match_text)
    hashtags = re.findall(r"#([A-Za-z0-9_]+)", raw_text)
    mentions = re.findall(r"@([A-Za-z0-9_]+)", raw_text)
    number_hits = len(re.findall(r"\b\d[\d,\.%]*\b", raw_text))
    sentence_count = max(1, len(re.findall(r"[.!?]+", raw_text)) + raw_text.count("\n"))
    emoji_like_count = len(re.findall(r"[^\w\s#@:/.,'\"()%+-]", raw_text))
    obfuscation_hits = len(re.findall(r"\b(?=\w*[A-Za-z])(?=\w*[0-9£€¢$@])\w+\b", raw_text))
    has_media = media_count(tweet) > 0
    has_article_card = bool(tweet.get("article") or tweet.get("card"))
    has_external_url = external_url_count(tweet) > 0
    looks_like_thread = bool(re.search(r"\b\d+/\d+\b", raw_text)) or "thread" in match_text

    proof_points = len(evidence_matches) + min(2, number_hits)
    if has_external_url:
        proof_points += 1
    if has_media:
        proof_points += 1
    if has_article_card:
        proof_points += 1
    if looks_like_thread:
        proof_points += 1
    if institution_matches and evidence_matches:
        proof_points += 1

    scale_points = (
        len(system_matches)
        + len(institution_matches)
        + len(geo_matches)
        + min(2, len(named_phrases))
    )

    analysis = {
        "raw_text": raw_text,
        "match_text": match_text,
        "system_matches": system_matches,
        "evidence_matches": evidence_matches,
        "event_matches": event_matches,
        "institution_matches": institution_matches,
        "geo_matches": geo_matches,
        "commentary_matches": commentary_matches,
        "personal_matches": personal_matches,
        "off_brand_matches": off_brand_matches,
        "named_phrases": named_phrases,
        "keywords": keywords,
        "hashtags": hashtags,
        "mentions": mentions,
        "number_hits": number_hits,
        "sentence_count": sentence_count,
        "emoji_like_count": emoji_like_count,
        "obfuscation_hits": obfuscation_hits,
        "has_media": has_media,
        "has_article_card": has_article_card,
        "has_external_url": has_external_url,
        "looks_like_thread": looks_like_thread,
        "proof_points": proof_points,
        "scale_points": scale_points,
    }
    analysis["story_type"] = classify_story_type(
        analysis, tweet.get("_matched_buckets", [])
    )
    return analysis


def candidate_quality_score(tweet: dict) -> float:
    analysis = tweet["_analysis"]
    breakout_signal = (
        (engagement_rate(tweet) * 0.55) +
        (math.log1p(view_ratio(tweet)) * 0.45)
    )
    absolute_signal = math.log1p(weighted_engagement(tweet))
    story_strength = (
        1.0
        + min(
            1.8,
            (analysis["scale_points"] * 0.10)
            + (analysis["proof_points"] * 0.12)
            + (0.12 if analysis["has_media"] else 0.0)
            + (0.10 if analysis["has_external_url"] else 0.0)
            + (0.10 if analysis["has_article_card"] else 0.0)
            + (0.08 if analysis["looks_like_thread"] else 0.0),
        )
    )
    noise_penalty = max(
        0.45,
        1.0
        - min(
            0.60,
            (len(analysis["commentary_matches"]) * 0.08)
            + (len(analysis["personal_matches"]) * 0.05)
            + (max(0, len(analysis["hashtags"]) - 1) * 0.06)
            + (max(0, analysis["emoji_like_count"] - 1) * 0.03),
        ),
    )
    bucket_bonus = 1.0 + min(
        0.16, 0.04 * max(0, len(tweet.get("_matched_buckets", [])) - 1)
    )
    return (
        breakout_signal
        * absolute_signal
        * story_strength
        * noise_penalty
        * recency_multiplier(tweet.get("createdAt", ""))
        * bucket_bonus
    )


def final_seed_score(tweet: dict) -> float:
    base = tweet["_preliminary_score"]
    breakout_multiple = tweet.get("_author_breakout_multiple", 1.0)
    breakout_factor = 0.88
    if breakout_multiple >= 1.25:
        breakout_factor = min(1.65, 0.92 + (math.log2(breakout_multiple + 1.0) * 0.24))
    return base * breakout_factor


def is_eligible(
    tweet: dict,
    min_followers: int,
    max_followers: int,
    min_likes: int,
    min_retweets: int,
    min_view_ratio: float,
    max_age_hours: int,
) -> bool:
    author = tweet.get("author", {})
    if not author:
        return False

    username = (author.get("userName") or "").lower()
    if username in BLOCKLIST_USERNAMES:
        return False

    if tweet.get("retweeted_tweet") or tweet.get("isReply") or author.get("isAutomated"):
        return False

    followers = follower_count(tweet)
    if followers < min_followers or followers > max_followers:
        return False

    likes = tweet.get("likeCount", 0) or 0
    retweets = tweet.get("retweetCount", 0) or 0
    if likes < min_likes or retweets < min_retweets:
        return False

    if view_ratio(tweet) < min_view_ratio and engagement_rate(tweet) < 0.11:
        return False

    created_at = parse_created_at(tweet.get("createdAt", ""))
    if created_at is None:
        return False

    age_hours = (datetime.now(timezone.utc) - created_at).total_seconds() / 3600
    if age_hours > max_age_hours:
        return False

    analysis = tweet["_analysis"]
    if analysis["off_brand_matches"]:
        return False

    if analysis["obfuscation_hits"] > 0:
        return False

    if analysis["scale_points"] < 3:
        return False

    if analysis["proof_points"] < 3:
        return False

    if len(analysis["system_matches"] | analysis["institution_matches"]) < 2:
        return False

    if not (
        analysis["has_media"]
        or analysis["has_external_url"]
        or analysis["has_article_card"]
        or analysis["looks_like_thread"]
        or len(analysis["evidence_matches"]) >= 2
    ):
        return False

    if (
        analysis["commentary_matches"]
        and len(analysis["evidence_matches"]) < 2
        and not analysis["has_external_url"]
        and not analysis["has_media"]
    ):
        return False

    if (
        analysis["personal_matches"]
        and analysis["scale_points"] < 5
        and not analysis["has_external_url"]
    ):
        return False

    if len(analysis["hashtags"]) > 2 and not analysis["has_external_url"] and not analysis["has_media"]:
        return False

    if len(analysis["raw_text"]) < 80 and not (
        analysis["has_media"] or analysis["has_external_url"] or analysis["looks_like_thread"]
    ):
        return False

    if not analysis["named_phrases"] and not analysis["geo_matches"]:
        return False

    return True


def advanced_search(
    query: str,
    api_key: str,
    hours_back: int,
    max_pages: int,
    query_type: str,
) -> list[dict]:
    since_dt = datetime.now(timezone.utc) - timedelta(hours=hours_back)
    since_str = since_dt.strftime("%Y-%m-%d_%H:%M:%S_UTC")
    full_query = f"{query} since:{since_str} {GLOBAL_QUERY_FILTERS}"

    tweets: list[dict] = []
    cursor = ""
    pages_fetched = 0

    while pages_fetched < max_pages:
        params = {
            "query": full_query,
            "queryType": query_type,
        }
        if cursor:
            params["cursor"] = cursor

        try:
            resp = requests.get(
                f"{BASE_URL}/twitter/tweet/advanced_search",
                headers={"X-API-Key": api_key},
                params=params,
                timeout=15,
            )
            if resp.status_code == 401:
                raise ApiAuthError(
                    "twitterapi.io returned 401 Unauthorized. "
                    "The API key is invalid, expired, revoked, or does not have access to "
                    "the advanced search endpoint."
                )
            resp.raise_for_status()
            data = resp.json()
        except ApiAuthError:
            raise
        except requests.RequestException as exc:
            log(f"  [!] Request error for query '{query}': {exc}")
            break

        tweets.extend(data.get("tweets", []))
        pages_fetched += 1

        if not data.get("has_next_page") or not data.get("next_cursor"):
            break

        cursor = data["next_cursor"]
        time.sleep(0.25)

    return tweets


def fetch_author_history(api_key: str, author: dict) -> list[dict]:
    params = {"includeReplies": "false"}
    if author.get("id"):
        params["userId"] = author["id"]
    elif author.get("userName"):
        params["userName"] = author["userName"]
    else:
        return []

    try:
        resp = requests.get(
            f"{BASE_URL}/twitter/user/last_tweets",
            headers={"X-API-Key": api_key},
            params=params,
            timeout=15,
        )
        if resp.status_code == 401:
            raise ApiAuthError(
                "twitterapi.io returned 401 Unauthorized during author baseline lookup. "
                "The API key is invalid, expired, revoked, or does not have access to "
                "the user timeline endpoint."
            )
        resp.raise_for_status()
        data = resp.json()
    except ApiAuthError:
        raise
    except requests.RequestException as exc:
        name = author.get("userName") or author.get("id") or "unknown"
        log(f"  [!] Author baseline lookup failed for {name}: {exc}")
        return []

    return data.get("tweets", []) or []


def author_breakout_multiple(tweet: dict, history: list[dict]) -> float:
    baselines = []
    for recent in history:
        if recent.get("id") == tweet.get("id"):
            continue
        if recent.get("retweeted_tweet") or recent.get("isReply"):
            continue
        baselines.append(weighted_engagement(recent))

    if len(baselines) < 3:
        return 1.0

    baseline = statistics.median(baselines)
    current = weighted_engagement(tweet)
    return current / max(1.0, baseline)


def best_system_label(analysis: dict) -> str | None:
    ordered_terms = [
        "court filing",
        "investigation",
        "corruption",
        "whistleblower",
        "law",
        "bill",
        "ruling",
        "policy",
        "sanctions",
        "border",
        "treaty",
        "corridor",
        "checkpoint",
        "supply chain",
        "trade",
        "tariff",
        "port",
        "pipeline",
        "blackout",
        "power grid",
        "ceasefire",
        "drone",
        "missile",
        "blockade",
        "military",
        "wildfire",
        "flood",
        "earthquake",
        "drought",
        "lithium",
        "rare earths",
    ]
    matches = analysis["system_matches"] | analysis["evidence_matches"]
    for term in ordered_terms:
        if term in matches:
            return SYSTEM_LABELS.get(term, term)
    for term in sorted(matches):
        return SYSTEM_LABELS.get(term, term)
    return None


def pick_primary_phrase(analysis: dict) -> str | None:
    best_phrase = None
    best_score = -999

    for phrase in analysis["named_phrases"]:
        label = normalize_label(phrase).lstrip("#")
        if not label:
            continue

        score = len(label.split())
        if label in GENERIC_PHRASE_LABELS:
            score -= 6
        if any(label.startswith(prefix) for prefix in TITLE_DEMOTION_PREFIXES):
            score -= 3
        if label in GEO_TERMS:
            score += 3
        if any(term in label for term in TITLE_HINT_TERMS):
            score += 4
        if phrase.startswith("#"):
            score -= 4
        if phrase.isupper():
            score += 4

        if score > best_score:
            best_score = score
            best_phrase = phrase.lstrip("#")

    return best_phrase


def title_suffix(analysis: dict, primary_phrase: str | None) -> str | None:
    phrase_label = normalize_label(primary_phrase or "")

    if "court filing" in analysis["evidence_matches"]:
        return "court filing"
    if "ruling" in analysis["system_matches"]:
        return "ruling"
    if "complaint" in analysis["match_text"] and "report" in analysis["evidence_matches"]:
        return "complaint"
    if "investigation" in analysis["system_matches"] or "investigation" in analysis["evidence_matches"]:
        return "investigation"
    if "bill" in analysis["system_matches"] and "bill" not in phrase_label:
        return "bill"
    if (
        analysis["story_type"] == "Policy / legal shift"
        and "act" in phrase_label
    ):
        return "ruling"
    if (
        analysis["story_type"] == "Policy / legal shift"
        and "court" not in phrase_label
    ):
        return "court"
    if (
        analysis["story_type"] == "Visual evidence"
        and "satellite" in analysis["evidence_matches"]
    ):
        return "satellite damage"
    if (
        analysis["story_type"] == "Visual evidence"
        and "footage" in analysis["evidence_matches"]
    ):
        return "footage"
    if "report" in analysis["evidence_matches"] and "report" not in phrase_label:
        return "report"
    return None


def normalize_rendered_title(title: str) -> str:
    title = re.sub(r"\bAB\b", "Air Base", title)
    title = re.sub(r"\bUS\b", "U.S.", title)
    title = re.sub(r"\s+", " ", title)
    return title.strip()


def derive_lead_title(tweet: dict) -> str:
    analysis = tweet["_analysis"]
    primary_phrase = pick_primary_phrase(analysis)
    suffix = title_suffix(analysis, primary_phrase)
    geo_label = sorted(analysis["geo_matches"])[0].title() if analysis["geo_matches"] else None

    if primary_phrase:
        phrase_label = normalize_label(primary_phrase)
        if (
            geo_label
            and geo_label.lower() not in phrase_label
            and any(term in phrase_label for term in TITLE_HINT_TERMS)
        ):
            title = f"{geo_label} {primary_phrase}"
        else:
            title = primary_phrase

        if suffix and suffix not in phrase_label:
            title = f"{title} {suffix}"
        return normalize_rendered_title(title)

    system_label = best_system_label(analysis)
    if geo_label and suffix:
        return normalize_rendered_title(f"{geo_label} {suffix}")
    if geo_label and system_label:
        return normalize_rendered_title(f"{geo_label} {system_label}")
    if geo_label:
        return normalize_rendered_title(geo_label)

    first_sentence = re.split(r"[.!?]", analysis["raw_text"])[0].strip()
    return normalize_rendered_title(first_sentence[:80] or "(untitled lead)")


def lead_key(tweet: dict) -> str:
    analysis = tweet["_analysis"]
    pieces = []
    title = normalize_label(derive_lead_title(tweet))
    if title:
        pieces.append(title)

    for phrase in analysis["named_phrases"][:2]:
        label = normalize_label(phrase).lstrip("#")
        if label and label not in pieces and label not in WEAK_LABEL_TERMS:
            pieces.append(label)

    for term in sorted(analysis["geo_matches"])[:1]:
        if term not in pieces:
            pieces.append(term)

    if not pieces:
        pieces.extend(analysis["keywords"][:3])

    key = " | ".join(piece for piece in pieces if piece)
    return key or f"tweet:{tweet.get('id')}"


def why_it_works(tweet: dict) -> str:
    analysis = tweet["_analysis"]
    parts = ["small-account breakout"]
    breakout_multiple = tweet.get("_author_breakout_multiple", 1.0)

    if breakout_multiple >= 2.5:
        parts.append(f"{breakout_multiple:.1f}x author baseline")
    if analysis["has_media"] or analysis["has_article_card"]:
        parts.append("visual or source material attached")
    if analysis["has_external_url"]:
        parts.append("external source link")
    if analysis["evidence_matches"]:
        parts.append("concrete evidence cues")
    if analysis["number_hits"] >= 2:
        parts.append("specific numbers or scale")
    if analysis["system_matches"] or analysis["institution_matches"]:
        parts.append("clear systems angle")

    return "; ".join(parts[:4]).capitalize() + "."


def evidence_summary(tweet: dict) -> str:
    analysis = tweet["_analysis"]
    labels = []
    for term in sorted(analysis["evidence_matches"]):
        labels.append(term)
    if analysis["has_media"]:
        labels.append("media")
    if analysis["has_external_url"]:
        labels.append("external-link")
    if analysis["has_article_card"]:
        labels.append("article-card")
    if analysis["looks_like_thread"]:
        labels.append("thread")
    if analysis["number_hits"]:
        labels.append("numbers")
    deduped = []
    seen = set()
    for label in labels:
        if label not in seen:
            seen.add(label)
            deduped.append(label)
    return ", ".join(deduped[:6])


def supporting_examples(group: dict) -> list[dict]:
    examples = []
    for tweet in sorted(group["tweets"], key=lambda item: item["_final_score"], reverse=True)[:MAX_SUPPORTING_TWEETS]:
        examples.append(
            {
                "author": tweet.get("author", {}).get("userName"),
                "followers": follower_count(tweet),
                "likes": tweet.get("likeCount"),
                "retweets": tweet.get("retweetCount"),
                "views": tweet.get("viewCount"),
                "breakout_multiple": round(tweet.get("_author_breakout_multiple", 1.0), 2),
                "story_type": tweet["_analysis"]["story_type"],
                "why_it_works": why_it_works(tweet),
                "url": tweet.get("url"),
                "text": tweet["_analysis"]["raw_text"][:220],
            }
        )
    return examples


def group_leads(tweets: list[dict]) -> list[dict]:
    groups: dict[str, dict] = {}

    for tweet in sorted(tweets, key=lambda item: item["_final_score"], reverse=True):
        key = lead_key(tweet)
        group = groups.get(key)
        if group is None:
            group = {
                "key": key,
                "title": derive_lead_title(tweet),
                "tweets": [],
                "authors": set(),
                "buckets": Counter(),
                "story_types": Counter(),
                "best_tweet": tweet,
            }
            groups[key] = group

        group["tweets"].append(tweet)
        author = tweet.get("author", {}).get("id") or tweet.get("author", {}).get("userName")
        if author:
            group["authors"].add(author)
        for bucket in tweet.get("_matched_buckets", []):
            group["buckets"][bucket] += 1
        group["story_types"][tweet["_analysis"]["story_type"]] += 1

        if tweet["_final_score"] > group["best_tweet"]["_final_score"]:
            group["best_tweet"] = tweet
            group["title"] = derive_lead_title(tweet)

    output = []
    for group in groups.values():
        support_count = len(group["tweets"])
        unique_authors = len(group["authors"])
        score = group["best_tweet"]["_final_score"]
        score *= 1 + min(0.30, 0.08 * max(0, support_count - 1))
        score *= 1 + min(0.22, 0.06 * max(0, unique_authors - 1))
        group["lead_score"] = score
        group["support_count"] = support_count
        group["unique_authors"] = unique_authors
        group["story_type"] = group["story_types"].most_common(1)[0][0]
        output.append(group)

    output.sort(key=lambda item: item["lead_score"], reverse=True)
    return output


def run(
    api_key: str,
    min_followers: int,
    max_followers: int,
    min_likes: int,
    min_retweets: int,
    min_view_ratio: float,
    hours_back: int,
    top_n: int,
    output_format: str,
    pages_per_bucket: int,
    query_type: str,
    author_check_limit: int,
):
    planned_api_calls = (len(SEARCH_BUCKETS) * pages_per_bucket) + author_check_limit
    log(f"\nSearching {len(SEARCH_BUCKETS)} documentary-style buckets...")
    log(
        "  Filters: "
        f"followers={min_followers:,}-{max_followers:,} | "
        f"min_likes={min_likes:,} | min_retweets={min_retweets:,} | "
        f"min_view_ratio={min_view_ratio:.1f} | last {hours_back}h"
    )
    log(
        "  Strategy: story-seed retrieval + author breakout baseline "
        f"| up to {planned_api_calls} API calls | queryType={query_type}\n"
    )

    all_tweets: dict[str, dict] = {}

    for index, bucket in enumerate(SEARCH_BUCKETS, 1):
        query = bucket_query(bucket, min_likes, min_retweets)
        log(
            f"  [{index:02d}/{len(SEARCH_BUCKETS)}] {bucket['name']} "
            f"({pages_per_bucket} page{'s' if pages_per_bucket != 1 else ''})"
        )
        try:
            tweets = advanced_search(query, api_key, hours_back, pages_per_bucket, query_type)
        except ApiAuthError as exc:
            log(f"  [!] {exc}")
            raise SystemExit(2)
        log(f"         -> {len(tweets)} raw tweets retrieved")

        for tweet in tweets:
            tweet_id = tweet.get("id")
            if not tweet_id:
                continue

            if tweet_id not in all_tweets:
                tweet["_matched_buckets"] = [bucket["name"]]
                all_tweets[tweet_id] = tweet
            else:
                matched = all_tweets[tweet_id].setdefault("_matched_buckets", [])
                if bucket["name"] not in matched:
                    matched.append(bucket["name"])

        time.sleep(0.15)

    log(f"\nCollected {len(all_tweets):,} unique tweets.")

    for tweet in all_tweets.values():
        tweet["_analysis"] = analyze_tweet(tweet)

    eligible = [
        tweet
        for tweet in all_tweets.values()
        if is_eligible(
            tweet,
            min_followers,
            max_followers,
            min_likes,
            min_retweets,
            min_view_ratio,
            hours_back,
        )
    ]
    log(f"Eligible story-seed tweets: {len(eligible):,}")

    if not eligible:
        log("No tweets cleared the documentary-style filters.")
        if output_format == "json":
            print("[]")
        return

    for tweet in eligible:
        tweet["_preliminary_score"] = candidate_quality_score(tweet)

    preliminary = sorted(eligible, key=lambda item: item["_preliminary_score"], reverse=True)

    author_histories: dict[str, list[dict]] = {}
    checked_authors = 0
    for tweet in preliminary:
        if checked_authors >= author_check_limit:
            break

        author = tweet.get("author", {})
        author_key = author.get("id") or author.get("userName")
        if not author_key or author_key in author_histories:
            continue

        history = fetch_author_history(api_key, author)
        author_histories[author_key] = history
        checked_authors += 1
        time.sleep(0.15)

    log(f"Author baselines checked: {checked_authors}")

    for tweet in eligible:
        author = tweet.get("author", {})
        author_key = author.get("id") or author.get("userName")
        history = author_histories.get(author_key, [])
        tweet["_author_breakout_multiple"] = author_breakout_multiple(tweet, history)
        tweet["_final_score"] = final_seed_score(tweet)

    leads = group_leads(eligible)[:top_n]
    log(f"Final leads: {len(leads)}\n")

    if output_format == "json":
        payload = []
        for rank, group in enumerate(leads, 1):
            best = group["best_tweet"]
            payload.append(
                {
                    "rank": rank,
                    "lead_title": group["title"],
                    "lead_score": round(group["lead_score"], 4),
                    "story_type": group["story_type"],
                    "related_tweets": group["support_count"],
                    "unique_authors": group["unique_authors"],
                    "buckets": [bucket for bucket, _ in group["buckets"].most_common()],
                    "best_tweet": {
                        "score": round(best["_final_score"], 4),
                        "author": best.get("author", {}).get("userName"),
                        "author_followers": follower_count(best),
                        "likes": best.get("likeCount"),
                        "retweets": best.get("retweetCount"),
                        "views": best.get("viewCount"),
                        "view_ratio": round(view_ratio(best), 2),
                        "breakout_multiple": round(best.get("_author_breakout_multiple", 1.0), 2),
                        "created_at": best.get("createdAt"),
                        "evidence": evidence_summary(best),
                        "why_it_works": why_it_works(best),
                        "text": best["_analysis"]["raw_text"][:240],
                        "url": best.get("url"),
                    },
                    "supporting_examples": supporting_examples(group),
                }
            )
        print(json.dumps(payload, indent=2))
        return

    if output_format == "csv":
        writer = csv.writer(sys.stdout)
        writer.writerow(
            [
                "rank",
                "lead_title",
                "lead_score",
                "story_type",
                "related_tweets",
                "unique_authors",
                "buckets",
                "best_author",
                "best_followers",
                "best_likes",
                "best_retweets",
                "best_views",
                "best_view_ratio",
                "best_breakout_multiple",
                "evidence",
                "why_it_works",
                "best_preview",
                "best_url",
            ]
        )
        for rank, group in enumerate(leads, 1):
            best = group["best_tweet"]
            writer.writerow(
                [
                    rank,
                    group["title"],
                    round(group["lead_score"], 4),
                    group["story_type"],
                    group["support_count"],
                    group["unique_authors"],
                    " | ".join(bucket for bucket, _ in group["buckets"].most_common()),
                    best.get("author", {}).get("userName", ""),
                    follower_count(best),
                    best.get("likeCount", ""),
                    best.get("retweetCount", ""),
                    best.get("viewCount", ""),
                    round(view_ratio(best), 2),
                    round(best.get("_author_breakout_multiple", 1.0), 2),
                    evidence_summary(best),
                    why_it_works(best),
                    best["_analysis"]["raw_text"][:180],
                    best.get("url", ""),
                ]
            )
        return

    divider = "-" * 148
    print(divider)
    print(
        f"{'RANK':<5} {'LEAD SCORE':>11}  {'LEAD TITLE':<34} "
        f"{'TYPE':<24} {'AUTHOR':<18} {'BREAKOUT':>9}  PREVIEW"
    )
    print(divider)

    for rank, group in enumerate(leads, 1):
        best = group["best_tweet"]
        author = best.get("author", {})
        handle = f"@{author.get('userName', '?')}"
        preview = best["_analysis"]["raw_text"][:54]
        print(
            f"{rank:<5} {group['lead_score']:>11.4f}  {group['title'][:34]:<34} "
            f"{group['story_type'][:24]:<24} {handle:<18} "
            f"{best.get('_author_breakout_multiple', 1.0):>9.2f}x  {preview}"
        )
        print(
            "      "
            f"Buckets: {', '.join(bucket for bucket, _ in group['buckets'].most_common())} | "
            f"followers={follower_count(best):,} likes={best.get('likeCount', 0):,} "
            f"rts={best.get('retweetCount', 0):,} views={best.get('viewCount', 0):,} "
            f"view/follower={view_ratio(best):.1f}"
        )
        print(
            "      "
            f"Evidence: {evidence_summary(best)} | Why it works: {why_it_works(best)}"
        )
        print(f"      URL: {best.get('url', '')}")
        print()

    print(divider)
    print(f"\nDone. Showing top {len(leads)} documentary-style video leads.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Find small-account breakout tweets that can inspire documentary-style shorts."
    )
    parser.add_argument("--api-key", required=True, help="Your twitterapi.io API key")
    parser.add_argument(
        "--min-followers",
        type=int,
        default=DEFAULT_MIN_FOLLOWERS,
        help=f"Min author followers to consider (default: {DEFAULT_MIN_FOLLOWERS})",
    )
    parser.add_argument(
        "--max-followers",
        type=int,
        default=DEFAULT_MAX_FOLLOWERS,
        help=f"Max author followers to consider (default: {DEFAULT_MAX_FOLLOWERS})",
    )
    parser.add_argument(
        "--min-likes",
        type=int,
        default=DEFAULT_MIN_LIKES,
        help=f"Min likes to consider (default: {DEFAULT_MIN_LIKES})",
    )
    parser.add_argument(
        "--min-retweets",
        type=int,
        default=DEFAULT_MIN_RETWEETS,
        help=f"Min retweets to consider (default: {DEFAULT_MIN_RETWEETS})",
    )
    parser.add_argument(
        "--min-view-ratio",
        type=float,
        default=DEFAULT_MIN_VIEW_RATIO,
        help=f"Min views/followers ratio (default: {DEFAULT_MIN_VIEW_RATIO})",
    )
    parser.add_argument(
        "--hours-back",
        type=int,
        default=DEFAULT_HOURS_BACK,
        help=f"How many hours back to search (default: {DEFAULT_HOURS_BACK})",
    )
    parser.add_argument(
        "--pages-per-bucket",
        type=int,
        default=DEFAULT_PAGES_PER_BUCKET,
        help=f"Pages to fetch per search bucket (default: {DEFAULT_PAGES_PER_BUCKET})",
    )
    parser.add_argument(
        "--query-type",
        choices=["Latest", "Top"],
        default=DEFAULT_QUERY_TYPE,
        help=f"Search mode for each bucket (default: {DEFAULT_QUERY_TYPE})",
    )
    parser.add_argument(
        "--author-check-limit",
        type=int,
        default=DEFAULT_AUTHOR_CHECK_LIMIT,
        help=f"How many candidate authors to baseline-check (default: {DEFAULT_AUTHOR_CHECK_LIMIT})",
    )
    parser.add_argument(
        "--yolo",
        action="store_true",
        help="Bias toward recall: deeper search, wider time window, and a softer breakout floor.",
    )
    parser.add_argument(
        "--top-n",
        type=int,
        default=DEFAULT_TOP_N,
        help=f"Number of final leads to show (default: {DEFAULT_TOP_N})",
    )
    parser.add_argument(
        "--output",
        choices=["table", "json", "csv"],
        default="table",
        help="Output format (default: table)",
    )

    args = parser.parse_args()

    if args.yolo:
        args.hours_back = max(args.hours_back, 96)
        args.pages_per_bucket = max(args.pages_per_bucket, 6)
        args.author_check_limit = max(args.author_check_limit, 20)
        args.min_view_ratio = min(args.min_view_ratio, 0.75)

    run(
        api_key=args.api_key,
        min_followers=args.min_followers,
        max_followers=args.max_followers,
        min_likes=args.min_likes,
        min_retweets=args.min_retweets,
        min_view_ratio=args.min_view_ratio,
        hours_back=args.hours_back,
        top_n=args.top_n,
        output_format=args.output,
        pages_per_bucket=args.pages_per_bucket,
        query_type=args.query_type,
        author_check_limit=args.author_check_limit,
    )
