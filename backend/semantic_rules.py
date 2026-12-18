"""Transparent bilingual rules. A match flags a review candidate, never intent."""
from __future__ import annotations

import re
import unicodedata
from datetime import datetime
from decimal import Decimal


# Limited grammar and place-name variants common in ASR. Never change quoted text.
_VARIANTS = str.maketrans({
    "國":"国", "團":"团", "隊":"队", "員":"员", "個":"个", "兩":"两", "項":"项",
    "獲":"获", "獎":"奖", "認":"认", "為":"为", "們":"们", "這":"这", "說":"说",
    "應":"应", "該":"该", "覺":"觉", "會":"会", "議":"议", "沒":"没", "從":"从",
    "時":"时", "間":"间", "點":"点", "開":"开", "結":"结", "計":"计", "萬":"万",
    "億":"亿", "總":"总", "簽":"签", "參":"参", "場":"场", "據":"据", "臺":"台",
    "裡":"里", "馬":"马", "蘭":"兰", "東":"东", "華":"华", "頓":"顿", "倫":"伦",
    "羅":"罗", "達":"达", "爾":"尔", "舉":"举", "辦":"办", "過":"过", "預":"预",
    "確":"确", "實":"实", "資":"资", "產":"产", "曆":"历", "體":"体", "劃":"划",
})


def canonical(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).casefold().replace("’", "'").translate(_VARIANTS)
    text = re.sub(r"\s+", " ", text).strip(" \t\r\n。.,!?;？！、…\"“”")
    return re.sub(r"(?<=[\u3400-\u9fff]) | (?=[\u3400-\u9fff])", "", text)


