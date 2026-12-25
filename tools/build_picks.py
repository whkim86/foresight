"""쇼츠에 나온 종목을 가입 없이 볼 수 있는 공개 페이지(s/<종목>/) + 목록(s/) + sitemap.xml 을 만든다.

python tools/build_picks.py            # 최신 쇼츠 데이터로 다시 만듦
- 데이터: 각 쇼츠 폴더의 data/*.json (업비트·나스닥·코스피 TOP5, 코스피·코스닥 지수, 집중 쇼츠 6종목)
- 빗썸은 넣지 않음 (빗썸 쇼츠에는 홈페이지 안내를 하지 않기로 함)
- 페이지는 종목마다 하나(s/NEO/)이고 새 데이터가 오면 덮어씀 → 쇼츠·검색에서 같은 주소로 들어옴
- 회원 화면의 52개 모델 차트·전체 순위는 공개하지 않음: 요약(판정·모델 수·중앙값과 25~75% 범위)만
- 적중률 숫자는 넣지 않음 (회원 화면에도 노출 금지 방침)
"""
import ast
import datetime as dt
import html
import json
import re
import sys
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[2]          # 클로드폴더
SITE_DIR = Path(__file__).resolve().parents[1]      # foresight
OUT = SITE_DIR / "s"
SITE = "https://www.ai-sinhodeung.co.kr"
VER = "20261121a"   # 페이지가 쓰는 style.css·app.js 캐시 버전 (11/21: app.js 가 종목·들어온 곳을 받도록 바뀌어 올림)
KST = dt.timezone(dt.timedelta(hours=9))

# 시장 → 화면 이름·대시보드 주소·가격 단위
MK = {
    "upbit": dict(label="코인 · 업비트", dash="m=coin&ex=upbit", unit="원", kind="코인"),
    "nasdaq": dict(label="미국 주식", dash="m=nasdaq", unit="달러", kind="종목"),
    "kospi": dict(label="코스피200", dash="m=kospi", unit="원", kind="종목"),
    "index": dict(label="코스피 지수", dash="m=kospi", unit="", kind="지수"),
}
FOCUS_MK = {"coin": "upbit", "us": "nasdaq", "kr": "kospi", "stock": "kospi", "index": "nasdaq"}  # 11/20 stock·index 빠져 '코인' 으로 나오던 것 고침
INDEX_SLUG = {"코스피": ("KOSPI", "코스피"), "코스닥": ("KOSDAQ", "코스닥")}
DISALLOW = ["admin.html", "analytics.html", "accuracy.html", "models.html", "patterns.html", "views.html", "ai.html",
            "mypage.html", "write.html", "dashboard.html", "boards/"]


def esc(s):
    return html.escape(str(s), quote=True)


def lit(v):
    """쇼츠 데이터의 chart 는 가끔 파이썬 표기 문자열로 저장돼 있음"""
    if isinstance(v, str):
        try:
            return ast.literal_eval(v)
        except (ValueError, SyntaxError):
            return None
    return v


def latest(folder, pattern="*.json"):
    files = sorted((ROOT / folder / "data").glob(pattern), key=lambda p: p.stem[-10:])
    return files[-1] if files else None


def parse_votes(text, verdict=None):
    """'52개 모델: 상승 (52개 중 44개)' / '52개 중 47개 상승' / '52개 모델 중 상승 38 · 하락 10' → (판정, 설명)"""
    text = text or ""
    # 2026-12-25: 판정값이 따로 있으면 그대로 씀 ('52개 중 14개 상승' + 혼돈 이 '상승'으로 나오던 오류 수정)
    v = verdict if verdict in ("상승", "하락", "혼돈") else next((w for w in ("상승", "하락", "혼돈") if w in text), "혼돈")
    m = re.search(r"(\d+)개 중 (\d+)개(?: (상승|하락))?", text)
    if m:
        return v, f"{m.group(1)}개 모델 중 {m.group(2)}개가 {m.group(3) or v}"
    m = re.search(r"(\d+)개 모델 중 상승 (\d+) · 하락 (\d+)", text)
    if m:
        return v, f"{m.group(1)}개 모델 중 상승 {m.group(2)} · 하락 {m.group(3)}"
    m = re.search(r"(\d+)개 모델", text)
    return v, (f"{m.group(1)}개 모델 의견이 갈렸어요" if m else "모델 의견이 갈렸어요")


