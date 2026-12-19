"""説明欄の営業時間・定休日の文字列を、曜日ごとの営業時間帯に変換する。"""
import re
import unicodedata

DOW = "日月火水木金土"  # JavaScript の Date.getDay() と同じ並び（0 = 日曜）
TOKEN = re.compile(
    r"(?P<range>(\d{1,2}):(\d{2})\s*[~〜\-]\s*翌?(\d{1,2}):(\d{2}))"
    r"|(?P<dayrange>([日月火水木金土])(?:曜日?)?\s*[~〜\-]\s*([日月火水木金土])(?:曜日?)?)"
    r"|(?<!曜)(?P<day>[日月火水木金土])(?=曜|[日月火水木金土祝・、,.\s\d]|$)"
)
NTH = re.compile(r"第([\d一二三四五,、・]+)([日月火水木金土])(?:曜日?)?")
KANJI_NUM = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5}


def _days(a, b):
    i, j = DOW.index(a), DOW.index(b)
    return [(i + k) % 7 for k in range((j - i) % 7 + 1)]


def parse_hours(text):
    """営業時間の文字列から曜日ごとの営業時間帯（分）を返す。解釈できなければ None。"""
    t = unicodedata.normalize("NFKC", text)  # 全角数字・コロン・チルダを半角に
    t = t.replace("～", "~").replace("毎日", "").replace("平日", "月~金")
    if "24時間" in t:
        return [[[0, 24 * 60]] for _ in range(7)]
    default, per_day = [], {}
    cur, collecting = None, False
    for m in TOKEN.finditer(t):
        if m.group("range"):
            h1, m1, h2, m2 = (int(x) for x in m.group(2, 3, 4, 5))
            s, e = h1 * 60 + m1, h2 * 60 + m2
            if e <= s:
                e += 24 * 60  # 日付をまたぐ営業
            collecting = False
            if cur is None:
                default.append([s, e])
            else:
                for d in cur:
                    per_day.setdefault(d, []).append([s, e])
        else:
            if not collecting:
                cur, collecting = set(), True
            if m.group("dayrange"):
                cur.update(_days(m.group(7), m.group(8)))
            else:
                cur.add(DOW.index(m.group("day")))
    if not default and not per_day:
        return None
    week = [per_day.get(d, default)[:] for d in range(7)]
    # 「※水曜日は昼営業のみ」
    for m in re.finditer(r"([日月火水木金土])曜日?は昼(?:営業)?のみ", t):
        d = DOW.index(m.group(1))
        week[d] = week[d][:1]
    return week


def parse_holiday(text):
    """定休日の文字列から (毎週休みの曜日, 第n週の休み [[曜日, [n, ...]], ...], 不定休か) を返す。"""
    t = unicodedata.normalize("NFKC", text or "")
    t = re.sub(r"\(.*?\)|※.*", "", t)
    t = re.sub(r"祝日|祝|毎日|営業日|休日", "", t)
    nth = []
    for m in NTH.finditer(t):
        ns = [KANJI_NUM.get(c) or int(c) for c in re.findall(r"[\d一二三四五]", m.group(1))]
        nth.append([DOW.index(m.group(2)), ns])
    t = NTH.sub("", t)
    weekly = sorted({DOW.index(c) for c in re.findall(r"(?<!曜)([日月火水木金土])(?=曜|[・、,./\s]|$)", t)})
    return weekly, nth, "不定休" in t


def build_schedule(hours, holiday):
    week = parse_hours(hours) if hours else None
    if week is None:
        return None
    weekly, nth, irregular = parse_holiday(holiday)
    for d in weekly:
        week[d] = []
    sched = {"week": week}
    if nth:
        sched["nth"] = nth
    if irregular:
        sched["irregular"] = True
    return sched
