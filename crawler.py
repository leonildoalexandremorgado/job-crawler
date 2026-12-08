import csv
import http.cookiejar
import json
import os
import re
import time
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlencode, urljoin
from urllib.request import HTTPCookieProcessor, Request, build_opener

TARGET_SITE_URL = "https://jrecin.jst.go.jp/seek/SeekTop"
SEARCH_ENDPOINT = "https://jrecin.jst.go.jp/seek/SeekJorSearch"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)

CATALOG_OPTIONS = {
    "job_type": [
        {"label": "教授 (Professor)", "param": "jobkind", "value": "00001"},
        {"label": "准教授 (Associate Professor)", "param": "jobkind", "value": "00002"},
        {"label": "講師 (Lecturer)", "param": "jobkind", "value": "00003"},
        {"label": "助教 (Assistant Professor)", "param": "jobkind", "value": "00004"},
        {"label": "研究員・ポスドク (Researcher / Postdoc)", "param": "jobkind", "value": "00005"},
        {"label": "研究支援・URA・技術職員 (Research Support / URA / Technical)", "param": "jobkind", "value": "00006"},
        {"label": "教育関連・非常勤講師 (Adjunct / Part-time Lecturer)", "param": "jobkind", "value": "00007"},
    ],
    "location": [
        {"label": "北海道 (Hokkaido)", "param": "prefecture", "value": "00001"},
        {"label": "青森県 (Aomori)", "param": "prefecture", "value": "00002"},
        {"label": "岩手県 (Iwate)", "param": "prefecture", "value": "00003"},
        {"label": "宮城県 (Miyagi)", "param": "prefecture", "value": "00004"},
        {"label": "秋田県 (Akita)", "param": "prefecture", "value": "00005"},
        {"label": "山形県 (Yamagata)", "param": "prefecture", "value": "00006"},
        {"label": "福島県 (Fukushima)", "param": "prefecture", "value": "00007"},
        {"label": "茨城県 (Ibaraki)", "param": "prefecture", "value": "00008"},
        {"label": "栃木県 (Tochigi)", "param": "prefecture", "value": "00009"},
        {"label": "群馬県 (Gunma)", "param": "prefecture", "value": "00010"},
        {"label": "埼玉県 (Saitama)", "param": "prefecture", "value": "00011"},
        {"label": "千葉県 (Chiba)", "param": "prefecture", "value": "00012"},
        {"label": "東京都 (Tokyo)", "param": "prefecture", "value": "00013"},
        {"label": "神奈川県 (Kanagawa)", "param": "prefecture", "value": "00014"},
        {"label": "新潟県 (Niigata)", "param": "prefecture", "value": "00015"},
        {"label": "富山県 (Toyama)", "param": "prefecture", "value": "00016"},
        {"label": "石川県 (Ishikawa)", "param": "prefecture", "value": "00017"},
        {"label": "福井県 (Fukui)", "param": "prefecture", "value": "00018"},
        {"label": "山梨県 (Yamanashi)", "param": "prefecture", "value": "00019"},
        {"label": "長野県 (Nagano)", "param": "prefecture", "value": "00020"},
        {"label": "岐阜県 (Gifu)", "param": "prefecture", "value": "00021"},
        {"label": "静岡県 (Shizuoka)", "param": "prefecture", "value": "00022"},
        {"label": "愛知県 (Aichi)", "param": "prefecture", "value": "00023"},
        {"label": "三重県 (Mie)", "param": "prefecture", "value": "00024"},
        {"label": "滋賀県 (Shiga)", "param": "prefecture", "value": "00025"},
        {"label": "京都府 (Kyoto)", "param": "prefecture", "value": "00026"},
        {"label": "大阪府 (Osaka)", "param": "prefecture", "value": "00027"},
        {"label": "兵庫県 (Hyogo)", "param": "prefecture", "value": "00028"},
        {"label": "奈良県 (Nara)", "param": "prefecture", "value": "00029"},
        {"label": "和歌山県 (Wakayama)", "param": "prefecture", "value": "00030"},
        {"label": "鳥取県 (Tottori)", "param": "prefecture", "value": "00031"},
        {"label": "島根県 (Shimane)", "param": "prefecture", "value": "00032"},
        {"label": "岡山県 (Okayama)", "param": "prefecture", "value": "00033"},
        {"label": "広島県 (Hiroshima)", "param": "prefecture", "value": "00034"},
        {"label": "山口県 (Yamaguchi)", "param": "prefecture", "value": "00035"},
        {"label": "徳島県 (Tokushima)", "param": "prefecture", "value": "00036"},
        {"label": "香川県 (Kagawa)", "param": "prefecture", "value": "00037"},
        {"label": "愛媛県 (Ehime)", "param": "prefecture", "value": "00038"},
        {"label": "高知県 (Kochi)", "param": "prefecture", "value": "00039"},
        {"label": "福岡県 (Fukuoka)", "param": "prefecture", "value": "00040"},
        {"label": "佐賀県 (Saga)", "param": "prefecture", "value": "00041"},
        {"label": "長崎県 (Nagasaki)", "param": "prefecture", "value": "00042"},
        {"label": "熊本県 (Kumamoto)", "param": "prefecture", "value": "00043"},
        {"label": "大分県 (Oita)", "param": "prefecture", "value": "00044"},
        {"label": "宮崎県 (Miyazaki)", "param": "prefecture", "value": "00045"},
        {"label": "鹿児島県 (Kagoshima)", "param": "prefecture", "value": "00046"},
        {"label": "沖縄県 (Okinawa)", "param": "prefecture", "value": "00047"},
    ],
    "research_field": [
        {"label": "人文学 (Humanities)", "param": "bg", "value": "00001"},
        {"label": "社会科学 (Social Sciences)", "param": "bg", "value": "00002"},
        {"label": "総合理工 (Interdisciplinary Science & Engineering)", "param": "bg", "value": "00003"},
        {"label": "数物系科学 (Mathematical & Physical Sciences)", "param": "bg", "value": "00004"},
        {"label": "化学 (Chemistry)", "param": "bg", "value": "00005"},
        {"label": "工学 (Engineering)", "param": "bg", "value": "00006"},
        {"label": "情報学 (Informatics)", "param": "bg", "value": "00007"},
        {"label": "生物学 (Biology)", "param": "bg", "value": "00008"},
        {"label": "農学 (Agricultural Sciences)", "param": "bg", "value": "00009"},
        {"label": "医歯薬学 (Medicine, Dentistry & Pharmacy)", "param": "bg", "value": "00010"},
        {"label": "複合領域 (Complex Systems / Area Studies)", "param": "bg", "value": "00011"},
    ],
}