def collect():
    picks = {}

    def add(p):
        old = picks.get(p["slug"])
        # 같은 종목이 여러 쇼츠에 나오면 더 최신 날짜, 같은 날이면 집중 쇼츠(설명이 더 많음)를 씀
        if old and (old["date"], old.get("rich", 0)) > (p["date"], p.get("rich", 0)):
            return
        picks[p["slug"]] = p

    for market, folder in (("upbit", "upbit_shorts"), ("nasdaq", "nasdaq_shorts"), ("kospi", "kospi_shorts")):
        f = latest(folder)
        if not f:
            continue
        d = json.loads(f.read_text(encoding="utf-8"))
        for t in d.get("top5", []):
            sym = t.get("name") or t.get("ticker")
            ko = t.get("name_ko") or ""
            if market == "nasdaq":
                verdict, votes = parse_votes(t.get("d1_votes"), t.get("d1_verdict"))
            else:
                verdict, votes = parse_votes(t.get("cross"))
            add(dict(slug=sym, sym=sym, ko=ko if ko != sym else "", market=market, date=d["date"], verdict=verdict,
                     votes=votes, chart=lit(t.get("chart")), reason=t.get("reason") or "", rank=t.get("rank"),
                     today=True))
        if market == "kospi":
            idx = d.get("market") if isinstance(d.get("market"), list) else []   # 코스피·코스닥 지수 요약
            for x in idx:
                if x.get("name") not in INDEX_SLUG:
                    continue
                slug, ko = INDEX_SLUG[x["name"]]
                verdict, votes = parse_votes(x.get("detail"), x.get("d1"))
                add(dict(slug=slug, sym=slug, ko=ko, market="index", date=d["date"], verdict=verdict, votes=votes,
                         chart=lit(x.get("chart")), reason="", today=True))

    seen = {}
    for f in sorted((ROOT / "focus_shorts" / "data").glob("*.json"), key=lambda p: p.stem[-10:]):
        d = json.loads(f.read_text(encoding="utf-8"))
        seen[d["key"]] = d
    newest = max((d["date"] for d in seen.values()), default="")
    for key, d in seen.items():
        market = FOCUS_MK.get(d.get("kind"), "upbit")
        models = d.get("models") or 0
        verdict = d.get("verdict") or "혼돈"
        votes = f"{models}개 모델 중 상승 {d.get('up', 0)} · 하락 {d.get('dn', 0)}"
        extra = d.get("pattern") or ""
        add(dict(slug=key, sym=d.get("en") or key, ko=d.get("name") or "", market=market, date=d["date"], verdict=verdict,
                 votes=votes, chart=lit(d.get("chart")), reason=extra, rich=1,
                 today=d["date"] >= (dt.date.fromisoformat(newest) - dt.timedelta(days=1)).isoformat() if newest else False))
    return [p for p in picks.values() if p.get("chart") and p["chart"].get("hist") and p["chart"].get("fc")]


# ---------- 차트 (SVG, 외부 라이브러리 없이) ----------

def fmt_price(x, unit):
    if x >= 1000:
        s = f"{x:,.0f}"
    elif x >= 10:
        s = f"{x:,.2f}".rstrip("0").rstrip(".")
    else:
        s = f"{x:.4g}"
    return s + ({"원": "원", "달러": "$"}.get(unit, ""))


def chart_svg(p):
    c = p["chart"]
    hist, fc = c["hist"][-8:], c["fc"]   # 최근 8일만: 휴대폰에서 예측 구간이 넓게 보이게
    hd = c.get("hd") or []
    d0 = str(hd[-len(hist)])[:5] if len(hd) >= len(hist) else c.get("d0", "")
    W, H, L, R, T, B = 520, 300, 10, 14, 30, 34
    vals = hist + [v for q in fc for v in q]
    lo, hi = min(vals), max(vals)
    pad = (hi - lo) * 0.08 or hi * 0.02 or 1
    lo, hi = lo - pad, hi + pad
    n = len(hist) + len(fc)
    X = lambda i: L + (W - L - R) * i / (n - 1)
    Y = lambda v: T + (H - T - B) * (1 - (v - lo) / (hi - lo))
    col = {"상승": "#E5383B", "하락": "#2463EB"}.get(p["verdict"], "#C99700")
    i0 = len(hist) - 1
    base = hist[-1]
    band_top = [(X(i0), Y(base))] + [(X(i0 + 1 + k), Y(q[2])) for k, q in enumerate(fc)]
    band_bot = [(X(i0 + 1 + k), Y(q[0])) for k, q in enumerate(fc)][::-1] + [(X(i0), Y(base))]
    pts = lambda arr: " ".join(f"{x:.1f},{y:.1f}" for x, y in arr)
    hist_line = pts([(X(i), Y(v)) for i, v in enumerate(hist)])
    med_line = pts([(X(i0), Y(base))] + [(X(i0 + 1 + k), Y(q[1])) for k, q in enumerate(fc)])
    ex, ey = X(n - 1), Y(fc[-1][1])
    chg = fc[-1][1] / base - 1
    return f"""<svg viewBox="0 0 {W} {H}" role="img" aria-label="최근 {len(hist)}일 종가와 앞으로 {len(fc)}일 예측 범위" class="pk-chart">
  <line x1="{X(i0):.1f}" y1="{T}" x2="{X(i0):.1f}" y2="{H - B}" stroke="#C5CAD6" stroke-dasharray="4 4"/>
  <polygon points="{pts(band_top + band_bot)}" fill="{col}" fill-opacity=".14"/>
  <polyline points="{hist_line}" fill="none" stroke="#12182B" stroke-width="2.4" stroke-linejoin="round"/>
  <polyline points="{med_line}" fill="none" stroke="{col}" stroke-width="3" stroke-linejoin="round"/>
  <circle cx="{X(i0):.1f}" cy="{Y(base):.1f}" r="4.5" fill="#12182B"/>
  <circle cx="{ex:.1f}" cy="{ey:.1f}" r="6" fill="#fff" stroke="{col}" stroke-width="3"/>
  <text x="{W - R}" y="{20}" text-anchor="end" font-size="18" font-weight="700" fill="{col}">6일 뒤 {chg * 100:+.1f}%</text>
  <text x="{L}" y="{H - 10}" font-size="15" fill="#8A93A6">{esc(d0)}</text>
  <text x="{X(i0):.1f}" y="{H - 10}" font-size="15" fill="#12182B" text-anchor="middle" font-weight="600">{esc(c.get('dl', ''))} 기준</text>
  <text x="{W - R}" y="{H - 10}" font-size="15" fill="#8A93A6" text-anchor="end">{esc(c.get('de', ''))}</text>
</svg>""", chg, col