_QUESTION = re.compile(r"[?？]|(?:吗|呢|么)[。！]?$|^(?:who|what|where|why|when|how|is|do|did|are)\b", re.I)
_SPECULATIVE = re.compile(
    r"可能|也许|或许|大概|预计|假如|如果|据说|恐怕|猜测|估计|似乎|听说|未必|将会"
    r"|\b(?:might|may(?! \d)|could|maybe|probably|possibly|perhaps|would|if|allegedly|reportedly|suppose|guess|expect|seems?)\b"
)
_OPINION = re.compile(
    r"认为|觉得|我想|我看|看来|在我看来|喜欢|讨厌|漂亮|应该|精彩|最好|糟糕|美丽"
    r"|\b(?:(?:i|we) (?:think|believe|feel|prefer|like|love|hate)|in my (?:view|opinion)|should|best|worst|beautiful|wonderful|terrible)\b"
)
_FACT = re.compile(
    r"[0-9]|[有是为在去到获达签赢建起至于说开来没不曾做生发完已从]"
    r"|\b(?:am|is|are|was|were|won|did|has|have|had|do|does|got|saw|went|met|lost|made|took|said|\w{2,}ed)\b"
)
_HEDGE = re.compile(
    r"至少|至多|约|左右|以上|以下|接近|超过|不到|多于|少于|不满|不超过|大于|小于|[<>~≈]"
    r"|\b(?:about|at least|at most|over|under|around|approximately|nearly|more than|less than|between)\b"
)
_PREDICTION = re.compile(
    r"明年|后年|未来\d*年|将会|预计|计划在|目标是在?|有望|即将|到20(?:2[7-9]|[3-9]\d)年"
    r"|\b(?:will (?:be|have|make|produce|build|launch|reach|exceed|achieve|deliver|scale|become|enable|cost|save|do|see|grow|run|start)"
    r"|going to (?:be|have|make|produce|build|launch|reach|exceed|deliver|scale|become|see|start)"
    r"|we(?:'re| are) going to|next year|in the next \d+ years?|within \d+ years?"
    r"|by (?:202[7-9]|20[3-9]\d|the end of (?:this|next) year)"
    r"|plan(?:ning)? to|aim(?:ing)? to|target(?:ing)?|roadmap|expect(?:ed|ing)? to|hope(?:fully)? to|on track to)\b",
    re.I,
)
_SUPERLATIVE = re.compile(
    r"百分之百|100%|全球最大|世界第一|史无前例|史上最|最安全|最快|数量级|十倍|百倍|千倍|绝对|永远|彻底"
    r"|\b(?:100%|first[- ]ever|largest in the world|biggest in the world|fastest|safest|most advanced"
    r"|order(?:s)? of magnitude|\d+\s*(?:x|times)\s+(?:harder|safer|faster|better|cheaper|more|larger|bigger)"
    r"|by far|unprecedented|in human history|ever built|everyone on earth|virtually zero|completely autonomous)\b",
    re.I,
)
_METRIC_RE = re.compile(
    r"(?P<prefix>\$|€|£|¥|USD\s*)?"
    r"(?P<num>\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)"
    r"\s*(?P<scale>trillion|billion|million|thousand|hundred|gw|gigawatts?|mw|megawatts?|kw|kilowatts?|kwh|twh|gwh|tb|gb|%|percent|x|times|tons?|tonnes?|miles?|km|kilometers?|hours?|minutes?|seconds?|years?|months?|days?|亿|万|千|倍|吉瓦|兆瓦|千瓦|吨|公里|美元|元)?",
    re.I,
)
_ENTITY_STOP = {
    "the", "and", "but", "now", "nor", "yet", "for", "not", "too", "its", "our", "his", "her", "you", "who",
    "this", "that", "these", "those", "there", "their", "they", "what", "when", "where", "which", "however",
    "while", "with", "from", "into", "about", "after", "before", "because", "really", "actually", "basically",
    "probably", "obviously", "essentially", "literally", "frankly", "honestly", "fundamentally", "importantly",
    "thank", "thanks", "welcome", "everyone", "everybody", "maybe", "perhaps", "certainly", "definitely",
    "today", "tonight", "tomorrow", "yesterday", "monday", "tuesday", "wednesday", "thursday", "friday",
    "saturday", "sunday", "january", "february", "march", "april", "may", "june", "july", "august",
    "september", "october", "november", "december", "well", "yeah", "yes", "okay", "right", "look", "like", "just",
    "very", "much", "more", "most", "some", "many", "also", "then", "than", "here", "have", "been", "being",
    "going", "want", "need", "think", "know", "make", "made", "take", "good", "great", "amazing", "incredible",
    "awesome", "people", "thing", "things", "time", "year", "years", "world", "future", "question", "answer",
    "point", "kind", "sort", "part", "way", "lot", "bit", "first", "second", "third", "next", "last",
    "million", "billion", "trillion", "thousand", "hundred", "percent", "dollars",
}
_KNOWN_ENTITIES = [
    ("Full Self-Driving", "Tesla Autopilot"),
    ("FSD", "Tesla Autopilot"),
    ("Cybercab", "Tesla Cybercab"),
    ("Robotaxi", "Tesla Cybercab"),
    ("Optimus", "Optimus (robot)"),
    ("Giga Texas", "Gigafactory Texas"),
    ("Gigafactory Texas", "Gigafactory Texas"),
    ("Gigafactory", "Gigafactory"),
    ("Megapack", "Tesla Megapack"),
    ("Powerwall", "Tesla Powerwall"),
    ("Supercharger", "Tesla Supercharger"),
    ("Cybertruck", "Tesla Cybertruck"),
    ("Model Y", "Tesla Model Y"),
    ("Model 3", "Tesla Model 3"),
    ("Model S", "Tesla Model S"),
    ("Model X", "Tesla Model X"),
    ("Tesla Semi", "Tesla Semi"),
    ("Roadster", "Tesla Roadster (second generation)"),
    ("Tesla", "Tesla, Inc."),
    ("SpaceX", "SpaceX"),
    ("Starship", "SpaceX Starship"),
    ("Starlink", "Starlink"),
    ("Falcon 9", "Falcon 9"),
    ("Neuralink", "Neuralink"),
    ("xAI", "xAI"),
    ("Grok", "Grok (chatbot)"),
    ("Bitcoin", "Bitcoin"),
    ("Boring Company", "The Boring Company"),
    ("Elon Musk", "Elon Musk"),
    ("OpenAI", "OpenAI"),
    ("NVIDIA", "Nvidia"),
    ("TSMC", "TSMC"),
    ("Samsung", "Samsung Electronics"),
    ("Mars", "Mars"),
    ("Austin", "Austin, Texas"),
    ("Texas", "Texas"),
    ("California", "California"),
    ("China", "China"),
    ("Europe", "European Union"),
    ("America", "United States"),
    ("United States", "United States"),
    ("solar", "Solar power"),
    ("特斯拉", "特斯拉"),
    ("马斯克", "埃隆·马斯克"),
    ("星舰", "星舰 (SpaceX)"),
    ("擎天柱", "擎天柱 (机器人)"),
    ("星链", "星链"),
    ("比特币", "比特币"),
]

