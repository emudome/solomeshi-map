"""data/videos.json の説明欄から店舗情報を抽出し、座標を付けて docs/places.json を作る。

- 説明欄の〈今回行ったお店〉ブロックから店名・住所・電話・食べログ等を抽出
- ハッシュタグとタイトルからジャンルを判定
- 住所を国土地理院のジオコーディング API で緯度経度に変換（data/geocode_cache.json にキャッシュ）
- data/overrides.json で店名ごとに値を手動上書きできる（座標・ジャンル・除外など）
"""
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

from schedule import build_schedule

ROOT = Path(__file__).resolve().parent.parent
VIDEOS = ROOT / "data" / "videos.json"
CACHE = ROOT / "data" / "geocode_cache.json"
OVERRIDES = ROOT / "data" / "overrides.json"
UNRESOLVED = ROOT / "data" / "unresolved.json"
OUT = ROOT / "docs" / "places.json"

# 上から順に判定し、最初に当たったものをメインジャンル（ピンの色）にする
GENRES = [
    ("ラーメン", ["ラーメン", "らーめん", "拉麺", "豚骨", "とんこつ", "つけ麺", "まぜそば"]),
    ("焼肉・ホルモン", ["焼肉", "ホルモン", "ステーキ", "ジンギスカン", "もつ鍋", "もつ玉", "トンテキ"]),
    ("寿司・海鮮", ["寿司", "鮨", "すし", "海鮮", "刺身", "魚介", "鮮魚", "カニ", "かに", "牡蠣", "ふぐ", "まぐろ", "マグロ"]),
    ("お好み焼き・粉もの", ["お好み焼", "たこ焼", "たこやき", "焼きそば", "焼そば", "もんじゃ"]),
    ("中華", ["中華", "麻婆", "餃子", "担々麺", "ちゃんぽん", "チャンポン", "皿うどん", "炒飯", "チャーハン", "焼き飯", "焼飯"]),
    ("洋食", ["洋食", "ハンバーグ", "オムライス", "カツレツ", "パスタ", "イタリアン", "フレンチ", "ピザ", "ビストロ"]),
    ("カレー", ["カレー", "カリー"]),
    ("うどん・そば", ["うどん", "蕎麦", "そば"]),
    ("とんかつ・揚げ物", ["とんかつ", "トンカツ", "唐揚げ", "からあげ", "天ぷら", "かつ丼", "カツ丼"]),
    ("焼き鳥", ["焼き鳥", "焼鳥", "やきとり", "とりかわ"]),
    ("定食・食堂", ["定食", "食堂", "弁当", "丼", "チキン南蛮", "おにぎり"]),
    ("居酒屋・飲み", ["居酒屋", "呑み", "飲み", "立ち飲み", "角打ち", "酒場"]),
    ("カフェ・スイーツ・パン", ["カフェ", "喫茶", "スイーツ", "パン", "ベーカリー", "ケーキ", "かき氷", "氷菓", "マリトッツォ", "カステラ"]),
]
OTHER = "その他"

SHOP_MARKER = re.compile(r"^(?:◽️|◽|◻️|◻|■|□|▪️|▪)\s*(.+)$")
SHOP_QUOTED = re.compile(r"^『([^』]+)』$|^【([^】]+)】$")  # 古い書式: 『店名』【店名】だけの行
SEPARATOR = re.compile(r"^(?:ー{4,}|-{4,}|─{4,})")
LEADING_SYMBOLS = re.compile(r"^[^\w【〈『]+")  # 📍🕒 などの絵文字
LABEL = re.compile(r"^【([^】]+)】\s*[:：]?\s*(.*)$")  # 【住所】xxx
PHONE = re.compile(r"^(?:TEL|電話)?\s*[:：]?\s*(0\d{1,4}-\d{1,4}-\d{3,4})$")
ADDRESS = re.compile(r"^(北海道|東京都|大阪府|京都府|\S{2,3}県)\S*[市区町村郡]")
URL = re.compile(r"https?://\S+")
HASHTAG = re.compile(r"#(\S+)")


def load_json(path, default):
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return default