# ---------- 페이지 ----------

HEAD = """<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<meta name="description" content="{desc}">
<link rel="canonical" href="{url}">
<meta property="og:type" content="article">
<meta property="og:site_name" content="AI 신호등">
<meta property="og:title" content="{title}">
<meta property="og:description" content="{desc}">
<meta property="og:url" content="{url}">
<meta property="og:image" content="{site}/assets/og-image.png">
<meta property="og:locale" content="ko_KR">
<meta name="twitter:card" content="summary_large_image">
<link rel="icon" href="{up}assets/favicon.svg" type="image/svg+xml">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=IBM+Plex+Sans+KR:wght@400;500;600;700&display=swap" rel="stylesheet">
<link rel="stylesheet" href="{up}assets/style.css?v={ver}">
<style>
.pk {{ max-width: 760px; margin: 0 auto; padding: 28px 16px 56px; display: flex; flex-direction: column; gap: 18px; }}
.pk-hero {{ color: #fff; display: flex; flex-direction: column; gap: 8px; }}
.pk-hero small {{ color: #B7BFD0; font-size: 13px; }}
.pk-hero h1 {{ margin: 0; font-size: clamp(26px, 6vw, 36px); line-height: 1.25; }}
.pk-verdict {{ display: flex; align-items: center; gap: 14px; }}
.pk-verdict b {{ font-size: 28px; }}
.pk-verdict span {{ color: var(--sub); font-size: 14.5px; }}
.pk-chart {{ width: 100%; height: auto; display: block; }}
.pk-legend {{ display: flex; flex-wrap: wrap; gap: 6px 14px; font-size: 12.5px; color: var(--muted); }}
.pk-legend i {{ display: inline-block; width: 14px; height: 3px; border-radius: 2px; vertical-align: middle; margin-right: 5px; }}
.pk-cta {{ display: flex; flex-direction: column; gap: 10px; text-align: center; }}
.pk-cta .btn {{ width: 100%; }}
.pk-cta p {{ margin: 0; font-size: 13px; color: var(--muted); }}
.pk-list {{ display: grid; gap: 10px; grid-template-columns: repeat(auto-fill, minmax(220px, 1fr)); }}
.pk-item {{ display: flex; justify-content: space-between; align-items: center; gap: 8px; padding: 14px 16px; text-decoration: none; color: var(--ink); }}
.pk-item small {{ display: block; color: var(--muted); font-size: 12px; margin-top: 2px; }}
.pk-note {{ font-size: 12px; color: var(--faint); line-height: 1.6; text-align: center; }}
.v-up {{ color: var(--up); }} .v-mx {{ color: var(--mx-ink); }} .v-dn {{ color: var(--dn); }}
.ca {{ display: none; flex-direction: column; gap: 14px; }}
.ca.open {{ display: flex; }}
.ca img {{ width: 100%; height: auto; border-radius: 10px; border: 1px solid #E6E9F0; display: block; }}
.ca-pat {{ background: #F4F6FA; border-radius: 10px; padding: 12px 14px; font-size: 14px; color: var(--sub); line-height: 1.6; }}
.ca-pat b {{ color: var(--ink); font-size: 16px; }}
.ca-lv {{ display: grid; gap: 6px; }}
.ca-lv div {{ display: grid; grid-template-columns: 1fr auto; gap: 2px 10px; padding: 10px 12px; border-radius: 10px; border-left: 4px solid; background: #FAFBFD; }}
.ca-lv b {{ font-size: 14.5px; }} .ca-lv span {{ font-weight: 700; font-variant-numeric: tabular-nums; }}
.ca-lv small {{ grid-column: 1 / -1; color: var(--muted); font-size: 12.5px; }}
.ca-lv .goal {{ border-color: #1E9E6A; }} .ca-lv .goal b, .ca-lv .goal span {{ color: #1E9E6A; }}
.ca-lv .watch {{ border-color: #7C4DFF; }} .ca-lv .watch b, .ca-lv .watch span {{ color: #7C4DFF; }}
.ca-lv .risk {{ border-color: #E5484D; }} .ca-lv .risk b, .ca-lv .risk span {{ color: #E5484D; }}
.ca ul {{ margin: 0; padding-left: 18px; color: var(--sub); font-size: 14px; line-height: 1.7; }}
.ca-combo {{ border: 1.5px solid #C99700; background: #FFF9E6; border-radius: 10px; padding: 12px 14px; font-size: 14.5px; line-height: 1.6; }}
.ca-combo b {{ color: #8A6A00; }}
.ca-score {{ border: 1px solid #E6E9F0; border-radius: 12px; padding: 12px 14px; display: flex; flex-direction: column; gap: 10px; }}
.ca-scs {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 8px; }}
.ca-sc {{ background: #FAFBFD; border-radius: 10px; padding: 10px 12px; display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }}
.ca-sc small {{ width: 100%; color: var(--muted); font-size: 12px; }}
.ca-sc b {{ font-size: 28px; line-height: 1; }}
.ca-sc span {{ color: #fff; font-size: 13px; font-weight: 700; border-radius: 999px; padding: 3px 10px; }}
.ca-grid {{ display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 6px; }}
.ca-g {{ display: flex; justify-content: space-between; align-items: center; gap: 6px; white-space: nowrap; border: 1.5px solid; border-radius: 10px; padding: 7px 10px; font-size: 13.5px; background: #FAFBFD; }}
.ca-g span {{ font-weight: 600; }} .ca-g.off {{ border-color: #E6E9F0; color: #9AA3B5; }} .ca-g.off span {{ font-weight: 400; }}
.ca-chips {{ display: flex; flex-wrap: wrap; gap: 6px; }}
.ca-chip {{ background: #F4F6FA; border-radius: 999px; padding: 4px 10px; font-size: 13px; color: var(--ink); }}
.ca ul.ca-ck {{ list-style: none; padding: 0; display: grid; grid-template-columns: repeat(auto-fill, minmax(200px, 1fr)); gap: 2px 10px; font-size: 13.5px; }}
.ca ul.ca-warn {{ list-style: none; padding: 0; color: #B4232A; font-size: 13.5px; }}
.ca-strip {{ display: flex; flex-wrap: wrap; gap: 4px; }}
.ca-strip button {{ font: inherit; font-size: 12.5px; line-height: 1.3; padding: 4px 9px; border-radius: 6px; border: 1px solid #E6E9F0; background: #fff; color: #9AA3B5; cursor: pointer; white-space: nowrap; }}
.ca-strip .off {{ opacity: .6; font-size: 12px; }} .ca-strip .sep {{ width: 1px; background: #E6E9F0; margin: 0 2px; }}
.ca-strip .u {{ background: #E5484D; border-color: #E5484D; color: #fff; font-weight: 600; }} .ca-strip .d {{ background: #3B6FE0; border-color: #3B6FE0; color: #fff; font-weight: 600; }}
.ca-strip .uh {{ border-color: #E5484D; color: #C0242F; font-weight: 600; background: repeating-linear-gradient(135deg, rgba(229,72,77,.28) 0 3px, transparent 3px 7px); }}
.ca-strip .dh {{ border-color: #3B6FE0; color: #1D4FB0; font-weight: 600; background: repeating-linear-gradient(135deg, rgba(59,111,224,.28) 0 3px, transparent 3px 7px); }}
.ca-g.npd {{ background: #E5484D; border-color: #E5484D !important; color: #fff; }} .ca-g.npd b {{ color: #fff !important; }}
.ca-g.npn {{ border-color: #C99700 !important; background: #FFF8E1; }} .ca-g.npn b {{ color: #A87E00 !important; }}
.ca-flash {{ animation: caf 1.6s ease-out; }} @keyframes caf {{ 0%, 40% {{ box-shadow: 0 0 0 3px #C99700; }} 100% {{ box-shadow: 0 0 0 0 transparent; }} }}
</style>
<script type="application/ld+json">{ld}</script>
</head>
<body class="home landing">
<header class="topbar">
  <a class="brand" href="{up}index.html"><span class="brand-mark" aria-hidden="true"><i></i><i></i><i></i></span><b><span class="ai">AI</span>신호등</b></a>
  <nav class="nav">
    <a href="{up}s/">오늘의 무료 종목</a>
    <a class="btn sm cta-top" href="{signup}">무료로 시작하기</a>
  </nav>
</header>
"""

