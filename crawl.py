import json
import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from curl_cffi import requests as cffi_requests
from playwright.sync_api import sync_playwright

URL = "https://www.manutd.com/en/matches/mens-team/fixtures"
ALARM_BEFORE_MINUTES = 15
VN_TZ = ZoneInfo("Asia/Ho_Chi_Minh")
DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def parse_rsc_text(text: str) -> dict:
    rows = {}
    for line in text.splitlines():
        m = re.match(r"^([0-9a-fA-F]+):(.*)$", line)
        if not m:
            continue
        try:
            rows[m.group(1)] = json.loads(m.group(2))
        except json.JSONDecodeError:
            pass
    return rows


def load_rsc(url: str) -> dict:
    headers = {
        "rsc": "1",
        "Accept": "text/x-component, */*",
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": "https://www.manutd.com/en",
    }

    # Lớp 1: Thử giả lập TLS của Chrome bằng curl_cffi (nhanh)
    try:
        resp = cffi_requests.get(url + "?_rsc=1", headers=headers, impersonate="chrome", timeout=20)
        if resp.status_code == 200 and "fixtures-results__section" in resp.text:
            print("Tai du lieu thanh cong bang curl_cffi.")
            return parse_rsc_text(resp.text)
    except Exception as e:
        print(f"curl_cffi chua qua duoc tuong lua ({e}), chuyen sang Playwright...")

    # Lớp 2: Dùng trình duyệt Chromium thật để vượt kiểm tra JS của tường lửa
    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=True,
            args=["--disable-blink-features=AutomationControlled"],
        )
        context = browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
            locale="en-US",
        )
        page = context.new_page()
        page.goto(url, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(4000)  # Đợi tường lửa cấp cookie phiên làm việc

        rsc_text = page.evaluate(
            """async () => {
                const res = await fetch('/en/matches/mens-team/fixtures?_rsc=1', {
                    headers: {
                        'rsc': '1',
                        'Accept': 'text/x-component, */*'
                    }
                });
                if (!res.ok) throw new Error('HTTP ' + res.status);
                return await res.text();
            }"""
        )
        browser.close()
        print("Tai du lieu thanh cong bang Playwright.")
        return parse_rsc_text(rsc_text)


def walk(node):
    if isinstance(node, dict):
        yield node
        for v in node.values():
            yield from walk(v)
    elif isinstance(node, list):
        for v in node:
            yield from walk(v)


def by_testid(node, tid: str) -> list:
    return [d for d in walk(node) if d.get("data-testid") == tid]


def parse_fixtures(rows: dict) -> list:
    out = []
    for tree in rows.values():
        for sec in by_testid(tree, "fixtures-results__section"):
            date_nodes = by_testid(sec, "fixture-day-header__date")
            comp_nodes = by_testid(sec, "fixture-day-header__competition")
            date_str = date_nodes[0]["children"] if date_nodes else ""
            comp_str = comp_nodes[0]["children"] if comp_nodes else ""

            for row in by_testid(sec, "fixtures-results__row-expanded"):
                names = [
                    d["children"]
                    for d in walk(row)
                    if "clubName" in str(d.get("className", ""))
                    and isinstance(d.get("children"), str)
                ]
                sc = next((d for d in walk(row) if "matchStatus" in d), None)
                cta = next((d for d in walk(row) if "ctas" in d), {})

                if len(names) < 2 or not sc or not cta.get("kickOffUtc"):
                    continue

                utc_raw = str(cta["kickOffUtc"]).strip()
                if utc_raw.endswith("Z"):
                    utc_raw = utc_raw[:-1] + "+00:00"
                elif "+" not in utc_raw and "-" not in utc_raw[10:]:
                    utc_raw += "+00:00"

                match_vn = datetime.fromisoformat(utc_raw).astimezone(VN_TZ)

                out.append({
                    "date": date_str,
                    "competition": comp_str,
                    "home": names[0],
                    "away": names[1],
                    "status": sc.get("matchStatus"),
                    "kickoff_utc": cta["kickOffUtc"],
                    "kickoff_vn": match_vn.strftime("%Y-%m-%d %H:%M"),
                })
    return out


def main():
    rows = load_rsc(URL)
    fixtures = parse_fixtures(rows)

    now_vn = datetime.now(VN_TZ)
    in_7_days = now_vn + timedelta(days=7)
    alarm_lines = []

    for f in fixtures:
        match_vn = datetime.strptime(f["kickoff_vn"], "%Y-%m-%d %H:%M").replace(tzinfo=VN_TZ)
        if not (now_vn < match_vn <= in_7_days):
            continue

        alarm_vn = match_vn - timedelta(minutes=ALARM_BEFORE_MINUTES)
        hh_mm = alarm_vn.strftime("%H:%M")
        day_str = DAYS[alarm_vn.weekday()]
        alarm_lines.append(f"{hh_mm}|{day_str}|[MU] {f['home']} vs {f['away']}")

    with open("fixtures.json", "w", encoding="utf-8") as fp:
        json.dump(fixtures, fp, ensure_ascii=False, indent=2)

    payload = "\n".join(alarm_lines) if alarm_lines else "NONE"
    with open("alarms.txt", "w", encoding="utf-8") as fp:
        fp.write(payload)

    print("Noi dung alarms.txt:\n" + payload)


if __name__ == "__main__":
    main()
