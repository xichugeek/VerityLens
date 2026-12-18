"""Allowlisted public datasets. No transcripts, countries or user URLs in requests."""
from __future__ import annotations

import hashlib
import json
import re
import time
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from urllib.parse import quote

import httpx

from .semantic_rules import city, country, distinct_cities


_CATALOG = {
    "capital": ("", "Country metadata • capitalCity"),
    "population": ("SP.POP.TOTL", "Population, total"),
    "gdp_usd": ("NY.GDP.MKTP.CD", "GDP, current US$"),
}
_REASONS = {
    "offline": ("未授权联网，未比对外部来源。", "External verification was disabled."),
    "unsupported": ("暂无可直接核对这条陈述的结构化来源。", "No matching structured source for this claim."),
    "unavailable": ("来源不可用或响应异常，未取得可核实的记录。", "Source unavailable or invalid. No record verified."),
    "budget": ("本次联网核查已达到请求或时间上限。", "Online checks reached the request or time limit."),
    "missing": ("来源中未能唯一匹配国家、年份或指标。", "No unique country, year or indicator match."),
    "ambiguous": ("地名可能有不同译法，需核对原始记录。", "Ambiguous place name. Review the original record."),
    "precision": ("单位、四舍五入或数据版本会影响比较，需人工核对。", "Review units, rounding and data revisions."),
    "supported": ("陈述与所引记录相符。", "The claim agrees with the cited record."),
    "contradicted": ("陈述与所引记录不符。", "The claim conflicts with the cited record."),
    "context_found": (
        "已检索到相关公开百科记录供核对，但原话包含需人工对照语境核实的细节。",
        "Retrieved relevant public reference record; verify claim details against the cited excerpt.",
    ),
    "prediction": (
        "该陈述属于未来预测或目标承诺，尚无法作为既成事实核实。",
        "Forward-looking prediction or target; cannot be verified as current fact.",
    ),
    "prediction_context": (
        "该陈述属于未来预测或目标承诺，暂无法作为既成事实核实；已附相关公开背景供参考。",
        "Forward-looking prediction or target; cannot be verified as current fact. Background reference attached.",
    ),
    "wiki_supported": (
        "陈述中的关键时间、数值或实体信息与公开百科记录一致。",
        "Key date, figure, or entity details in this claim match the cited public reference.",
    ),
    "wiki_contradicted": (
        "陈述中的关键年份或基础事实与公开百科记录存在差异，请对照原话复核。",
        "Key year or factual detail conflicts with the cited public reference. Review in context.",
    ),
}
_STOPWORDS = {
    "the", "and", "for", "that", "this", "with", "from", "have", "has", "had", "was", "were", "are",
    "will", "would", "could", "should", "about", "into", "over", "under", "more", "most", "very",
    "just", "like", "they", "them", "their", "there", "been", "being", "than", "then", "also",
    "going", "really", "actually", "think", "know", "make", "made", "said", "says", "which", "when",
    "where", "what", "while", "some", "many", "much", "only", "even", "well", "good", "great",
}
_YEAR_RE = re.compile(r"\b(?:18|19|20)\d{2}\b")
_NUM_RE = re.compile(r"\b\d+(?:,\d{3})*(?:\.\d+)?\b")
_FOUNDED_RE = re.compile(r"\b(?:founded|established|incorporated|started|launched|created|born)\b.*?\b((?:18|19|20)\d{2})\b", re.I)


def _fetch_wiki_json(url: str, timeout: float) -> tuple[dict, str]:
    with httpx.stream(
        "GET", url, timeout=timeout, follow_redirects=False,
        headers={"User-Agent": "VerityLens/0.2 (https://github.com/xichugeek/VerityLens; public fact verification)"},
    ) as response:
        response.raise_for_status()
        raw = bytearray()
        for block in response.iter_bytes(65536):
            raw.extend(block)
            if len(raw) > 2_000_000:
                raise ValueError("Wikipedia response exceeded size limit")
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError("Unexpected Wikipedia response")
    return data, hashlib.sha256(raw).hexdigest()