_SMALL = dict(zip(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split(),
    range(20),
))
_TENS = dict(zip("twenty thirty forty fifty sixty seventy eighty ninety".split(), range(20, 100, 10)))
_SMALL.update(_TENS)
_SMALL_WORD = "|".join(_SMALL)
_EN_NUMBER = re.compile(rf"\b({_SMALL_WORD})(?:[- ]({'|'.join(list(_SMALL)[1:10])}))?\b")
_CN_DIGIT = {ch: n for n, ch in enumerate("零一二三四五六七八九")} | {"两": 2, "〇": 0, "兩": 2}
_CN_SCALE = {"十": 10, "百": 100, "千": 1000, "万": 10_000, "亿": 100_000_000}
_CN_NUMBER = re.compile(r"[〇零一二三四五六七八九两兩十百千万亿]{1,20}")
_AMOUNT = r"\d{1,18}(?:\.\d{1,10})?"
_NUM = re.compile(rf"(?<![\da-z.]){_AMOUNT}(?![\da-z])")


def _cn_number(token: re.Match) -> str:
    raw = token[0]
    if all(ch in _CN_DIGIT for ch in raw):
        return "".join(str(_CN_DIGIT[ch]) for ch in raw)
    if raw in {"亿", "万", "千", "百"}:
        return raw  # may follow Arabic digits
    value = group = n = 0
    for ch in raw:
        if ch in _CN_DIGIT:
            n = _CN_DIGIT[ch]
        elif (scale := _CN_SCALE[ch]) < 10000:
            group += (n or 1) * scale
            n = 0
        else:
            value += (group + n) * scale
            group = n = 0
    return str(value + group + n)


def numbers(text: str) -> str:
    def english(match: re.Match) -> str:
        n = _SMALL[match[1]]
        if match[2] and n not in _TENS.values():
            return match[0]
        return str(n + _SMALL.get(match[2], 0))

    text = re.sub(r"(?<=\d),(?=\d{3}(?:\D|$))", "", text)
    return _EN_NUMBER.sub(english, _CN_NUMBER.sub(_cn_number, text))


# Translation aliases are deliberately separate. No country-to-capital answers
# are embedded in these dictionaries or used when online retrieval fails.
_COUNTRIES = {
    "美国": "united states", "英国": "united kingdom", "日本": "japan", "澳大利亚": "australia",
    "意大利": "italy", "德国": "germany", "法国": "france", "中国": "china", "加拿大": "canada",
    "韩国": "korea, rep.", "印度": "india", "新加坡": "singapore", "西班牙": "spain",
    "巴西": "brazil", "俄罗斯": "russian federation", "瑞士": "switzerland", "新西兰": "new zealand",
    "the united states": "united states", "usa": "united states", "the uk": "united kingdom",
    "the united kingdom": "united kingdom", "uk": "united kingdom", "south korea": "korea, rep.",
}
_CITIES = {
    "里昂": "lyon", "巴黎": "paris", "伦敦": "london", "马赛": "marseille", "柏林": "berlin",
    "东京": "tokyo", "北京": "beijing", "上海": "shanghai", "华盛顿": "washington dc",
    "悉尼": "sydney", "渥太华": "ottawa", "纽约": "new york", "多伦多": "toronto",
    "旧金山": "san francisco", "新德里": "new delhi", "圣保罗": "sao paulo", "新加坡": "singapore",
    "大阪": "osaka", "京都": "kyoto", "罗马": "rome", "首尔": "seoul", "马德里": "madrid",
    "莫斯科": "moscow", "堪培拉": "canberra", "慕尼黑": "munich", "米兰": "milan", "伯尔尼": "bern",
    "巴塞罗那": "barcelona", "惠灵顿": "wellington", "广州": "guangzhou", "深圳": "shenzhen",
    "波尔多": "bordeaux", "尼斯": "nice", "布鲁塞尔": "brussels", "维也纳": "vienna",
    "washington d.c": "washington dc", "washington, d.c": "washington dc",
    "washington": "washington dc", "nyc": "new york",
}


