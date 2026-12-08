import csv
import json
import os
import time
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlencode, urljoin
from urllib.request import Request, urlopen

TARGET_SITE_URL = "https://jrecin.jst.go.jp/seek/SeekTop"
SEARCH_ENDPOINT = "https://jrecin.jst.go.jp/seek/SeekJorSearch"
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) JuniorHighCrawler/1.0"

FALLBACK_OPTIONS = {
    "job_type": [
        {"label": "教授 (Professor)", "param": "jobkind", "value": "00001"},
        {"label": "准教授 (Associate Professor)", "param": "jobkind", "value": "00002"},
        {"label": "講師 (Lecturer)", "param": "jobkind", "value": "00003"},
        {"label": "助教 (Assistant Professor)", "param": "jobkind", "value": "00004"},
        {"label": "研究員・ポスドク (Researcher / Postdoc)", "param": "jobkind", "value": "00005"},
    ],
    "location": [
        {"label": "北海道 (Hokkaido)", "param": "prefecture", "value": "00001"},
        {"label": "宮城県 (Miyagi)", "param": "prefecture", "value": "00004"},
        {"label": "茨城県 (Ibaraki)", "param": "prefecture", "value": "00008"},
        {"label": "東京都 (Tokyo)", "param": "prefecture", "value": "00013"},
        {"label": "神奈川県 (Kanagawa)", "param": "prefecture", "value": "00014"},
        {"label": "愛知県 (Aichi)", "param": "prefecture", "value": "00023"},
        {"label": "京都府 (Kyoto)", "param": "prefecture", "value": "00026"},
        {"label": "大阪府 (Osaka)", "param": "prefecture", "value": "00027"},
        {"label": "兵庫県 (Hyogo)", "param": "prefecture", "value": "00028"},
        {"label": "福岡県 (Fukuoka)", "param": "prefecture", "value": "00040"},
    ],
    "research_field": [
        {"label": "人文学・社会科学 (Humanities & Social Sciences)", "param": "bg", "value": "00001"},
        {"label": "理工学 (Science & Engineering)", "param": "bg", "value": "00002"},
        {"label": "情報学 (Informatics)", "param": "bg", "value": "00003"},
        {"label": "生命科学・医学 (Life Sciences & Medicine)", "param": "bg", "value": "00004"},
        {"label": "農学・環境学 (Agriculture & Environmental Studies)", "param": "bg", "value": "00005"},
    ],
}


class OptionExtractor(HTMLParser):
    def __init__(self):
        super().__init__()
        self.inputs = {}
        self.labels = {}
        self._current_for = None
        self._buf = []

    def handle_starttag(self, tag, attrs):
        attr = dict(attrs)
        if tag == "input" and attr.get("type") == "checkbox":
            input_id = attr.get("id", "")
            name = attr.get("name", "")
            value = attr.get("value", "")
            if input_id and name and value:
                self.inputs[input_id] = {"name": name, "value": value}
        elif tag == "label":
            for_id = attr.get("for")
            if for_id:
                self._current_for = for_id
                self._buf = []

    def handle_endtag(self, tag):
        if tag == "label" and self._current_for:
            text = " ".join("".join(self._buf).split())
            if text:
                self.labels[self._current_for] = text
            self._current_for = None
            self._buf = []

    def handle_data(self, data):
        if self._current_for:
            self._buf.append(data)

    def extract(self) -> dict:
        grouped = {"job_type": [], "location": [], "research_field": []}
        seen = {"job_type": set(), "location": set(), "research_field": set()}

        for input_id, info in self.inputs.items():
            label = self.labels.get(input_id, "").strip()
            if not label:
                continue
            name_l = info["name"].lower()
            bucket = None
            if "jobkind" in name_l:
                bucket = "job_type"
            elif "prefecture" in name_l or "area" in name_l:
                bucket = "location"
            elif "field" in name_l or "bg" in name_l or "sm" in name_l:
                bucket = "research_field"

            if bucket:
                key = (label, info["name"], info["value"])
                if key not in seen[bucket]:
                    seen[bucket].add(key)
                    grouped[bucket].append(
                        {"label": label, "param": info["name"], "value": info["value"]}
                    )

        for bucket, defaults in FALLBACK_OPTIONS.items():
            if not grouped[bucket]:
                grouped[bucket] = defaults
        return grouped