TAIL = """
<script src="https://cdn.jsdelivr.net/npm/@supabase/supabase-js@2"></script>
<script src="{up}config.js?v={ver}"></script>
<script src="{up}assets/app.js?v={ver}"></script>
<script>
// 방문 흐름 기록(운영자 '방문 흐름' 화면) + 이미 로그인한 회원은 버튼을 바로 그 종목 차트로
// 2026-11-21: 종목·시장·들어온 곳(?from= 또는 이전 주소) 같이 남김, '무료로 시작하기' 클릭은 pick_cta
(async function () {{
  const SRC = (function () {{
    try {{
      const q = new URLSearchParams(location.search).get("from");
      if (q && /^[a-z_]{{1,20}}$/.test(q)) return q;
      const r = document.referrer ? new URL(document.referrer).hostname : "";
      if (!r) return "direct";
      if (r === location.hostname) return "site";
      if (/youtube\\.com$|youtu\\.be$/.test(r)) return "yt";
      if (/tistory\\.com$|blog\\.naver\\.com$|m\\.blog\\.naver\\.com$/.test(r)) return "blog";
      if (/google\\.|naver\\.com$|daum\\.net$|bing\\.com$/.test(r)) return "search";
      return "other";
    }} catch (e) {{ return "other"; }}
  }})();
  const EXTRA = {extra};
  try {{ Portal.track("{track}", EXTRA ? Object.assign({{ p_src: SRC }}, EXTRA) : null); }} catch (e) {{}}
  document.addEventListener("click", function (ev) {{
    const a = ev.target.closest && ev.target.closest('a[href*="login.html"]');
    if (a) try {{ PortalEvents.log({{ p_kind: "view", p_page: "{track}" === "pick" ? "pick_cta" : "pick_list_cta" }}); }} catch (e) {{}}
  }}, true);
  try {{
    const {{ data: {{ session }} }} = await Portal.sb.auth.getSession();
    if (session) document.querySelectorAll("a[data-member]").forEach((a) => {{ a.href = a.dataset.member; a.textContent = a.dataset.memberText || a.textContent; }});
  }} catch (e) {{}}
}})();
</script>
</body>
</html>
"""

VCLS = {"상승": "v-up", "하락": "v-dn", "혼돈": "v-mx"}
LAMP = {"상승": "up", "하락": "dn", "혼돈": "mx"}


def name_of(p):
    return f"{p['ko']}({p['sym']})" if p["ko"] and p["ko"] != p["sym"] else (p["ko"] or p["sym"])


def dash_next(p):
    return f"dashboard.html?{MK[p['market']]['dash']}&v=chart&s={quote(p['sym'] if p['market'] != 'index' else p['slug'])}"


