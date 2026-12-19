const GENRE_COLORS = {
  "ラーメン": "#e03131",
  "焼肉・ホルモン": "#862e9c",
  "寿司・海鮮": "#1971c2",
  "お好み焼き・粉もの": "#66a80f",
  "中華": "#f08c00",
  "洋食": "#2f9e44",
  "うどん・そば": "#a87e3b",
  "カレー": "#e8b500",
  "とんかつ・揚げ物": "#d9480f",
  "焼き鳥": "#c2255c",
  "定食・食堂": "#0c8599",
  "居酒屋・飲み": "#5c7cfa",
  "カフェ・スイーツ・パン": "#f783ac",
  "その他": "#868e96",
};

const esc = (s) =>
  String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const color = (p) => GENRE_COLORS[p.genres[0]] || GENRE_COLORS["その他"];

const config = window.SOLOMESHI_CONFIG || {};
const state = { places: [], selected: new Set(), query: "", area: "", openOnly: false };
const ytUrl = (v) => `https://www.youtube.com/watch?v=${v.id}`;
const gmapUrl = (p) =>
  `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(`${p.name} ${p.address || ""}`)}`;

// 営業中かどうか。営業時間が解釈できなかった店は null
function isOpen(p) {
  const s = p.schedule;
  if (!s) return null;
  const nthClosed = (t) =>
    (s.nth || []).some(([d, ns]) => d === t.getUTCDay() && ns.includes(Math.ceil(t.getUTCDate() / 7)));
  const openAt = (t, min) => !nthClosed(t) && s.week[t.getUTCDay()].some(([a, b]) => a <= min && min < b);
  // 日本時間（夏時間なし）を UTC のメソッドで扱う
  const now = new Date(Date.now() + 9 * 3600e3);
  const min = now.getUTCHours() * 60 + now.getUTCMinutes();
  // 前日の深夜営業（例: 21:00~25:30）も見る
  return openAt(now, min) || openAt(new Date(now - 864e5), min + 24 * 60);
}

function openBadge(p) {
  const open = isOpen(p);
  if (open === null) return "";
  return open ? `<span class="badge open">営業中</span>` : `<span class="badge closed">営業時間外</span>`;
}

let map;
let infoWindow;

function loadGoogleMaps() {
  return new Promise((resolve, reject) => {
    if (!config.googleMapsApiKey) {
      reject(new Error("docs/config.js に googleMapsApiKey が設定されていません。"));
      return;
    }
    window.__onGoogleMapsLoaded = resolve;
    const params = new URLSearchParams({
      key: config.googleMapsApiKey,
      v: "weekly",
      language: "ja",
      region: "JP",
      libraries: "marker",
      loading: "async",
      callback: "__onGoogleMapsLoaded",
    });
    const script = document.createElement("script");
    script.src = `https://maps.googleapis.com/maps/api/js?${params}`;
    script.async = true;
    script.onerror = () => reject(new Error("Google Maps の読み込みに失敗しました。"));
    document.head.append(script);
  });
}

function openInfo(p) {
  infoWindow.setContent(popupHtml(p));
  infoWindow.open({ anchor: p.marker, map });
  document.querySelectorAll("#list li.active").forEach((li) => li.classList.remove("active"));
  if (p.li) {
    p.li.classList.add("active");
    p.li.scrollIntoView({ block: "nearest" });
  }
}