def parse_shops(desc):
    """説明欄から (概要, 店舗のリスト) を返す。

    店名は ■ / ◽️ などの記号で始まる行か『店名』だけの行。
    """
    intro_lines = []
    intro_done = False
    shops = []
    current = None
    for raw in desc.splitlines():
        line = raw.strip()
        if not line:
            continue
        if SEPARATOR.match(line):
            current = None
            intro_done = True
            continue
        m = SHOP_MARKER.match(line) or SHOP_QUOTED.match(line)
        if m:
            name = next(g for g in m.groups() if g)
            current = {"name": name.strip(), "links": []}
            if m.re is SHOP_QUOTED:
                current["quoted"] = True
            shops.append(current)
            intro_done = True
            continue
        if line.startswith("〈"):
            intro_done = True
            continue
        if not intro_done:
            if not line.startswith("#"):
                intro_lines.append(line)
            continue
        if current is None:
            continue

        line = LEADING_SYMBOLS.sub("", line)
        label, value = "", line
        if lm := LABEL.match(line):
            label, value = lm.groups()
        elif lm := re.match(r"^(営業時間|定休日|住所)\s*[:：]\s*(.*)$", line):
            label, value = lm.groups()

        if label == "住所" or (not label and ADDRESS.match(value)):
            current.setdefault("address", value)
        elif label == "営業時間":
            current["hours"] = value
        elif label == "定休日":
            current["holiday"] = value
        elif pm := PHONE.match(value):
            current["phone"] = pm.group(1)
        elif um := URL.match(value):
            url = um.group(0)
            if "tabelog.com" in url:
                current["tabelog"] = url
            elif "youtube.com" not in url and "youtu.be" not in url:
                current["links"].append(url)

    # 『』【】だけの行は見出しのこともあるので、住所等が付いている時だけ店舗とみなす
    shops = [
        s for s in shops
        if not s.pop("quoted", False) or s.get("address") or s.get("phone") or s.get("tabelog")
    ]
    return "\n".join(intro_lines), shops


def classify(*texts):
    """先に渡したテキストほど優先。最初にジャンルが決まったテキストの結果を返す。"""
    for t in texts:
        genres = [g for g, words in GENRES if any(w in t for w in words)]
        if genres:
            return genres
    return [OTHER]


def normalize_address(addr):
    # 建物名・階数（スペース以降）は地理院 API の妨げになるので落とす
    return re.split(r"[ 　]", addr.strip())[0]


def geocode(addr, cache):
    key = normalize_address(addr)
    if key in cache:
        return cache[key]
    url = "https://msearch.gsi.go.jp/address-search/AddressSearch?q=" + urllib.parse.quote(key)
    with urllib.request.urlopen(url, timeout=30) as res:
        results = json.load(res)
    time.sleep(0.3)  # 公共 API なので間隔を空ける
    if results:
        lng, lat = results[0]["geometry"]["coordinates"]
        cache[key] = {"lat": lat, "lng": lng, "matched": results[0]["properties"]["title"]}
    else:
        cache[key] = None
    return cache[key]


def area_of(address, title):
    m = re.match(r"^(?:北海道|東京都|大阪府|京都府|\S{2,3}県)(\S+?市\S+?区|\S+?郡\S+?[町村]|\S+?[市町村])", address or "")
    if m:
        return m.group(1)
    m = re.match(r"【([^】/]+)】", title)
    return m.group(1) if m else ""


def name_key(name):
    # 「仙豚（せんとん）　※予約不可」と「仙豚 (せんとん)」を同じ店と見なすための正規化
    name = re.sub(r"[（(].*?[）)]|※.*", "", name)
    return re.sub(r"\s", "", name)


def tabelog_key(url):
    m = re.search(r"tabelog\.com/(?:\w+/)*?(\d{8})", url or "")
    return m.group(1) if m else None


def same_shop(group, entry):
    t = tabelog_key(entry.get("tabelog"))
    if t and t in group["_tabelog"]:
        return True
    near = abs(group["lat"] - entry["lat"]) < 0.0005 and abs(group["lng"] - entry["lng"]) < 0.0005
    return near and name_key(group["name"])[:2] == name_key(entry["name"])[:2]