def country(name: str) -> str:
    key = canonical(name)
    return _COUNTRIES.get(key, key)


def city(name: str) -> str:
    key = canonical(name)
    return _CITIES.get(key, key)


def distinct_cities(left: str, right: str) -> bool:
    return left != right and left in _CITIES.values() and right in _CITIES.values()


_PLACE = r"[a-z\u3400-\u9fff][a-z.\u3400-\u9fff \-'’]{0,55}"
_CAPITALS = [
    rf"(?P<value>{_PLACE}) is (?P<neg>not )?(?:the )?capital(?: city)? of (?P<subject>{_PLACE})",
    rf"(?:the )?capital(?: city)? of (?P<subject>{_PLACE}) is (?P<neg>not )?(?P<value>{_PLACE})",
    rf"(?P<subject>{_PLACE})'s capital(?: city)? is (?P<neg>not )?(?P<value>{_PLACE})",
    rf"(?P<subject>{_PLACE}?)的?首都(?P<neg>不)?[是为](?P<value>{_PLACE})",
    rf"(?P<value>{_PLACE}?)(?P<neg>不)?是(?P<subject>{_PLACE}?)的?首都",
]
_UNITS = {"million": 10**6, "billion": 10**9, "trillion": 10**12, "万": 10**4, "亿": 10**8, "千": 10**3}
_YEAR = r"(?P<year>(?:19|20)\d{2})"
_SUBJECT = rf"(?P<subject>{_PLACE}?)"
_VALUE = rf"(?P<value>{_AMOUNT})"
_MEASURE = rf"{_VALUE}\s*(?P<unit>million|billion|trillion|万|亿|千)?"
_STATISTICS = {
    "population": [
        rf"{_SUBJECT}'s population was {_MEASURE} in {_YEAR}",
        rf"(?:the )?population of {_SUBJECT} (?:was|is) {_MEASURE} in {_YEAR}",
        rf"in {_YEAR},? {_SUBJECT} had {_MEASURE} people",
        rf"{_YEAR}年,?{_SUBJECT}的?(?:总)?人口(?:是|为|有|达到)?{_MEASURE}人?",
        rf"{_SUBJECT}(?:在)?{_YEAR}年的?(?:总)?人口(?:是|为|有|达到)?{_MEASURE}人?",
    ],
    "gdp_usd": [
        rf"{_SUBJECT}'s (?:nominal )?gdp was {_MEASURE} (?:current )?us dollars in {_YEAR}",
        rf"{_YEAR}年,?{_SUBJECT}的?(?:名义)?(?:gdp|国内生产总值)(?:是|为|达到)?{_MEASURE}美元",
    ],
}
_LOCATIONS = [
    rf"(?P<subject>.{{1,80}}?) (?:is|was) (?:located |held |based )?(?:in|at) (?P<value>{_PLACE})",
    rf"(?P<subject>.{{1,40}}?)(?:位于|设在|在)(?P<value>{_PLACE}?)(?:举行|召开|举办|开幕|开始)",
    rf"(?P<subject>.{{1,40}}?)(?:的地点是|地点为|位于|设在)(?P<value>{_PLACE})",
]
_WHEN = re.compile(
    r"\b(?:january|february|march|april|may|june|july|august|september|october|november|december)"
    r" \d{1,2}(?:,? \d{4})?|\d{4}[-/]\d{1,2}[-/]\d{1,2}|\d{4}年(?:\d{1,2}月(?:\d{1,2}[日号])?)?"
    r"|\d{1,2}月\d{1,2}[日号]|\d{1,2}:\d{2}(?: ?[ap]m)?|\d{1,2} ?[ap]m\b|(?:上午|下午|晚上)?\d{1,2}点(?:\d{1,2}分)?"
)
_TEMPORAL = re.compile(
    r"开始|结束|成立|开幕|完工|启动|开工|完成|发布|出生|签署|发生|举行|召开|建成|时间|日期|入职|离开"
    r"|\b(?:start\w*|end\w*|began|begin\w*|born|founded|opened|launch\w*|happened|date|time|held|occurred|signed|arriv\w*)\b"
)
_DENIAL = re.compile(r"\b(?:did not|do not|does not|not|never|no)\b|没有|从未|没|并未|不曾|不")
_ACTION = re.compile(r"签|去|见|参加|离开|到过|领取|拿|收到|支付|说|知道|认识|见过|看过|同意|承认|批准")
_EN_ACTION = re.compile(r"\b(?:sign|visit|attend|receive|approve|agree|accept|meet|go|know|see|say|take|pay|confirm|deny|support)\b")
_MONTHS = "january february march april may june july august september october november december".split()
_YEARS = re.compile(r"(?:19|20)\d{2}")


