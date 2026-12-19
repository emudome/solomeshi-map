# ソロめしマップ

YouTube「ソロめしTV」で紹介されたお店を地図で見られる静的サイト（非公式）。

## 仕組み

1. `scripts/fetch_videos.py` — 動画一覧を取得して `data/videos.json` に保存
   - 環境変数 `YOUTUBE_API_KEY` があれば YouTube Data API で全件、無ければ RSS で最新15件
2. `scripts/build_places.py` — 説明欄の〈今回行ったお店〉から店舗情報を抽出し、
   国土地理院 API で住所を座標に変換して `docs/places.json` を出力
3. `docs/` — Google Maps の地図ページ（GitHub Pages で公開）

## ローカルで動かす

```sh
YOUTUBE_API_KEY=xxxx python scripts/fetch_videos.py   # キー無しでも可（最新15件）
python scripts/build_places.py
python -m http.server 8000 -d docs                     # http://localhost:8000
```

## Google Maps の設定

`docs/config.js` の `googleMapsApiKey` に Maps JavaScript API のキーを入れる。
キーはブラウザに公開されるので、Cloud Console で HTTP リファラー制限
（公開先の URL と `http://localhost:*/*`）をかけておくこと。

## 手動補正

抽出・座標変換がうまくいかない店は `data/unresolved.json` に出力される。
`data/overrides.json` に店名をキーにして値を上書きできる。

```json
{
  "店名": { "lat": 33.88, "lng": 130.88 },
  "別の店名": { "genres": ["ラーメン"] },
  "載せたくない店名": { "skip": true }
}
```

## 公開と自動更新

公開先: https://emudome.github.io/solomeshi-map/

`.github/workflows/update.yml` が以下を行う。

- 毎週金曜 21:00 JST に動画を取得して `places.json` を更新・コミットし、GitHub Pages にデプロイ
- `main` への push 時はデプロイのみ
- 手動で更新したいときは Actions タブから `update-map` を Run workflow

設定:

- Settings → Pages → Source を「GitHub Actions」にする
- Settings → Secrets and variables → Actions に `YOUTUBE_API_KEY` を登録