def _fetch_wikipedia(entity: str, lang: str, timeout: float) -> tuple[dict, dict] | None:
    """Query Wikipedia public MediaWiki API for a named public entity."""
    host = "zh.wikipedia.org" if lang == "zh" else "en.wikipedia.org"
    encoded = quote(entity.strip().replace(" ", "_"), safe="")
    url = (
        f"https://{host}/w/api.php?action=query&prop=extracts|info&inprop=url"
        f"&exintro=1&explaintext=1&redirects=1&titles={encoded}&format=json&formatversion=2"
    )
    data, digest = _fetch_wiki_json(url, timeout)
    pages = data.get("query", {}).get("pages", [])
    page = next((p for p in pages if isinstance(p, dict) and not p.get("missing") and p.get("extract")), None)
    if not page:
        # Fallback to MediaWiki search for top matching article title.
        search_url = (
            f"https://{host}/w/api.php?action=query&list=search&srlimit=1"
            f"&srsearch={quote(entity.strip(), safe='')}&format=json&formatversion=2"
        )
        sdata, _ = _fetch_wiki_json(search_url, timeout)
        hits = sdata.get("query", {}).get("search", [])
        if not hits or not hits[0].get("title"):
            return None
        resolved = quote(hits[0]["title"].replace(" ", "_"), safe="")
        url = (
            f"https://{host}/w/api.php?action=query&prop=extracts|info&inprop=url"
            f"&exintro=1&explaintext=1&redirects=1&titles={resolved}&format=json&formatversion=2"
        )
        data, digest = _fetch_wiki_json(url, timeout)
        pages = data.get("query", {}).get("pages", [])
        page = next((p for p in pages if isinstance(p, dict) and not p.get("missing") and p.get("extract")), None)
    if not page:
        return None
    title = str(page.get("title") or entity)
    fullurl = str(page.get("fullurl") or f"https://{host}/wiki/{quote(title.replace(' ', '_'))}")
    extract = re.sub(r"\s+", " ", str(page.get("extract", ""))).strip()
    sentences = [s.strip() for s in re.split(r"(?<=[.!?。！？])\s+", extract) if s.strip()]
    source = {
        "url": fullurl,
        "title": f"Wikipedia • {title}",
        "retrieved_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "sha256": digest,
        "terms_url": "https://creativecommons.org/licenses/by-sa/4.0/",
    }
    return {"title": title, "extract": extract, "sentences": sentences}, source


def _tokens(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9]{3,}|[\u3400-\u9fff]{2,}", text.casefold())
    return {w for w in words if w not in _STOPWORDS}


def _numbers_in(text: str) -> set[Decimal]:
    vals = set()
    for m in _NUM_RE.findall(text):
        try:
            vals.add(Decimal(m.replace(",", "")))
        except InvalidOperation:
            pass
    return vals


def _fetch(url: str, timeout: float) -> tuple[list, dict]:
    """Fail closed on redirects, oversized data, error messages or partial pages."""
    with httpx.stream("GET", url, timeout=timeout, follow_redirects=False,
                      headers={"User-Agent": "VerityLens/1.0 (public data verification)"}) as response:
        response.raise_for_status()
        raw = bytearray()
        for block in response.iter_bytes(65536):
            raw.extend(block)
            if len(raw) > 2_000_000:
                raise ValueError("Public response exceeded size limit")
    meta, rows = json.loads(raw)
    if (not isinstance(meta, dict) or str(meta.get("pages")) != "1" or not isinstance(rows, list)
            or not rows or not all(isinstance(row, dict) for row in rows)):
        raise ValueError("Unexpected World Bank response")
    return rows, {
        "url": url, "retrieved_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "sha256": hashlib.sha256(raw).hexdigest(),
        "terms_url": "https://www.worldbank.org/ext/en/legal/terms-conditions/datasets",
    }


