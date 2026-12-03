import json
import re
import urllib.request
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

URL = "https://www.manutd.com/en/matches/mens-team/fixtures"
ALARM_BEFORE_MINUTES = 15
VN_TZ = ZoneInfo("Asia/Ho_Chi_Minh")
DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def load_rsc(url: str) -> dict:
    req = urllib.request.Request(
        url,
        headers={
            "rsc": "1",
            "Accept": "text/x-component, */*",
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        },
    )
    text = urllib.request.urlopen(req, timeout=30).read().decode("utf-8")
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