def signup_url(next_path, up=""):
    return f"{up}login.html?next={quote(next_path, safe='')}#signup"


def mmdd(date):
    return f"{int(date[5:7])}/{int(date[8:10])}"


def strip_html(js):
    """🧩 패턴 한 줄 (2026-11-22, 대시보드 long-chart.js strip 과 같은 규칙): 해당 = 진한 색, 근접 = 빗금, 아님 = 흐리게 (해당·근접 먼저)
    누르면 아래 '패턴 점검' 칸으로 이동"""
    items = []
    for i, g in enumerate(js.get("grid") or []):
        ma = g["name"] == "이동평균"
        side, word = g["side"], g["word"]
        cls = "off" if side == "off" else (("u" if side == "up" else "d" if side == "down" else "uh") if ma or word == "완성"
                                          else ("uh" if side == "up" else "dh"))
        items.append((cls, 0, i, word if ma else g["name"].replace("(W)", "").replace("(M)", "").strip(), g["name"]))
    for i, x in enumerate((js.get("newpat") or {}).get("items") or []):
        cls = "u" if x["state"] == "완성" else "uh" if x["state"] == "완성 직전" else "off"
        items.append((cls, 1, i, x["name"].replace("과장 상승 다이버전스", "과장 상승 다이버"), x["name"]))
    if not items:
        return ""
    rank = {"u": 0, "d": 0, "uh": 1, "dh": 1, "off": 2}
    items.sort(key=lambda t: (rank[t[0]], t[1], t[2]))
    out, seen = [], False
    for cls, _, _, label, key in items:
        if cls == "off" and not seen:
            seen = True
            if out:
                out.append('<span class="sep"></span>')
        tip = "해당" if cls in ("u", "d") else "아님" if cls == "off" else "근접 (가능성·완성 직전)"
        out.append(f'<button type="button" class="{cls}" data-k="{esc(key)}" title="{esc(key)} · {tip}">{esc(label)}</button>')
    js_click = ("var b=event.target.closest('button[data-k]');if(!b)return;var c=[].find.call(document.querySelectorAll('#ca .ca-g[data-k]'),"
                "function(d){return d.getAttribute('data-k')===b.getAttribute('data-k')});if(!c)return;"
                "c.scrollIntoView({behavior:'smooth',block:'center'});c.classList.remove('ca-flash');void c.offsetWidth;c.classList.add('ca-flash')")
    return (f'<div class="ca-strip" aria-label="패턴 한눈에 (진한 색 = 해당, 빗금 = 근접)" onclick="{js_click}">{"".join(out)}</div>'
            '<small style="color:var(--muted);font-size:12px;margin-top:-8px">진한 색 = 해당 · 빗금 = 근접 · 누르면 아래 설명으로 가요</small>')


