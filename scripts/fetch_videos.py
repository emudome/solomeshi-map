"""ソロめしTV の動画一覧を取得して data/videos.json に保存する。

環境変数 YOUTUBE_API_KEY があれば YouTube Data API で、無ければ RSS フィード（最新15件のみ）で取得する。

API では新しい順に取得し、取得済みの動画が出てきたページで打ち切る（差分取得）。
過去の動画の説明文の修正も取り込みたい時は --full（または環境変数 FULL_REFRESH=1）で全件取得する。
"""
import json
import os
import sys
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

CHANNEL_ID = "UC-Cwu5UTRn6bFvaC0GK0hTA"
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "videos.json"


def get_json(url):
    with urllib.request.urlopen(url, timeout=30) as res:
        return json.load(res)


def fetch_via_api(key, known_ids, full):
    # チャンネルのアップロード再生リスト ID は "UC" を "UU" に置き換えたもの
    playlist_id = "UU" + CHANNEL_ID[2:]
    videos = []
    page_token = ""
    while True:
        params = {
            "part": "snippet",
            "playlistId": playlist_id,
            "maxResults": 50,
            "key": key,
        }
        if page_token:
            params["pageToken"] = page_token
        data = get_json(
            "https://www.googleapis.com/youtube/v3/playlistItems?"
            + urllib.parse.urlencode(params)
        )
        for item in data["items"]:
            s = item["snippet"]
            thumbs = s.get("thumbnails", {})
            thumb = (thumbs.get("medium") or thumbs.get("default") or {}).get("url", "")
            videos.append({
                "id": s["resourceId"]["videoId"],
                "title": s["title"],
                "published": s["publishedAt"],
                "description": s["description"],
                "thumbnail": thumb,
            })
        page_token = data.get("nextPageToken")
        print(f"  {len(videos)} 件取得", file=sys.stderr)
        if not page_token:
            return videos
        if not full and any(v["id"] in known_ids for v in videos):
            return videos


def fetch_via_rss():
    ns = {
        "a": "http://www.w3.org/2005/Atom",
        "m": "http://search.yahoo.com/mrss/",
        "y": "http://www.youtube.com/xml/schemas/2015",
    }
    url = f"https://www.youtube.com/feeds/videos.xml?channel_id={CHANNEL_ID}"
    with urllib.request.urlopen(url, timeout=30) as res:
        root = ET.parse(res).getroot()
    videos = []
    for e in root.findall("a:entry", ns):
        vid = e.find("y:videoId", ns).text
        videos.append({
            "id": vid,
            "title": e.find("a:title", ns).text,
            "published": e.find("a:published", ns).text,
            "description": e.find("m:group/m:description", ns).text or "",
            "thumbnail": f"https://i.ytimg.com/vi/{vid}/mqdefault.jpg",
        })
    return videos


def main():
    key = os.environ.get("YOUTUBE_API_KEY")
    full = "--full" in sys.argv or os.environ.get("FULL_REFRESH") == "1"

    existing = {}
    if OUT.exists():
        existing = {v["id"]: v for v in json.loads(OUT.read_text(encoding="utf-8"))}

    if key:
        print(f"YouTube Data API で{'全件' if full else '差分'}取得します", file=sys.stderr)
        videos = fetch_via_api(key, existing.keys(), full)
    else:
        print("YOUTUBE_API_KEY が無いため RSS（最新15件）で取得します", file=sys.stderr)
        videos = fetch_via_rss()

    new = [v for v in videos if v["id"] not in existing]
    print(f"新しい動画: {len(new)} 件", file=sys.stderr)
    for v in new:
        print(f"  {v['published'][:10]} {v['title']}", file=sys.stderr)

    # 既存データとマージ（取得していない過去分は残す）
    for v in videos:
        existing[v["id"]] = v
    merged = sorted(existing.values(), key=lambda v: v["published"], reverse=True)

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(merged, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(merged)} 件を {OUT.relative_to(ROOT)} に保存しました", file=sys.stderr)


if __name__ == "__main__":
    main()
