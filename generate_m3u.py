from datetime import datetime, timedelta, timezone
import time
from urllib.parse import quote
from curl_cffi import requests as curl_requests

BASE_DOMAIN = "https://xoiche.live"
REFERER = f"{BASE_DOMAIN}/"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
)

INITIAL_API_URL = (
    f"{BASE_DOMAIN}/api/matches/?ordering=smart&page_size=50&page=1"
    "&site=xoiche&has_commentator=true&exclude_finished=true&fields=card"
)

HEADERS = {
    "User-Agent": USER_AGENT,
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "vi-VN,vi;q=0.9,en-US;q=0.8,en;q=0.7",
    "Content-Type": "application/json",
    "X-Site-Id": "xoiche",
    "X-Site": "xoiche",
    "Referer": REFERER,
    "Origin": BASE_DOMAIN,
}

SPORT_ORDER = [
    "Bóng đá",
    "Bóng chuyền",
    "Bóng rổ",
    "Bóng bàn",
    "Cầu lông",
    "Bi a",
    "Sports Games",
]

# Nếu dùng proxy nội bộ/LAN (vd: "http://192.168.1.10:8080"), đặt vào đây; để "" nếu phát trực tiếp
PROXY_BASE = ""


def fix_url(url: str) -> str:
    if not url:
        return ""
    if url.startswith("//"):
        return "https:" + url
    if url.startswith("/"):
        return BASE_DOMAIN + url
    return url


def wrap_stream_url(stream_url: str) -> str:
    if not PROXY_BASE:
        return stream_url
    return f"{PROXY_BASE.rstrip('/')}/hls?url={quote(stream_url, safe='')}"


def parse_vn_time(time_str: str):
    if not time_str:
        return "", None
    try:
        dt = datetime.fromisoformat(time_str.replace("Z", "+00:00"))
        vn_tz = timezone(timedelta(hours=7))
        dt_vn = dt.astimezone(vn_tz) if dt.tzinfo else dt.replace(tzinfo=vn_tz)
        return dt_vn.strftime("%H:%M %d/%m"), dt_vn
    except Exception:
        return "", None


def is_today_or_tomorrow(dt_vn) -> bool:
    if not dt_vn:
        return False
    vn_tz = timezone(timedelta(hours=7))
    now_vn = datetime.now(vn_tz)
    start_today = now_vn.replace(hour=0, minute=0, second=0, microsecond=0)
    end_tomorrow = start_today + timedelta(days=2)
    return start_today <= dt_vn < end_tomorrow


def normalize_sport(raw_name: str) -> str:
    s = (raw_name or "").lower()
    if "chuyền" in s:
        return "Bóng chuyền"
    if "rổ" in s:
        return "Bóng rổ"
    if "bàn" in s:
        return "Bóng bàn"
    if "cầu lông" in s:
        return "Cầu lông"
    if "bi a" in s or "bida" in s or "pool" in s:
        return "Bi a"
    if "game" in s or "esports" in s:
        return "Sports Games"
    return "Bóng đá"


def fetch_all_matches():
    matches = []
    current_url = INITIAL_API_URL
    session = curl_requests.Session(impersonate="chrome120")

    while current_url:
        print(f"Đang tải API: {current_url}", flush=True)
        try:
            res = session.get(current_url, headers=HEADERS, timeout=20)
            if res.status_code != 200:
                print(f"Lỗi HTTP {res.status_code}", flush=True)
                break
            data = res.json()
            results = data.get("results") or []
            print(f"-> Lấy {len(results)} trận.", flush=True)
            matches.extend(results)

            next_url = data.get("next")
            current_url = fix_url(next_url) if next_url else None
            time.sleep(0.5)
        except Exception as e:
            print(f"Lỗi khi tải/parse API: {e}", flush=True)
            break

    return matches


def build_m3u(matches):
    grouped = {sport: [] for sport in SPORT_ORDER}
    seen = set()

    for match in matches:
        status = (match.get("status") or "").lower()
        time_str, dt_vn = parse_vn_time(match.get("start_time"))
        if status not in ("live", "half_time") and not is_today_or_tomorrow(dt_vn):
            continue

        sport_info = match.get("sport") or {}
        sport_name = normalize_sport(
            match.get("sport_name") or sport_info.get("name") or "Bóng đá"
        )
        icon = "⚽" if sport_name == "Bóng đá" else "📺"

        home = match.get("home_team_name") or "Đội nhà"
        away = match.get("away_team_name") or "Đội khách"
        league = match.get("tournament_name") or ""
        live_tag = "[LIVE] " if status in ("live", "half_time") else ""

        logo = fix_url(
            match.get("home_team_logo")
            or (match.get("home_team") or {}).get("logo")
        )

        commentators = match.get("commentators") or []
        for comm in commentators:
            stream_url = fix_url(comm.get("stream_url") or "")
            if not stream_url or stream_url.startswith("rtmp://"):
                continue

            key = f"{match.get('id')}_{comm.get('id')}_{stream_url}"
            if key in seen:
                continue
            seen.add(key)

            blv = comm.get("name") or "Nhà Đài"
            league_part = f" - {league}" if league else ""
            title = f"{live_tag}{time_str} {icon} {home} vs {away} ({blv}){league_part} [FHD]"

            extinf = f'#EXTINF:-1 tvg-logo="{logo}" group-title="{sport_name}",{title}'
            opts = [
                f"#EXTVLCOPT:http-referrer={REFERER}",
                f"#EXTVLCOPT:http-user-agent={USER_AGENT}",
            ]
            grouped[sport_name].append((extinf, opts, wrap_stream_url(stream_url)))

    vn_tz = timezone(timedelta(hours=7))
    now_str = datetime.now(vn_tz).strftime("%d/%m %H:%M")
    lines = [
        "#EXTM3U",
        f'#EXTINF:-1 group-title="Updated {now_str}",Cập nhật lúc {now_str} (UTC+7)',
        BASE_DOMAIN,
    ]

    for sport in SPORT_ORDER:
        for extinf, opts, url in grouped.get(sport, []):
            lines.append(extinf)
            lines.extend(opts)
            lines.append(url)

    return "\n".join(lines) + "\n"


def main():
    matches = fetch_all_matches()
    content = build_m3u(matches)
    with open("xoiche.m3u", "w", encoding="utf-8") as f:
        f.write(content)
    print("Đã ghi xoiche.m3u xong.", flush=True)


if __name__ == "__main__":
    main()