def analysis_html(p, unit):
    """차트 분석 (chart_rules/web_card.py 가 만든 s/<종목>/chart.json · chart.webp) — 2026-11-20 사용자 승인
    공개 화면 표현: 돌파 확인 자리 / 지지 확인 자리 / 위험 구간 / 목표 구간 (매수·손절·성적 숫자 안 씀)"""
    jp = OUT / p["slug"] / "chart.json"
    if not jp.exists():
        return ""
    try:
        js = json.loads(jp.read_text(encoding="utf-8"))
    except ValueError:
        return ""
    u = unit or ""
    lv = "".join(f'<div class="{esc(x["kind"])}"><b>{esc(x["label"])}</b><span>{fmt_price(x["price"], u)}</span>'
                 f'<small>{esc(x["note"])}</small></div>' for x in js.get("levels", []))
    notes = "".join(f"<li>{esc(n)}</li>" for n in js.get("notes", []) + ([js["market"]] if js.get("market") else []))
    combo = f'<div class="ca-combo"><b>🤖 AI 예측과 같이 보면</b><br>{esc(js["combo"])}</div>' if js.get("combo") else ""
    nm = esc(name_of(p))
    # 차트 신호 점검표·점수 (2026-11-20 사용자 승인: 0~100 + 강·중·약, AI 뺀 점수·넣은 점수 둘 다)
    sc = js.get("score")
    score_html, teaser = "", ""
    if sc:
        gc = {"강": "#E5484D", "중": "#C99700", "약": "#8A93A6"}
        badge = lambda lab, v, g: (f'<div class="ca-sc"><small>{lab}</small><b style="color:{gc.get(g, "#12182B")}">{v}</b>'  # noqa: E731
                                   f'<span style="background:{gc.get(g, "#8A93A6")}">{g}</span></div>')
        side_ic = {"up": "🔴", "down": "🔵", "neutral": "⚪"}  # 2026-11-21: 국내 관례(오름 빨강·내림 파랑)로 패턴 점검 칸과 맞춤
        pats = "".join(f'<span class="ca-chip">{side_ic.get(x["side"], "⚪")} {esc(x["name"])} · {esc(x["status"])}</span>' for x in sc["patterns"]) \
            or '<span class="ca-chip">⚪ 뚜렷한 모양 없음</span>'
        ck = "".join(f'<li>{"✅" if v else "▫️"} {esc(k)}</li>' for k, v in sc["checklist"].items())
        warn = "".join(f"<li>⚠️ {esc(w)}</li>" for w in sc["warnings"])
        # 패턴 점검 8칸 (2026-11-21): 이동평균 배열 + 헤드앤숄더·역헤드앤숄더·컵앤핸들·W·M·쐐기 — 완성 / 가능성 / 아님
        gcol = {"up": "#E5484D", "down": "#3B6FE0", "neutral": "#C99700"}
        grid = "".join(f'<div class="ca-g{"" if g["side"] != "off" else " off"}" data-k="{esc(g["name"])}" style="{"border-color:" + gcol[g["side"]] if g["side"] in gcol else ""}">'
                       f'<span>{esc(g["name"])}</span><b style="color:{gcol.get(g["side"], "#9AA3B5")}">{esc(g["word"].replace(" (형성 중)", ""))}</b></div>'
                       for g in js.get("grid") or [])
        grid_html = (f'<h4 style="margin:4px 0 0">🔎 패턴 점검</h4><div class="ca-grid">{grid}</div>'
                     '<small style="color:var(--muted);font-size:12px">가능성 = 모양이 만들어지는 중 · 정해 둔 규칙에 맞을 때만 표시해요</small>') if grid else ""
        # 🧩 매매 패턴 4종 (2026-11-22): 완성 / 완성 직전 / 아님 — 공개 화면이라 목표·손절 숫자는 안 씀, '완성 자리'만
        np_ = js.get("newpat") or {}
        if np_.get("items"):
            cells = "".join(f'<div class="ca-g{" npd" if x["state"] == "완성" else " npn" if x["state"] == "완성 직전" else " off"}" data-k="{esc(x["name"])}">'
                            f'<span>{esc(x["name"])}</span><b>{esc(x["state"])}</b></div>' for x in np_["items"])
            det = "".join(f'<li>{"🔴" if x["state"] == "완성" else "🟡"} <b>{esc(x["name"])} {esc(x["state"])}</b>'
                          + (f' ({mmdd(x["since"])})' if x.get("since") else "")
                          + (f' — {fmt_price(x["trigger"], u)} 위로 마감하면 완성' if x["state"] == "완성 직전" and x.get("trigger") else "") + "</li>"
                          for x in np_["items"] if x["state"] != "아님")
            wn = (f'<li>⚠️ 최근 {esc(", ".join(np_["warn"]))}가 있어 돌파가 나와도 조심해서 봐요</li>' if np_.get("warn") else "")
            grid_html += (f'<h4 style="margin:10px 0 0">🧩 매매 패턴 <small style="font-weight:400;color:var(--muted);font-size:12px">5년 검증에서 통한 4가지</small></h4>'
                          f'<div class="ca-grid">{cells}</div>' + (f'<ul class="ca-ck" style="grid-template-columns:1fr">{det}</ul>' if det else "")
                          + (f'<ul class="ca-warn">{wn}</ul>' if wn else ""))
        score_html = f"""
    <div class="ca-score">
      <h4 style="margin:0 0 8px">📊 차트 신호 점검</h4>
      {grid_html}
      <div class="ca-scs">{badge("차트만 본 점수", sc["chart"], sc["chart_grade"])}{badge("AI 예측까지 넣은 점수", sc["with_ai"], sc["with_ai_grade"]) if sc.get("with_ai") is not None else ""}</div>
      <div class="ca-chips">{pats}</div>
      <ul class="ca-ck">{ck}</ul>
      {f'<ul class="ca-warn">{warn}</ul>' if warn else ""}
      <small style="color:var(--muted);font-size:12px">모양 {sc["parts"]["shape"]}/40 · 점검표 {sc["parts"]["checklist"]}/42 · 시장 {sc["parts"]["market"]}/18 · AI 넣은 점수 = 차트×0.8 + AI 판정(상승 20·혼돈 10·하락 0) · 70↑ 강 · 40~69 중 · 40↓ 약<br>
      조건이 몇 개 맞는지 센 점수예요. 앞으로 오를 확률이 아니에요.</small>
    </div>"""
        teaser = f'<p style="font-size:15px;color:var(--ink)">📊 차트 신호 점수 <b style="color:{gc.get(sc["chart_grade"])}">{sc["chart"]}점 · {sc["chart_grade"]}</b>' + \
                 (f' · AI 포함 <b style="color:{gc.get(sc["with_ai_grade"])}">{sc["with_ai"]}점 · {sc["with_ai_grade"]}</b>' if sc.get("with_ai") is not None else "") + "</p>"
    return f"""
  <section class="card pk-cta">
    <b style="font-size:17px">📐 차트로 보면 어떤 자리일까?</b>
    {teaser}
    <button class="btn big" type="button" onclick="var c=document.getElementById('ca');c.classList.toggle('open');this.textContent=c.classList.contains('open')?'차트 분석 접기':'📐 차트 분석 보기';if(c.classList.contains('open')){{c.scrollIntoView({{behavior:'smooth'}});try{{Portal.track('pick_chart')}}catch(e){{}}}}">📐 차트 분석 보기</button>
    <p>추세선·지지선·피보나치·거래가 몰린 가격대를 자동으로 그려서, 앞으로 볼 자리를 정리했어요</p>
  </section>

  <section class="card ca" id="ca">
    <h3 style="margin:0">{nm} 차트 분석 <small style="color:var(--muted);font-weight:400;font-size:13px">{mmdd(js["date"])} 종가 {fmt_price(js["close"], u)} 기준</small></h3>
    {strip_html(js)}
    <a href="chart.webp?v={esc(js["date"])}" target="_blank" rel="noopener"><img src="chart.webp?v={esc(js["date"])}" alt="{nm} 차트 분석: 저항선·지지선·앞으로 볼 자리" loading="lazy"></a>
    <small style="color:var(--muted);font-size:12px;margin-top:-8px">그림을 누르면 크게 볼 수 있어요</small>
    <div class="ca-pat">지금 모양: <b>{esc(js.get("pattern", "-"))}</b><br>{esc(js.get("pattern_help", ""))}</div>
    {score_html}
    {combo}
    <div><h4 style="margin:0 0 8px">앞으로 볼 자리</h4><div class="ca-lv">{lv}</div></div>
    <div><h4 style="margin:0 0 6px">해석</h4><ul>{notes}</ul></div>
    <p class="pk-note" style="text-align:left">차트 모양을 규칙대로 자동 분석한 참고 자료예요. 특정 가격에 사고팔라는 권유가 아니며, 가격이 어느 자리에 있는지 보는 용도로만 써 주세요.</p>
  </section>
"""