class FormAndLinksParser(HTMLParser):
    """Captures hidden form inputs from SeekTop and detail links from search results."""

    def __init__(self, base_url: str):
        super().__init__()
        self.base_url = base_url
        self.hidden_inputs = []
        self.detail_links = []
        self._seen_links = set()

    def handle_starttag(self, tag, attrs):
        attr = dict(attrs)
        if tag == "input" and attr.get("type") == "hidden":
            name = attr.get("name", "")
            value = attr.get("value", "")
            if name:
                self.hidden_inputs.append((name, value))
        elif tag == "a":
            href = attr.get("href", "")
            if "SeekJorDetail" in href:
                full = urljoin(self.base_url, href)
                if full not in self._seen_links:
                    self._seen_links.add(full)
                    self.detail_links.append(full)


class DetailPageParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.title = ""
        self.pairs = {}
        self._capture_tag = None
        self._buf = []
        self._last_header = ""

    def handle_starttag(self, tag, attrs):
        if tag in ("h1", "h2", "h3", "th", "td", "dt", "dd"):
            self._capture_tag = tag
            self._buf = []

    def handle_endtag(self, tag):
        if self._capture_tag == tag:
            text = " ".join("".join(self._buf).split())
            if text:
                if tag in ("h1", "h2", "h3") and not self.title and "JREC-IN" not in text:
                    self.title = text
                elif tag in ("th", "dt"):
                    self._last_header = text
                elif tag in ("td", "dd") and self._last_header:
                    self.pairs[self._last_header] = text
                    self._last_header = ""
            self._capture_tag = None
            self._buf = []

    def handle_data(self, data):
        if self._capture_tag:
            self._buf.append(data)