def main():
    videos = load_json(VIDEOS, [])
    cache = load_json(CACHE, {})
    overrides = load_json(OVERRIDES, {})

    entries = []  # 動画×店舗
    unresolved = []
    for v in videos:
        intro, shops = parse_shops(v["description"])
        tags = " ".join(HASHTAG.findall(v["description"]))
        for shop in shops:
            ov = overrides.get(shop["name"], {})
            if ov.get("skip"):
                continue
            entry = {
                **shop,
                # 1店舗の動画はタグが正確。まとめ動画のタグは全店舗分が混ざるので後回し
                "genres": (
                    classify(f"{shop['name']} {tags}", v["title"])
                    if len(shops) == 1
                    else classify(shop["name"], v["title"], tags)
                ),
                "precise": len(shops) == 1,
                **{k: val for k, val in ov.items() if k != "skip"},
                "video": {
                    "id": v["id"],
                    "title": v["title"],
                    "published": v["published"][:10],
                    "thumbnail": v["thumbnail"],
                    "summary": intro,
                },
            }
            if "lat" not in entry and entry.get("address"):
                geo = geocode(entry["address"], cache)
                if geo:
                    entry["lat"], entry["lng"] = geo["lat"], geo["lng"]
            if "lat" in entry:
                entries.append(entry)
            else:
                unresolved.append(entry)

    # 同じ店を1つにまとめる。videos.json は新しい順なので店舗情報は最新の動画のものになる
    groups = []
    for e in entries:
        g = next((g for g in groups if same_shop(g, e)), None)
        if g is None:
            g = {k: val for k, val in e.items() if k not in ("video", "genres", "precise")}
            g.update({"_tabelog": set(), "_genres": [], "videos": []})
            groups.append(g)
        if t := tabelog_key(e.get("tabelog")):
            g["_tabelog"].add(t)
        g["_genres"].append((not e["precise"], e["genres"] == [OTHER], e["genres"]))
        if e["video"]["id"] not in {x["id"] for x in g["videos"]}:
            g["videos"].append(e["video"])

    # 店名しか書かれていない古い動画は、別の動画で場所が分かっている同名店に紐付ける
    still_unresolved = []
    for e in unresolved:
        k = name_key(e["name"])
        g = next(
            (g for g in groups
             if len(k) >= 3 and len(name_key(g["name"])) >= 3
             and (k in name_key(g["name"]) or name_key(g["name"]) in k)),
            None,
        )
        if g is None:
            still_unresolved.append({
                "videoId": e["video"]["id"],
                "title": e["video"]["title"],
                **{key: val for key, val in e.items() if key not in ("video", "genres", "precise")},
            })
        elif e["video"]["id"] not in {x["id"] for x in g["videos"]}:
            g["videos"].append(e["video"])
    unresolved = still_unresolved

    places = []
    for g in groups:
        g["videos"].sort(key=lambda x: x["published"], reverse=True)
        # 1店舗の動画で判定したジャンルを優先し、「その他」は最後の手段
        genres = sorted(g.pop("_genres"), key=lambda x: x[:2])[0][2]
        g.pop("_tabelog")
        g["genres"] = genres
        g["area"] = area_of(g.get("address"), g["videos"][0]["title"])
        g["schedule"] = build_schedule(g.get("hours"), g.get("holiday"))
        places.append(g)

    CACHE.write_text(json.dumps(cache, ensure_ascii=False, indent=1), encoding="utf-8")
    UNRESOLVED.write_text(json.dumps(unresolved, ensure_ascii=False, indent=1), encoding="utf-8")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(places, ensure_ascii=False, indent=1), encoding="utf-8")

    print(f"マップに載せる店舗: {len(places)} 件（動画×店舗 {len(entries)} 件）", file=sys.stderr)
    if unresolved:
        print(f"座標が取れなかった店舗: {len(unresolved)} 件 → {UNRESOLVED.relative_to(ROOT)}", file=sys.stderr)


if __name__ == "__main__":
    main()