def make_analysis(p):
    """종목마다 차트 분석 그림·해석 만들기 (실패해도 페이지는 그대로)"""
    try:
        sys.path.insert(0, str(ROOT / "chart_rules"))
        import web_card
        return web_card.make_for_pick(p, OUT / p["slug"], name_of(p))
    except Exception as e:  # noqa: BLE001
        return f"실패 {type(e).__name__}: {str(e)[:80]}"


def page(p):
    up = "../../"
    m = MK[p["market"]]
    nm = name_of(p)
    svg, chg, col = chart_svg(p)
    when = mmdd(p["date"])
    title = f"{nm} 전망 {when} · AI 52개 모델 6일 예측 | AI 신호등"
    desc = (f"{when} 기준 {nm} 다음 거래일 AI 판정은 '{p['verdict']}'. {p['votes']}. "
            f"6일 뒤 예측 중앙값 {chg * 100:+.1f}%. 52개 예측 모델의 6일 가격 흐름을 신호등으로 정리했어요.")
    url = f"{SITE}/s/{quote(p['slug'])}/"
    nxt = dash_next(p)
    signup = signup_url(nxt, up)
    ld = json.dumps({"@context": "https://schema.org", "@type": "Article", "headline": title, "description": desc,
                     "dateModified": p["date"], "inLanguage": "ko", "url": url,
                     "publisher": {"@type": "Organization", "name": "AI 신호등", "url": SITE}}, ensure_ascii=False)
    reason = f"<p style=\"margin:10px 0 0;color:var(--sub);font-size:14px\">참고: {esc(p['reason'])}</p>" if p["reason"] else ""
    base = p["chart"]["hist"][-1]
    body = f"""
<main class="pk">
  <section class="pk-hero on-night">
    <small>{esc(m['label'])} · {esc(when)} 예측 · AI 모델 {p['chart'].get('n', 52)}개</small>
    <h1>{esc(nm)} 전망</h1>
  </section>

  <section class="card">
    <div class="pk-verdict">
      <div class="lamp {LAMP.get(p['verdict'], 'mx')}" aria-hidden="true"><i></i><i></i><i></i></div>
      <div><small style="color:var(--muted);font-size:12.5px">다음 거래일(D+1) AI 판정</small><br>
        <b class="{VCLS.get(p['verdict'], 'v-mx')}">{esc(p['verdict'])}</b><br><span>{esc(p['votes'])}</span></div>
    </div>
    {reason}
  </section>

  <section class="card">
    <h3 style="margin-bottom:6px">6일 예측 흐름</h3>
    <p class="hint" style="margin:0 0 10px;font-size:13px">기준가 {esc(fmt_price(base, m['unit']))} · 6일 뒤 예측 중앙값 <b class="{VCLS.get(p['verdict'], 'v-mx')}">{chg * 100:+.1f}%</b></p>
    {svg}
    <div class="pk-legend"><span><i style="background:#12182B"></i>실제 종가</span><span><i style="background:{col}"></i>모델 예측 중앙값</span><span><i style="background:{col};height:8px;opacity:.2"></i>모델 25~75% 범위</span></div>
  </section>

{analysis_html(p, m['unit'])}
  <section class="card pk-cta">
    <b style="font-size:17px">{esc(nm)}의 모델별 6일 차트와 전체 순위</b>
    <a class="btn big red" href="{signup}" data-member="{up}{esc(nxt)}" data-member-text="{esc(nm)} 차트 바로 보기">7일 무료로 전체 차트 보기</a>
    <p>닉네임·이메일만으로 가입 · 카드 등록 없음 · 가입하면 바로 이 {esc(m['kind'])} 차트로 이동해요</p>
  </section>

  <a class="btn ghost" href="{up}s/" style="align-self:center">오늘 무료로 공개된 다른 종목 보기 →</a>

  <p class="pk-note">이 페이지는 여러 예측 모델의 출력을 요약한 참고 자료이며, 투자 권유나 종목 추천이 아닙니다.<br>투자 판단과 그 결과에 대한 책임은 이용자 본인에게 있습니다.</p>
  <p class="legal-links"><a href="{up}terms.html">이용약관</a>·<a href="{up}privacy.html"><b>개인정보처리방침</b></a></p>
</main>"""
    return (HEAD.format(title=esc(title), desc=esc(desc), url=url, site=SITE, up=up, ver=VER, ld=ld, signup=signup)
            + body + TAIL.format(up=up, ver=VER, track="pick",
                                 extra=json.dumps({"p_symbol": p["slug"], "p_market": {"upbit": "coin", "index": "kospi"}.get(p["market"], p["market"])},
                                                  ensure_ascii=False)))