def create_session_opener():
    jar = http.cookiejar.CookieJar()
    opener = build_opener(HTTPCookieProcessor(jar))
    opener.addheaders = [
        ("User-Agent", USER_AGENT),
        ("Accept", "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"),
        ("Accept-Language", "ja,en-US;q=0.9,en;q=0.8"),
    ]
    return opener


def decode_bytes(raw: bytes) -> str:
    for enc in ("utf-8", "cp932", "euc-jp"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def fetch(opener, url: str, post_data: list[tuple[str, str]] | None = None, referer: str = "") -> str:
    headers = {}
    if referer:
        headers["Referer"] = referer
    if post_data is not None:
        encoded = urlencode(post_data).encode("utf-8")
        headers["Content-Type"] = "application/x-www-form-urlencoded"
        req = Request(url, data=encoded, headers=headers)
    else:
        req = Request(url, headers=headers)
    with opener.open(req, timeout=25) as resp:
        return decode_bytes(resp.read())


def pick_field(pairs: dict, keywords: list[str], default: str = "N/A") -> str:
    for header, value in pairs.items():
        if any(kw in header for kw in keywords):
            return value
    return default


def resolve_selection(items: list[dict], raw_input: str, selected_labels: list[str]) -> list[tuple[str, str]]:
    if not raw_input:
        return []
    chosen = []
    for token in raw_input.split(","):
        token = token.strip()
        if not token:
            continue
        if token.isdigit():
            idx = int(token) - 1
            if 0 <= idx < len(items):
                chosen.append((items[idx]["param"], items[idx]["value"]))
                selected_labels.append(items[idx]["label"])
                continue
        for item in items:
            if token == item["value"] or token.lower() in item["label"].lower():
                chosen.append((item["param"], item["value"]))
                selected_labels.append(item["label"])
                break
    return chosen


def extract_detail_links_from_html(html: str, base_url: str) -> list[str]:
    parser = FormAndLinksParser(base_url)
    parser.feed(html)
    links = list(parser.detail_links)
    # Also scan raw HTML/JS attributes in case detail URLs appear in data-href or onclick
    for match in re.findall(r'["\']([^"\']*SeekJorDetail[^"\']*)["\']', html):
        full = urljoin(base_url, match.replace("&amp;", "&"))
        if full not in links:
            links.append(full)
    return links


def main():
    Path("data").mkdir(exist_ok=True)
    Path("data/options.json").write_text(
        json.dumps(CATALOG_OPTIONS, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    non_interactive = os.getenv("GITHUB_ACTIONS") == "true"
    if non_interactive:
        job_raw = os.getenv("CRAWL_JOB_TYPE", "").strip()
        loc_raw = os.getenv("CRAWL_LOCATION", "").strip()
        field_raw = os.getenv("CRAWL_RESEARCH_FIELD", "").strip()
        max_jobs_raw = os.getenv("CRAWL_MAX_JOBS", "10").strip()
    else:
        job_raw = input("職種 numbers/keywords (Enter = all): ").strip()
        loc_raw = input("勤務地 numbers/keywords (Enter = all): ").strip()
        field_raw = input("研究分野 numbers/keywords (Enter = all): ").strip()
        max_jobs_raw = input("Max job postings to fetch (default 10): ").strip()

    params = []
    chosen_job_labels = []
    chosen_loc_labels = []
    chosen_field_labels = []

    params.extend(resolve_selection(CATALOG_OPTIONS["job_type"], job_raw, chosen_job_labels))
    params.extend(resolve_selection(CATALOG_OPTIONS["location"], loc_raw, chosen_loc_labels))
    params.extend(resolve_selection(CATALOG_OPTIONS["research_field"], field_raw, chosen_field_labels))

    max_jobs = int(max_jobs_raw) if max_jobs_raw.isdigit() else 10

    opener = create_session_opener()
    print(f"Step 1: Establishing session at {TARGET_SITE_URL} ...")
    top_html = fetch(opener, TARGET_SITE_URL)
    top_parser = FormAndLinksParser(TARGET_SITE_URL)
    top_parser.feed(top_html)
    print(f"Captured {len(top_parser.hidden_inputs)} hidden form tokens from SeekTop.")

    # Try GET first with session cookie, then fallback to POST with hidden tokens if needed
    get_query = [("fn", "0"), ("ln", "0")] + params
    search_url = f"{SEARCH_ENDPOINT}?{urlencode(get_query)}"
    print(f"Step 2: Requesting search results -> {search_url}")
    results_html = fetch(opener, search_url, referer=TARGET_SITE_URL)
    detail_urls = extract_detail_links_from_html(results_html, search_url)

    if not detail_urls:
        print("GET returned 0 links; retrying with session POST payload...")
        post_payload = list(top_parser.hidden_inputs) + get_query
        results_html = fetch(opener, SEARCH_ENDPOINT, post_data=post_payload, referer=TARGET_SITE_URL)
        detail_urls = extract_detail_links_from_html(results_html, SEARCH_ENDPOINT)

    print(f"Found {len(detail_urls)} detail links in search response.")
    if not detail_urls:
        snippet = " ".join(re.sub(r"<[^>]+>", " ", results_html).split())[:300]
        print(f"Diagnostic snippet from response: {snippet}")

    target_urls = detail_urls[:max_jobs]
    records = []
    for idx, url in enumerate(target_urls, start=1):
        print(f"  [{idx}/{len(target_urls)}] {url}")
        detail_html = fetch(opener, url, referer=search_url)
        dp = DetailPageParser()
        dp.feed(detail_html)

        job_type_val = pick_field(dp.pairs, ["職種", "Job type"])
        if job_type_val == "N/A" and chosen_job_labels:
            job_type_val = ", ".join(chosen_job_labels)

        loc_val = pick_field(dp.pairs, ["勤務地", "Work location"])
        if loc_val == "N/A" and chosen_loc_labels:
            loc_val = ", ".join(chosen_loc_labels)

        field_val = pick_field(dp.pairs, ["研究分野", "Research field"])
        if field_val == "N/A" and chosen_field_labels:
            field_val = ", ".join(chosen_field_labels)

        records.append({
            "title": dp.title or f"Posting #{idx}",
            "institution": pick_field(dp.pairs, ["機関名", "大学名", "Institution"]),
            "job_type": job_type_val,
            "location": loc_val,
            "research_field": field_val,
            "salary": pick_field(dp.pairs, ["給与", "年収", "Salary"]),
            "conditions": pick_field(dp.pairs, ["勤務形態", "待遇", "条件", "Employment status"]),
            "requirements": pick_field(dp.pairs, ["応募資格", "Qualifications"]),
            "url": url,
        })
        time.sleep(0.5)

    payload = {
        "source_site": TARGET_SITE_URL,
        "search_url": search_url,
        "jobs": records,
    }
    Path("data/jobs.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    fieldnames = [
        "title", "institution", "job_type", "location", "research_field",
        "salary", "conditions", "requirements", "url",
    ]
    with Path("data/jobs.csv").open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(records)

    print(f"Saved {len(records)} jobs to data/jobs.json and data/jobs.csv.")


if __name__ == "__main__":
    main()