function popupHtml(p) {
  const latest = p.videos[0];
  const tags = p.genres
    .map((g) => `<span class="tag" style="background:${GENRE_COLORS[g]}">${esc(g)}</span>`)
    .join("");
  const rows = [
    ["住所", p.address],
    ["電話", p.phone],
    ["営業", p.hours],
    ["定休", p.holiday],
    ["", p.schedule ? "※営業状況は動画公開時点の情報からの推定です" : ""],
  ]
    .filter(([, v]) => v)
    .map(([k, v]) => `<dt>${k}</dt><dd>${esc(v)}</dd>`)
    .join("");
  const links = [
    `<a class="yt" href="${ytUrl(latest)}" target="_blank" rel="noopener">▶ 動画を見る</a>`,
    `<a class="gmap" href="${gmapUrl(p)}" target="_blank" rel="noopener">Googleマップで開く</a>`,
    p.tabelog && `<a href="${esc(p.tabelog)}" target="_blank" rel="noopener">食べログ</a>`,
    ...(p.links || []).map((u) => {
      const label = u.includes("instagram.com") ? "Instagram" : "公式サイト";
      return `<a href="${esc(u)}" target="_blank" rel="noopener">${label}</a>`;
    }),
  ]
    .filter(Boolean)
    .join("");
  const others = p.videos.length > 1
    ? `<div class="others"><div class="others-h">この店が登場する動画（${p.videos.length}本）</div>${p.videos
        .map((v) => `<a href="${ytUrl(v)}" target="_blank" rel="noopener">${esc(v.published)} ${esc(v.title)}</a>`)
        .join("")}</div>`
    : "";
  return `<div class="pop">
    <a href="${ytUrl(latest)}" target="_blank" rel="noopener"><img src="${esc(latest.thumbnail)}" alt=""></a>
    <h3>${esc(p.name)}</h3>
    <div class="meta">${esc(p.area)} ・ ${esc(latest.published)} 公開</div>
    <div class="tags">${openBadge(p)}${tags}</div>
    <div class="vtitle">${esc(latest.title)}</div>
    ${latest.summary ? `<div class="summary">${esc(latest.summary)}</div>` : ""}
    <dl>${rows}</dl>
    <div class="links">${links}</div>
    ${others}
  </div>`;
}

// ignoreGenre: ジャンル以外の条件だけで判定する（ジャンルごとの件数表示用）
function matches(p, ignoreGenre = false) {
  if (!ignoreGenre && state.selected.size && !p.genres.some((g) => state.selected.has(g))) return false;
  if (state.area && p.area !== state.area) return false;
  if (state.openOnly && isOpen(p) !== true) return false;
  if (state.query) {
    const hay = [p.name, p.area, p.address, ...p.genres, ...p.videos.flatMap((v) => [v.title, v.summary])]
      .join(" ")
      .toLowerCase();
    if (!hay.includes(state.query)) return false;
  }
  return true;
}

function renderChips() {
  // 件数は地域・検索・営業中の絞り込みを反映する。0件のジャンルもボタンの位置がずれないよう薄く残す
  const exists = new Set(state.places.flatMap((p) => p.genres));
  const counts = {};
  state.places
    .filter((p) => matches(p, true))
    .forEach((p) => p.genres.forEach((g) => (counts[g] = (counts[g] || 0) + 1)));
  const el = document.getElementById("genres");
  el.innerHTML = Object.keys(GENRE_COLORS)
    .filter((g) => exists.has(g))
    .map((g) => {
      const cls = ["chip", state.selected.has(g) && "on", !counts[g] && "empty"].filter(Boolean).join(" ");
      return `<button class="${cls}" data-genre="${esc(g)}">
        <span class="dot" style="background:${GENRE_COLORS[g]}"></span>${esc(g)}<span class="n">${counts[g] || 0}</span>
      </button>`;
    })
    .join("");
}