def index_page(picks):
    up = "../"
    today = [p for p in picks if p.get("today")]
    rest = [p for p in picks if not p.get("today")]
    order = list(MK)

    def item(p):
        return (f'<a class="card pk-item" href="{quote(p["slug"])}/"><span><b>{esc(name_of(p))}</b>'
                f'<small>{esc(MK[p["market"]]["label"])} · {mmdd(p["date"])} 예측</small></span>'
                f'<b class="{VCLS.get(p["verdict"], "v-mx")}">{esc(p["verdict"])}</b></a>')

    def sort_key(p):
        return (order.index(p["market"]), p.get("rank") or 0, p["slug"])

    sec = f'<div class="pk-list">{"".join(item(p) for p in sorted(today, key=sort_key))}</div>'
    older = (f'<h2 style="font-size:17px;margin:12px 0 0">지난 공개 종목</h2><div class="pk-list">'
             f'{"".join(item(p) for p in sorted(rest, key=lambda p: p["date"], reverse=True))}</div>') if rest else ""
    title = "오늘의 무료 공개 종목 · AI 신호등"
    desc = "유튜브 쇼츠에 나온 코인·미국 주식·코스피 종목의 AI 52개 모델 6일 예측을 가입 없이 무료로 확인하세요."
    url = f"{SITE}/s/"
    ld = json.dumps({"@context": "https://schema.org", "@type": "CollectionPage", "name": title, "url": url,
                     "inLanguage": "ko"}, ensure_ascii=False)
    body = f"""
<main class="pk">
  <section class="pk-hero on-night">
    <small>매일 업데이트 · 가입 없이 무료</small>
    <h1>오늘의 무료 공개 종목</h1>
    <p style="margin:0;color:#B7BFD0">유튜브 쇼츠에 나온 종목의 AI 판정과 6일 예측 흐름을 누구나 볼 수 있어요</p>
  </section>
  {sec}
  {older}
  <section class="card pk-cta">
    <b style="font-size:17px">전체 종목 순위와 모델별 차트는 회원 화면에서</b>
    <a class="btn big red" href="{signup_url('index.html', up)}" data-member="{up}index.html" data-member-text="내 포털로 가기">7일 무료로 시작하기</a>
    <p>닉네임·이메일만으로 가입 · 카드 등록 없음 · 7일 뒤 자동 결제 없음</p>
  </section>
  <p class="pk-note">이 페이지는 여러 예측 모델의 출력을 요약한 참고 자료이며, 투자 권유나 종목 추천이 아닙니다.</p>
  <p class="legal-links"><a href="{up}terms.html">이용약관</a>·<a href="{up}privacy.html"><b>개인정보처리방침</b></a></p>
</main>"""
    return (HEAD.format(title=esc(title), desc=esc(desc), url=url, site=SITE, up=up, ver=VER, ld=ld,
                        signup=signup_url("index.html", up)) + body + TAIL.format(up=up, ver=VER, track="pick_list", extra="null"))


def sitemap(picks):
    now = dt.datetime.now(KST).date().isoformat()
    urls = [(f"{SITE}/", now, "daily", "1.0"), (f"{SITE}/s/", now, "daily", "0.9"),
            (f"{SITE}/privacy.html", now, "yearly", "0.3"), (f"{SITE}/terms.html", now, "yearly", "0.3"),
            (f"{SITE}/catalog.html", now, "weekly", "0.6"), (f"{SITE}/game.html", now, "weekly", "0.5")]
    urls += [(f"{SITE}/s/{quote(p['slug'])}/", p["date"], "daily", "0.8") for p in picks]
    rows = "\n".join(f"  <url><loc>{u}</loc><lastmod>{d}</lastmod><changefreq>{c}</changefreq><priority>{pr}</priority></url>"
                     for u, d, c, pr in urls)
    return f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n{rows}\n</urlset>\n'


def robots():
    return "User-agent: *\nAllow: /\n" + "".join(f"Disallow: /{p}\n" for p in DISALLOW) + f"\nSitemap: {SITE}/sitemap.xml\n"


def main():
    picks = collect()
    if not picks:
        sys.exit("쇼츠 데이터가 없어요")
    OUT.mkdir(exist_ok=True)
    # 예전에 만든 페이지도 목록에 남김 (데이터 폴더에서 빠져도 페이지는 유지)
    manifest_path = OUT / "picks.json"
    old = {p["slug"]: p for p in json.loads(manifest_path.read_text(encoding="utf-8"))} if manifest_path.exists() else {}
    made = {}
    for p in picks:
        d = OUT / p["slug"]
        d.mkdir(exist_ok=True)
        made[p["slug"]] = make_analysis(p)
        (d / "index.html").write_text(page(p), encoding="utf-8")
    keep = {p["slug"]: p for p in picks}
    for slug, p in old.items():
        if slug not in keep and (OUT / slug / "index.html").exists():
            keep[slug] = dict(p, today=False)
    allp = list(keep.values())
    (OUT / "index.html").write_text(index_page(allp), encoding="utf-8")
    slim = [{k: p.get(k) for k in ("slug", "sym", "ko", "market", "date", "verdict", "votes", "rank", "today")} for p in allp]
    manifest_path.write_text(json.dumps(slim, ensure_ascii=False, indent=1), encoding="utf-8")
    (SITE_DIR / "sitemap.xml").write_text(sitemap(allp), encoding="utf-8")
    (SITE_DIR / "robots.txt").write_text(robots(), encoding="utf-8")
    today = [p["slug"] for p in allp if p.get("today")]
    print(json.dumps({"pages": len(allp), "today": today, "chart": made}, ensure_ascii=False))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
