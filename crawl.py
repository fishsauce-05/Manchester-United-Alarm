import re
import urllib.request
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

ICS_URL = "https://www.manutd.com/en/Manchester_United.ics"
ALARM_BEFORE_MINUTES = 5
VN_TZ = ZoneInfo("Asia/Ho_Chi_Minh")
DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def fetch_ics(url: str) -> str:
    clean_url = url.strip().replace("webcal://", "https://", 1)
    req = urllib.request.Request(
        clean_url,
        headers={
            "User-Agent": "Mozilla/5.0 (compatible; CalendarSync/1.0)",
            "Accept": "text/calendar, text/plain, */*",
        },
    )
    return urllib.request.urlopen(req, timeout=30).read().decode("utf-8")


def parse_ics_events(ics_text: str) -> list:
    # Gộp các dòng bị ngắt xuống dòng theo chuẩn RFC 5545
    unfolded = re.sub(r"\r?\n[ \t]", "", ics_text)
    events = []

    for block in re.findall(r"BEGIN:VEVENT(.*?)END:VEVENT", unfolded, flags=re.S):
        dt_match = re.search(r"^DTSTART([^:]*):(\d{8}T\d{6}Z?)", block, flags=re.M)
        sum_match = re.search(r"^SUMMARY[^:]*:(.*)$", block, flags=re.M)
        if not dt_match or not sum_match:
            continue

        params, dt_raw = dt_match.group(1), dt_match.group(2)
        if dt_raw.endswith("Z"):
            dt_obj = datetime.strptime(dt_raw, "%Y%m%dT%H%M%SZ").replace(tzinfo=ZoneInfo("UTC"))
        else:
            tz_match = re.search(r"TZID=([^;:]+)", params)
            src_tz = ZoneInfo(tz_match.group(1)) if tz_match else ZoneInfo("Europe/London")
            dt_obj = datetime.strptime(dt_raw, "%Y%m%dT%H%M%S").replace(tzinfo=src_tz)

        match_vn = dt_obj.astimezone(VN_TZ)
        title = (
            sum_match.group(1)
            .strip()
            .replace(r"\,", ",")
            .replace(r"\;", ";")
            .replace(r"\n", " ")
        )
        events.append({"title": title, "match_vn": match_vn})

    return events


def main():
    ics_text = fetch_ics(ICS_URL)
    events = parse_ics_events(ics_text)
    print(f"Da doc thanh cong {len(events)} su kien tu file .ics.")

    now_vn = datetime.now(VN_TZ)
    # Cửa sổ: 00:00 ngày mai -> 7 ngày sau (không tính mốc cuối)
    window_start = (now_vn + timedelta(days=1)).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    window_end = window_start + timedelta(days=7)
    alarm_lines = []

    for ev in sorted(events, key=lambda x: x["match_vn"]):
        match_vn = ev["match_vn"]
        alarm_vn = match_vn - timedelta(minutes=ALARM_BEFORE_MINUTES)

        # Chỉ lấy báo thức nằm trong cửa sổ 7 ngày tính từ ngày mai
        if not (window_start <= alarm_vn < window_end):
            continue

        hh_mm = alarm_vn.strftime("%H:%M")
        day_str = DAYS[alarm_vn.weekday()]
        alarm_lines.append(f"{hh_mm}|{day_str}|[MU] {ev['title']}")

    payload = "\n".join(alarm_lines) if alarm_lines else "NONE"
    with open("alarms.txt", "w", encoding="utf-8") as fp:
        fp.write(payload)

    print("Noi dung alarms.txt:\n" + payload)


if __name__ == "__main__":
    main()