def _assertion(relation: str, subject: str, value: str, negated=False, **extra) -> dict:
    return dict(relation=relation, subject=subject.strip(), value=value.strip(), negated=negated, **extra)


def _time(subject: str, token: str) -> dict | None:
    parts = [int(n) for n in re.findall(r"\d+", token)]
    try:
        if month := re.match("[a-z]+", token):
            parts.insert(0, _MONTHS.index(month[0]) + 1)
            if len(parts) == 3:
                parts.insert(0, parts.pop())
        if "点" in token or ":" in token or token.endswith(("am", "pm")):
            hour, minute = parts[0], parts[1] if len(parts) > 1 else 0
            if token.startswith(("下午", "晚上")) or token.endswith("pm"):
                hour = hour % 12 + 12
            elif token.startswith("上午") or token.endswith("am"):
                hour %= 12
            if hour > 23 or minute > 59:
                return None
            return _assertion("time", subject, f"{hour:02}:{minute:02}", precision="minute")
        if len(parts) == 3:
            value = datetime(*parts).date().isoformat()
            precision = "date"
        elif len(parts) == 2 and parts[0] < 100:
            value, precision = datetime(2000, *parts).strftime("%m-%d"), "month-day"
        elif len(parts) == 2:
            value, precision = datetime(*parts, 1).strftime("%Y-%m"), "month"
        else:
            value, precision = str(parts[0]), "year"
        return _assertion("time", subject, value, precision=precision)
    except ValueError:
        return None


def _polarity(s: str) -> dict | None:
    base = _DENIAL.sub("", s)
    if _ACTION.search(s):
        base = re.sub(r"[了曾]|(?<=[见签去到收说做])过|(?<=我)确实", "", base)
    else:
        base = re.sub(r"\b(?:did|do|does)\b", "", base)
        for word, lemma in {
            "met": "meet", "went": "go", "knew": "know", "saw": "see",
            "said": "say", "took": "take", "paid": "pay", "denied": "deny",
        }.items():
            base = re.sub(rf"\b{word}\b", lemma, base)
        base = re.sub(r"\b(receive|approve|agree)d\b", r"\1", base)
        base = re.sub(r"\b(sign|visit|attend|accept|confirm|support)ed\b", r"\1", base)
        if not _EN_ACTION.search(base) and not re.search(r"\b(?:am|is|are|was|were)\b", base):
            return None
    return _assertion("polarity", canonical(base), "asserted", bool(_DENIAL.search(s)))