class Verifier:
    """Per-job cache, including failures. Max 8 World Bank datasets and 12 Wikipedia entities."""
    def __init__(self, online: bool, open_verify: bool = False):
        self.online = online
        self.open_verify = open_verify
        self.cache = {}
        self.wiki_cache = {}
        self.deadline = None
        self.wiki_deadline = None

    def _wiki_entity(self, entity: str, lang: str, tick):
        key = (lang, entity.casefold())
        if key in self.wiki_cache:
            return self.wiki_cache[key]
        if self.wiki_deadline is None:
            self.wiki_deadline = time.monotonic() + 45
        if len(self.wiki_cache) >= 12 or self.wiki_deadline <= time.monotonic():
            return "budget"
        self.wiki_cache[key] = "unavailable"
        tick()
        remaining = self.wiki_deadline - time.monotonic()
        if remaining <= 0:
            return "budget"
        try:
            found = _fetch_wikipedia(entity, lang, min(6.0, remaining))
        except (httpx.HTTPError, ValueError, TypeError, RecursionError):
            return "unavailable"
        self.wiki_cache[key] = found if found else "missing"
        return self.wiki_cache[key]

    def _check_wikipedia(self, claim: dict, outcome, tick):
        entities = claim.get("entities") or []
        is_prediction = bool(claim.get("is_prediction"))
        text = claim["text"]
        # Skip ultra-short or non-substantive lines unless they mention a known entity.
        if not entities:
            return outcome("prediction" if is_prediction else "unsupported")
        lang = "zh" if re.search(r"[\u3400-\u9fff]", entities[0]) else "en"
        record = self._wiki_entity(entities[0], lang, tick)
        if isinstance(record, str):
            return outcome("prediction" if is_prediction else record)
        article, source = record
        sentences = article["sentences"] or [article["extract"]]
        claim_tokens = _tokens(text)
        claim_years = set(_YEAR_RE.findall(text))
        claim_nums = _numbers_in(text)

        # Rank sentences in the intro extract by overlap with claim tokens, years, and numbers.
        best_sentence = sentences[0]
        best_score = -1
        for sentence in sentences:
            s_tokens = _tokens(sentence)
            overlap = len(claim_tokens & s_tokens)
            year_hits = len(claim_years & set(_YEAR_RE.findall(sentence)))
            num_hits = len(claim_nums & _numbers_in(sentence))
            score = overlap * 2 + year_hits * 5 + num_hits * 3
            if score > best_score:
                best_score = score
                best_sentence = sentence

        excerpt = best_sentence[:360] + ("…" if len(best_sentence) > 360 else "")
        sources = [dict(source, excerpt=excerpt)]

        if is_prediction:
            return outcome("prediction_context", sources)

        # Conservative founding/launch year contradiction check.
        m_claim = _FOUNDED_RE.search(text)
        m_ref = _FOUNDED_RE.search(article["extract"])
        if m_claim and m_ref and m_claim.group(1) != m_ref.group(1):
            ref_sent = next((s for s in sentences if m_ref.group(1) in s), best_sentence)
            sources = [dict(source, excerpt=ref_sent[:360])]
            return outcome("wiki_contradicted", sources)

        # Conservative corroboration check: require meaningful lexical overlap + matching year or specific figure.
        best_tokens = _tokens(best_sentence)
        shared_tokens = claim_tokens & best_tokens
        ref_years = set(_YEAR_RE.findall(best_sentence))
        ref_nums = _numbers_in(best_sentence)
        matched_year = bool(claim_years & ref_years)
        matched_num = any(
            abs(c - r) <= max(Decimal(1), abs(r) * Decimal("0.05"))
            for c in claim_nums for r in ref_nums
            if abs(c) >= 10
        )
        if len(shared_tokens) >= 2 and (matched_year or matched_num):
            return outcome("wiki_supported", sources)

        return outcome("context_found", sources)

    def _dataset(self, relation: str, year: str, locale: str, tick):
        code, title = _CATALOG[relation]
        suffix = f"/all/indicator/{code}" if code else ""
        date = f"&date={year}" if code else ""
        base = f"https://api.worldbank.org/v2/{locale}country{suffix}"
        url = f"{base}?format=json{date}&per_page=400"
        if url in self.cache:
            return self.cache[url]
        if self.deadline is None:
            self.deadline = time.monotonic() + 35
        if len(self.cache) >= 8 or self.deadline <= time.monotonic():
            return "budget"
        self.cache[url] = "unavailable"
        for endpoint in (url, f"{base}?per_page=400{date}&format=json"):
            tick()
            remaining = self.deadline - time.monotonic()
            if remaining <= 0:
                break
            try:
                rows, source = _fetch(endpoint, min(6.0, remaining))
            except (httpx.HTTPError, ValueError, TypeError, RecursionError):
                continue
            index = {}
            for item in rows:
                if code:
                    indicator, nation = item.get("indicator"), item.get("country")
                    if not isinstance(indicator, dict) or not isinstance(nation, dict):
                        continue
                    if indicator.get("id") != code or item.get("date") != year:
                        continue
                    name = nation.get("value")
                else:
                    name = item.get("name")
                if isinstance(name, str) and name:
                    index.setdefault(country(name), []).append(item)
            if index:
                self.cache[url] = index, dict(source, title="World Bank • " + title)
                break
        return self.cache[url]

    def check(self, claim: dict, tick=lambda: None) -> dict:
        item = dict(claim_id=claim["id"], start=claim["start"], end=claim["end"], text=claim["text"])

        def outcome(key: str, sources=None):
            if key in {"supported", "wiki_supported"}:
                status = "supported"
            elif key in {"contradicted", "wiki_contradicted"}:
                status = "contradicted"
            else:
                status = "insufficient"
            zh, en = _REASONS[key]
            return dict(item, status=status, reason_code=key, reason=zh, reason_en=en, sources=sources or [])

        if not self.online and not self.open_verify:
            return outcome("offline")
        assertion = claim.get("assertion") or {}
        relation = assertion.get("relation")
        if self.online and relation in _CATALOG:
            year = assertion.get("year", "")
            if relation != "capital" and not re.fullmatch(r"(?:19|20)\d\d", year):
                return self._check_wikipedia(claim, outcome, tick) if self.open_verify else outcome("unsupported")
            subject = assertion["subject"]
            locale = "zh/" if re.search(r"[\u3400-\u9fff]", subject) else ""
            dataset = self._dataset(relation, year, locale, tick)
            if isinstance(dataset, str):
                return outcome(dataset)
            index, source = dataset
            rows = index.get(subject, [])
            if len(rows) != 1:
                return self._check_wikipedia(claim, outcome, tick) if self.open_verify else outcome("missing")
            row, value = rows[0], assertion["value"]
            if relation == "capital":
                raw = row.get("capitalCity")
                if not isinstance(raw, str) or not raw.strip() or len(raw) > 100:
                    return outcome("missing")
                excerpt = {key: row.get(key) for key in ("id", "name", "capitalCity")}
                match = city(raw) == value
                clear = distinct_cities(city(raw), value)
                uncertain = "ambiguous"
            else:
                raw = row.get("value")
                if not isinstance(raw, (int, float)) or isinstance(raw, bool):
                    return outcome("missing")
                try:
                    number = Decimal(str(raw))
                    if not number.is_finite():
                        return outcome("missing")
                    difference = abs(number - Decimal(value))
                except InvalidOperation:
                    return outcome("missing")
                excerpt = {key: row.get(key) for key in ("countryiso3code", "date", "value")}
                excerpt["indicator"] = row["indicator"]["id"]
                match = difference == 0
                # A close but non-exact number may be rounded or from another release.
                clear = difference > max(Decimal(1), abs(number) * Decimal("0.05"))
                uncertain = "precision"
            sources = [dict(source, excerpt=json.dumps(excerpt, ensure_ascii=False))]
            if not match and not clear:
                return outcome(uncertain, sources)
            agrees = match != assertion["negated"]
            return outcome("supported" if agrees else "contradicted", sources)

        if self.open_verify:
            return self._check_wikipedia(claim, outcome, tick)
        return outcome("unsupported")
