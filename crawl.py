import json
import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from playwright.sync_api import sync_playwright

HOME_URL = "https://www.manutd.com/en"
FIXTURES_URL = "https://www.manutd.com/en/matches/mens-team/fixtures"
ALARM_BEFORE_MINUTES = 15
VN_TZ = ZoneInfo("Asia/Ho_Chi_Minh")
DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def extract_rsc_from_html(html: str) -> dict:
    """Tái tạo lại luồng dữ liệu RSC từ các thẻ script self.__next_f.push của Next.js."""
    chunks = []
    for m in re.finditer(r'self\.__next_f\.push\(\[1,("(?:\\.|[^"\\])*")\]\)', html):
        try:
            chunks.append(json.loads(m.group(1)))
        except json.JSONDecodeError:
            pass

    full_rsc = "".join(chunks)
    rows = {}
    for line in full_rsc.splitlines():
        m = re.match(r"^([0-9a-fA-F]+):(.*)$", line)
        if not m:
            continue
        try:
            rows[m.group(1)] = json.loads(m.group(2))
        except json.JSONDecodeError:
            pass
    return rows


def load_rsc_via_browser() -> dict:
    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=False,  # Chạy chế độ có giao diện trên màn hình ảo Xvfb để qua mặt Akamai
            args=[
                "--disable-blink-features=AutomationControlled",
                "--no-sandbox",
                "--disable-dev-shm-usage",
            ],
        )
        context = browser.new_context(
            viewport={"width": 1920, "height": 1080},
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
            locale="en-US",
            timezone_id="Europe/London",
        )
        # Ẩn dấu vết điều khiển tự động của trình duyệt
        context.add_init_script(
            "Object.defineProperty(navigator, 'webdriver', {get: () => undefined});"
        )

        page = context.new_page()

        # 1. Vào trang chủ trước để tường lửa Akamai cấp cookie _abck hợp lệ
        page.goto(HOME_URL, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(4000)

        # 2. Điều hướng sang trang lịch thi đấu
        page.goto(FIXTURES_URL, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_selector('[data-testid="fixtures-results__section"]', timeout=30000)
        html = page.content()
        browser.close()

        if "Access Denied" in html:
            raise RuntimeError("IP may chu GitHub Actions dang bi Akamai chan.")

        return extract_rsc_from_html(html)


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
    rows = load_rsc_via_browser()
    fixtures = parse_fixtures(rows)
    print(f"Da cao thanh cong {len(fixtures)} tran dau tu manutd.com.")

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