def extract(text: str) -> dict | None:
    """Build one conservative comparison slot. Leave ambiguous clauses unpaired."""
    s = canonical(text)
    s = re.sub(r"^(?:but|however|actually|in fact|yet|and|also)\b,?\s*|^(?:但是|其实|然而|事实上|但|另外),?", "", s)
    s = re.sub(r"\b(was|is|are|were|does|do|did)n['’]t\b", r"\1 not", s)
    if len(s) > 350 or _HEDGE.search(s) or len(_DENIAL.findall(s)) > 1 or re.search(r"not only|不仅", s):
        return None
    if "capital" in s or "首都" in s:
        for pattern in _CAPITALS:
            if m := re.fullmatch(pattern, s):
                return _assertion("capital", country(m["subject"]), city(m["value"]), bool(m["neg"]))
        return None

    numbered = numbers(s)
    for relation, patterns in _STATISTICS.items():
        for pattern in patterns:
            if m := re.fullmatch(pattern, numbered):
                value = Decimal(m["value"]) * _UNITS.get(m["unit"], 1)
                return _assertion(relation, country(m["subject"]), format(value, "f"), year=m["year"])

    if not _DENIAL.search(s):
        for pattern in _LOCATIONS:
            if m := re.fullmatch(pattern, s):
                if not re.search(r"\b(?:and|or|from|to|on|today|yesterday)\b|[和或及]|昨天|今天", m["value"]):
                    return _assertion("location", m["subject"], city(m["value"]))
        if _TEMPORAL.search(s) and len(when := list(_WHEN.finditer(numbered))) == 1:
            m = when[0]
            return _time(numbered[:m.start()] + "#" + numbered[m.end():], m[0])
        slots = list(_NUM.finditer(numbered))
        if len(slots) > 1:
            slots = [m for m in slots if not (
                _YEARS.fullmatch(m[0]) and (
                    numbered[m.end():].startswith("年")
                    or re.search(r"\b(?:in|during|for|by) $", numbered[:m.start()])
                )
            )]
        if len(slots) == 1:
            m = slots[0]
            if re.fullmatch(r"(?:(?:the |our )?team has|we have) \d+ members?|(?:我们(?:的)?)?团队(?:共有|有)\d+[个名位]?(?:成员|人)", numbered):
                return _assertion("number", "team.members", m[0])
            topic = numbered[:m.start()] + "#" + numbered[m.end():]
            if len(topic) >= 3:
                if _YEARS.fullmatch(m[0]):
                    if _TEMPORAL.search(s):
                        return _time(topic, m[0])
                    if "#年" in topic or re.search(r"\b(?:in|during|for|by) #", topic):
                        return None
                return _assertion("number", topic, format(Decimal(m[0]).normalize(), "f"))
    return _polarity(s)


def classify(text: str) -> tuple[str, dict | None]:
    s = canonical(text)
    if not s or _QUESTION.search(text.strip()):
        return "insufficient", None
    if _SPECULATIVE.search(s):
        return "speculation", None
    if _OPINION.search(s):
        return "opinion", None
    assertion = extract(s)
    return ("fact", assertion) if assertion or _FACT.search(s) else ("insufficient", None)


def signals(text: str) -> dict:
    """Extract rhetoric, prediction, metric and public-entity signals without changing quoted text."""
    clean = text.strip()
    is_prediction = bool(_PREDICTION.search(clean))
    is_superlative = bool(_SUPERLATIVE.search(clean))
    metrics = []
    for match in _METRIC_RE.finditer(clean):
        raw_num = match.group("num")
        prefix = (match.group("prefix") or "").strip()
        scale = (match.group("scale") or "").strip()
        # Skip plain 4-digit years unless accompanied by a prefix or scale/unit.
        if not prefix and not scale and re.fullmatch(r"(?:19|20)\d{2}", raw_num):
            continue
        token = match.group(0).strip()
        if prefix or scale or len(raw_num.replace(",", "")) >= 2:
            metrics.append(token)
        if len(metrics) >= 6:
            break

    entities: list[str] = []
    seen = set()
    matched_aliases = set()
    lowered = clean.casefold()
    for alias, wiki_title in _KNOWN_ENTITIES:
        if re.search(r"[\u3400-\u9fff]", alias):
            hit = alias in clean
        else:
            hit = bool(re.search(rf"\b{re.escape(alias.casefold())}\b", lowered))
        if hit:
            matched_aliases.add(alias.casefold())
            if wiki_title not in seen:
                seen.add(wiki_title)
                entities.append(wiki_title)
                if len(entities) >= 4:
                    break

    if len(entities) < 4:
        # Fallback: extract salient mid-sentence capitalized proper nouns, stripping stopwords.
        for match in re.finditer(r"(?<![.!?\n]\s)\b([A-Z][A-Za-z0-9\-]{2,}(?:\s+[A-Z][A-Za-z0-9\-]{2,}){0,2})\b", clean):
            words = match.group(1).strip().split()
            while words and words[0].casefold() in _ENTITY_STOP:
                words.pop(0)
            while words and words[-1].casefold() in _ENTITY_STOP:
                words.pop()
            if not words:
                continue
            cand = " ".join(words)
            if cand.casefold() in _ENTITY_STOP or cand.casefold() in matched_aliases:
                continue
            if cand not in seen:
                seen.add(cand)
                entities.append(cand)
                if len(entities) >= 4:
                    break

    return {
        "is_prediction": is_prediction,
        "is_superlative": is_superlative,
        "metrics": metrics,
        "entities": entities,
    }
