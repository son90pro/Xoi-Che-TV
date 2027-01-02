from datetime import datetime, timedelta, timezone
import time
from curl_cffi import requests as curl_requests

BASE_DOMAIN = "https://xoiche.live"
# Bỏ filter &sport=1 để lấy tất cả các môn thể thao (Bóng đá, bóng chuyền, bóng rổ...)
INITIAL_API_URL = f"{BASE_DOMAIN}/api/matches/?ordering=smart&page_size=50&page=1&site=xoiche&has_commentator=true&exclude_finished=true&fields=card"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "vi-VN,vi;q=0.9,en-US;q=0.8,en;q=0.7",
    "Content-Type": "application/json",
    "X-Site-Id": "xoiche",
    "X-Site": "xoiche",
    "Referer": f"{BASE_DOMAIN}/",
    "Origin": BASE_DOMAIN,
}

SPORT_ORDER = [
    "Bóng đá",
    "Bóng chuyền",
    "Bóng rổ",
    "Bóng bàn",
    "Cầu lông",
    "Bi a",
    "Sports Games"
]

def fix_url(url):
    if not url:
        return ""
    if url.startswith("//"):
        return "https:" + url
    if url.startswith("/"):
        return BASE_DOMAIN + url
    return url

def format_match_time(time_str):
    if not time_str:
        return "", None
    try:
        dt = datetime.fromisoformat(time_str.replace("Z", "+00:00"))
        vn_tz = timezone(timedelta(hours=7))
        dt_vn = dt.astimezone(vn_tz) if dt.tzinfo else dt.replace(tzinfo=vn_tz)
        return dt_vn.strftime("%H:%M %d/%m"), dt_vn
    except Exception:
        return "", None

def is_today_or_tomorrow(dt_vn):
    if not dt_vn:
        return False
    vn_tz = timezone(timedelta(hours=7))
    now_vn = datetime.now(vn_tz)
    start_today = now_vn.replace(hour=0, minute=0, second=0, microsecond=0)
    end_tomorrow = start_today + timedelta(days=2)
    return start_today <= dt_vn < end_tomorrow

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
            results = data.get("results", [])
            print(f"-> Lấy thành công {len(results)} trận.", flush=True)
            matches.extend(results)

            next_page = data.get("next")
            current_url = fix_url(next_page) if next_page else None
            time.sleep(0.5)
        except Exception as e:
            print(f"Lỗi khi tải/parse dữ liệu: {e}", flush=True)
            break

    return matches

def build_m3u_playlist(matches):
    categorized_matches = {sport: [] for sport in SPORT_ORDER}
    seen_streams = set()

    for match in matches:
        time_formatted, dt_vn = format_match_time(match.get("start_time"))
        status = match.get("status", "")
        
        # Giữ lại trận đang đá (live/half_time) hoặc đá trong hôm nay/ngày mai
        if status not in ["live", "half_time"] and not is_today_or_tomorrow(dt_vn):
            continue

        sport_info = match.get("sport") or {}
        raw_sport_name = match.get("sport_name") or sport_info.get("name") or "Bóng đá"
        
        lower_name = raw_sport_name.lower()
        if "chuyền" in lower_name:
            sport_name = "Bóng chuyền"
        elif "rổ" in lower_name:
            sport_name = "Bóng rổ"
        elif "bàn" in lower_name:
            sport_name = "Bóng bàn"
        elif "cầu lông" in lower_name:
            sport_name = "Cầu lông"
        elif "bi a" in lower_name or "bida" in lower_name or "pool" in lower_name:
            sport_name = "Bi a"
        elif "game" in lower_name or "esports" in lower_name:
            sport_name = "Sports Games"
        else:
            sport_name = "Bóng đá"

        sport_icon = "⚽" if sport_name == "Bóng đá" else "📺"
        home_team = match.get("home_team_name") or "Đội nhà"
        away_team = match.get("away_team_name") or "Đội khách"
        tournament = match.get("tournament_name") or ""
        
        # Thêm tag LIVE nếu đang diễn ra
        status_tag = "[LIVE] " if status in ["live", "half_time"] else ""
        
        logo_url = fix_url(
            match.get("home_team_logo")
            or (match.get("home_team") or {}).get("logo")
        )

        # Đọc đúng trường "commentators" từ API mới
        commentators = match.get("commentators") or []
        for comm in commentators:
            stream_url = comm.get("stream_url") or ""
            # Bỏ qua link rtmp hoặc link rỗng
            if not stream_url or stream_url.startswith("rtmp://"):
                continue

            stream_url = fix_url(stream_url)
            dedup_key = f"{match.get('id')}_{comm.get('id')}_{stream_url}"
            if dedup_key in seen_streams:
                continue
            seen_streams.add(dedup_key)

            comm_name = comm.get("name") or "Nhà Đài"
            league_str = f" - {tournament}" if tournament else ""
            title_display = f"{status_tag}{time_formatted} {sport_icon} {home_team} vs {away_team} ({comm_name}){league_str} [FHD]"

            extinf = f'#EXTINF:-1 tvg-logo="{logo_url}" group-title="{sport_name}",{title_display}'
            categorized_matches[sport_name].append((extinf, stream_url))

    # Thêm tab thời gian cập nhật nếu anh muốn theo dõi trên IPTV Player
    vn_tz = timezone(timedelta(hours=7))
    now_str = datetime.now(vn_tz).strftime("%d/%m %H:%M")
    m3u_lines = [
        "#EXTM3U",
        f'#EXTINF:-1 group-title="Updated {now_str}",Cập nhật lúc {now_str} (UTC+7)',
        "https://xoiche.live"
    ]

    for sport in SPORT_ORDER:
        for extinf, stream_url in categorized_matches.get(sport, []):
            m3u_lines.append(extinf)
            m3u_lines.append(stream_url)

    return "\n".join(m3u_lines)

def main():
    print("Đang lấy danh sách trận đấu từ xoiche.live...", flush=True)
    matches = fetch_all_matches()
    print(f"Tổng cộng tải được {len(matches)} trận từ API.", flush=True)

    playlist_content = build_m3u_playlist(matches)
    with open("xoiche.m3u", "w", encoding="utf-8") as f:
        f.write(playlist_content)

    print("Đã cập nhật file xoiche.m3u thành công!", flush=True)

if __name__ == "__main__":
    main()