function render() {
  const list = document.getElementById("list");
  const scrollTop = list.scrollTop;
  list.innerHTML = "";
  const visible = [];
  state.places.forEach((p) => {
    const show = matches(p);
    if (show) visible.push(p);
    if (p.marker) p.marker.map = show ? map : null;
  });
  visible.forEach((p) => {
    const li = document.createElement("li");
    const n = p.videos.length > 1 ? ` ・ 動画${p.videos.length}本` : "";
    li.innerHTML = `<img src="${esc(p.videos[0].thumbnail)}" alt="" loading="lazy">
      <div>
        <div class="name">${esc(p.name)}</div>
        <div class="meta">${esc(p.genres.join(" / "))}</div>
        <div class="meta">${esc(p.area)} ・ ${esc(p.videos[0].published)}${n}</div>
        ${openBadge(p)}
      </div>`;
    li.addEventListener("click", () => {
      if (!map) return void window.open(gmapUrl(p), "_blank", "noopener");
      map.panTo({ lat: p.lat, lng: p.lng });
      if (map.getZoom() < 15) map.setZoom(15);
      openInfo(p);
    });
    p.li = li;
    list.appendChild(li);
  });
  list.scrollTop = scrollTop;
  document.getElementById("count").textContent = visible.length;
  renderChips();
}

document.getElementById("genres").addEventListener("click", (e) => {
  const chip = e.target.closest(".chip");
  if (!chip) return;
  const g = chip.dataset.genre;
  state.selected.has(g) ? state.selected.delete(g) : state.selected.add(g);
  render();
});

document.getElementById("area").addEventListener("change", (e) => {
  state.area = e.target.value;
  render();
  fitToVisible();
});

document.getElementById("open-now").addEventListener("change", (e) => {
  state.openOnly = e.target.checked;
  render();
});

// 営業中の表示を最新に保つ
setInterval(render, 60 * 1000);

document.getElementById("search").addEventListener("input", (e) => {
  state.query = e.target.value.trim().toLowerCase();
  render();
});

// 表示中のピンが収まるように地図を合わせる
function fitToVisible() {
  if (!map) return;
  const visible = state.places.filter(matches);
  if (!visible.length) return;
  const bounds = new google.maps.LatLngBounds();
  visible.forEach((p) => bounds.extend({ lat: p.lat, lng: p.lng }));
  map.fitBounds(bounds, 40);
  // ピンが1件だけ・近接している時に寄りすぎないようにする
  google.maps.event.addListenerOnce(map, "idle", () => {
    if (map.getZoom() > 16) map.setZoom(16);
  });
}

function initMap() {
  map = new google.maps.Map(document.getElementById("map"), {
    center: { lat: 33.87, lng: 130.85 },
    zoom: 12,
    mapId: config.mapId || "DEMO_MAP_ID",
    gestureHandling: "greedy",
    clickableIcons: false,
    mapTypeControl: false,
    streetViewControl: false,
  });
  infoWindow = new google.maps.InfoWindow({ maxWidth: 320 });
  map.addListener("click", () => infoWindow.close());

  const bounds = new google.maps.LatLngBounds();
  state.places.forEach((p) => {
    const pin = document.createElement("div");
    pin.className = "pin";
    pin.style.background = color(p);
    p.marker = new google.maps.marker.AdvancedMarkerElement({
      position: { lat: p.lat, lng: p.lng },
      content: pin,
      title: p.name,
      gmpClickable: true,
    });
    p.marker.addListener("click", () => openInfo(p));
    bounds.extend(p.marker.position);
  });
  if (state.places.length) map.fitBounds(bounds, 30);
}

async function main() {
  const places = await fetch("places.json").then((r) => r.json());
  // 新しい動画の店から順に並べる
  places.sort((a, b) => b.videos[0].published.localeCompare(a.videos[0].published));
  state.places = places;

  const areas = {};
  places.forEach((p) => p.area && (areas[p.area] = (areas[p.area] || 0) + 1));
  document.getElementById("area").innerHTML =
    `<option value="">すべての地域</option>` +
    Object.entries(areas)
      .sort((a, b) => b[1] - a[1])
      .map(([a, n]) => `<option value="${esc(a)}">${esc(a)}（${n}）</option>`)
      .join("");
  render();

  // 地図が読めなくてもリストと「Googleマップで開く」は使えるようにする
  try {
    await loadGoogleMaps();
    initMap();
    render();
  } catch (e) {
    document.getElementById("map").innerHTML = `<div class="map-error">${esc(e.message)}</div>`;
  }
}

main();