class SearchResultsParser(HTMLParser):
    def __init__(self, base_url: str):
        super().__init__()
        self.base_url = base_url
        self.links = []
        self._seen = set()

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            href = dict(attrs).get("href", "")
            if "SeekJorDetail" in href:
                full_url = urljoin(self.base_url, href)
                if full_url not in self._seen:
                    self._seen.add(full_url)
                    self.links.append(full_url)


class DetailPageParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.title = ""
        self.pairs = {}
        self._capture_tag = None
        self._buf = []
        self._last_header = ""

    def handle_starttag(self, tag, attrs):
        if tag in ("h1", "h2", "th", "td", "dt", "dd"):
            self._capture_tag = tag
            self._buf = []

    def handle_endtag(self, tag):
        if self._capture_tag == tag:
            text = " ".join("".join(self._buf).split())
            if text:
                if tag in ("h1", "h2") and not self.title:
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


def fetch_html(url: str) -> str:
    req = Request(url, headers={"User-Agent": USER_AGENT})
    with urlopen(req, timeout=25) as resp:
        raw = resp.read()
    for enc in ("utf-8", "cp932", "euc-jp"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def pick_field(pairs: dict, keywords: list[str], default: str = "N/A") -> str:
    for header, value in pairs.items():
        if any(kw in header for kw in keywords):
            return value
    return default


def build_search_url(params_list: list[tuple[str, str]]) -> str:
    query = [("fn", "0"), ("ln", "0")] + params_list
    return f"{SEARCH_ENDPOINT}?{urlencode(query)}"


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
        # Also allow matching by code (e.g., 00013) or label substring (e.g., Tokyo / 助教)
        for item in items:
            if token == item["value"] or token.lower() in item["label"].lower():
                chosen.append((item["param"], item["value"]))
                selected_labels.append(item["label"])
                break
    return chosen


def main():
    Path("data").mkdir(exist_ok=True)
    print(f"Fetching options from {TARGET_SITE_URL} ...")
    top_html = fetch_html(TARGET_SITE_URL)
    opt_parser = OptionExtractor()
    opt_parser.feed(top_html)
    options = opt_parser.extract()

    Path("data/options.json").write_text(
        json.dumps(options, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    non_interactive = os.getenv("GITHUB_ACTIONS") == "true"

    if non_interactive:
        job_raw = os.getenv("CRAWL_JOB_TYPE", "").strip()
        loc_raw = os.getenv("CRAWL_LOCATION", "").strip()
        field_raw = os.getenv("CRAWL_RESEARCH_FIELD", "").strip()
        max_jobs_raw = os.getenv("CRAWL_MAX_JOBS", "10").strip()
    else:
        for title, items in [
            ("職種 (Position)", options["job_type"]),
            ("勤務地 (Location)", options["location"]),
            ("研究分野 (Research Field)", options["research_field"]),
        ]:
            print(f"\n=== {title} ===")
            for i, item in enumerate(items, start=1):
                print(f"  {i:2d}. {item['label']} ({item['param']}={item['value']})")
        job_raw = input("\n職種 numbers/keywords (Enter = all): ").strip()
        loc_raw = input("勤務地 numbers/keywords (Enter = all): ").strip()
        field_raw = input("研究分野 numbers/keywords (Enter = all): ").strip()
        max_jobs_raw = input("Max job postings to fetch (default 10): ").strip()

    params = []
    chosen_job_labels = []
    chosen_loc_labels = []
    chosen_field_labels = []

    params.extend(resolve_selection(options["job_type"], job_raw, chosen_job_labels))
    params.extend(resolve_selection(options["location"], loc_raw, chosen_loc_labels))
    params.extend(resolve_selection(options["research_field"], field_raw, chosen_field_labels))

    max_jobs = int(max_jobs_raw) if max_jobs_raw.isdigit() else 10
    search_url = build_search_url(params)
    print(f"Searching: {search_url}")

    results_html = fetch_html(search_url)
    res_parser = SearchResultsParser(search_url)
    res_parser.feed(results_html)
    detail_urls = res_parser.links[:max_jobs]
    print(f"Found {len(res_parser.links)} postings; fetching {len(detail_urls)} detail pages...")

    records = []
    for idx, url in enumerate(detail_urls, start=1):
        print(f"  [{idx}/{len(detail_urls)}] {url}")
        detail_html = fetch_html(url)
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
