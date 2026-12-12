"""Allowlisted public datasets. No transcripts, countries or user URLs in requests."""
from __future__ import annotations

import hashlib
import json
import re
import time
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation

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
}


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
    """Per-job cache, including failures. Max 8 datasets and 2 attempts per dataset."""
    def __init__(self, online: bool):
        self.online = online
        self.cache = {}
        self.deadline = None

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
            status = key if key in {"supported", "contradicted"} else "insufficient"
            zh, en = _REASONS[key]
            return dict(item, status=status, reason_code=key, reason=zh, reason_en=en, sources=sources or [])

        if not self.online:
            return outcome("offline")
        assertion = claim.get("assertion") or {}
        relation = assertion.get("relation")
        if relation not in _CATALOG:
            return outcome("unsupported")
        year = assertion.get("year", "")
        if relation != "capital" and not re.fullmatch(r"(?:19|20)\d\d", year):
            return outcome("unsupported")
        subject = assertion["subject"]
        locale = "zh/" if re.search(r"[\u3400-\u9fff]", subject) else ""
        dataset = self._dataset(relation, year, locale, tick)
        if isinstance(dataset, str):
            return outcome(dataset)
        index, source = dataset
        rows = index.get(subject, [])
        if len(rows) != 1:
            return outcome("missing")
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
