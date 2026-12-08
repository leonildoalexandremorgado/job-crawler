import csv
import json
import re
import time
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlencode, urljoin
from urllib.request import Request, urlopen

TARGET_SITE_URL = "https://jrecin.jst.go.jp/seek/SeekTop"
SEARCH_ENDPOINT = "https://jrecin.jst.go.jp/seek/SeekJorSearch"
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) SandboxCourseCrawler/1.0"


class OptionExtractor(HTMLParser):
    """Extracts <input type='checkbox'> options and adjacent <label> text from SeekTop."""

    def __init__(self):
        super().__init__()
        self.inputs = {}        # id -> {"name": ..., "value": ...}
        self.labels = {}        # for_id -> text
        self._current_for = None
        self._buf = []

    def handle_starttag(self, tag, attrs):
        attr_dict = dict(attrs)
        if tag == "input" and attr_dict.get("type") == "checkbox":
            input_id = attr_dict.get("id", "")
            name = attr_dict.get("name", "")
            value = attr_dict.get("value", "")
            if input_id and name and value:
                self.inputs[input_id] = {"name": name, "value": value}
        elif tag == "label":
            for_id = attr_dict.get("for")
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

    def get_grouped_options(self) -> dict:
        grouped = {"job_type": [], "location": [], "research_field": []}
        for input_id, info in self.inputs.items():
            label = self.labels.get(input_id, "").strip()
            if not label:
                continue
            name = info["name"].lower()
            entry = {"label": label, "param": info["name"], "value": info["value"]}
            if "jobkind" in name:
                grouped["job_type"].append(entry)
            elif "prefecture" in name or "area" in name:
                grouped["location"].append(entry)
            elif "field" in name or "bg" in name or "sm" in name:
                grouped["research_field"].append(entry)
        return grouped


class SearchResultsParser(HTMLParser):
    """Extracts detail page links (SeekJorDetail) from SeekJorSearch HTML."""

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
    """Extracts title and <th>/<td> or <dt>/<dd> key-value pairs from a SeekJorDetail page."""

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
    with urlopen(req, timeout=20) as resp:
        raw = resp.read()
    for encoding in ("utf-8", "cp932", "euc-jp"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def pick_field(pairs: dict, keywords: list[str], default: str = "N/A") -> str:
    for header, value in pairs.items():
        if any(kw in header for kw in keywords):
            return value
    return default


def build_search_url(params_list: list[tuple[str, str]]) -> str:
    base_params = [("fn", "0"), ("ln", "0")] + params_list
    return f"{SEARCH_ENDPOINT}?{urlencode(base_params)}"


def prompt_selection(title: str, items: list[dict]) -> list[tuple[str, str]]:
    if not items:
        return []
    print(f"\n--- {title} ---")
    for idx, item in enumerate(items[:25], start=1):
        print(f"  {idx}. {item['label']} ({item['param']}={item['value']})")
    raw = input("Enter numbers separated by commas (or press Enter for all): ").strip()
    if not raw:
        return []
    chosen = []
    for part in raw.split(","):
        part = part.strip()
        if part.isdigit():
            i = int(part) - 1
            if 0 <= i < len(items[:25]):
                chosen.append((items[i]["param"], items[i]["value"]))
    return chosen


def main():
    print(f"Target Website: {TARGET_SITE_URL}")
    print("Step 1: Reading built-in search parameters from SeekTop...")
    top_html = fetch_html(TARGET_SITE_URL)

    opt_parser = OptionExtractor()
    opt_parser.feed(top_html)
    options = opt_parser.get_grouped_options()

    selected_params = []
    selected_params.extend(prompt_selection("職種 (Job Category)", options["job_type"]))
    selected_params.extend(prompt_selection("勤務地 (Location)", options["location"]))

    # Optional keyword/code filter for 研究分野 (since its tree loads dynamically via JS)
    field_code = input("\nOptional Research Field code (e.g., 00001) or press Enter to skip: ").strip()
    if field_code:
        selected_params.append(("bg", field_code))

    max_jobs_raw = input("Max job postings to fetch (default 10): ").strip()
    max_jobs = int(max_jobs_raw) if max_jobs_raw.isdigit() else 10

    search_url = build_search_url(selected_params)
    print(f"\nStep 2: Crawling search results -> {search_url}")
    results_html = fetch_html(search_url)

    res_parser = SearchResultsParser(search_url)
    res_parser.feed(results_html)
    detail_urls = res_parser.links[:max_jobs]
    print(f"Found {len(res_parser.links)} postings; fetching details for {len(detail_urls)}...")

    records = []
    for idx, d_url in enumerate(detail_urls, start=1):
        print(f"  [{idx}/{len(detail_urls)}] {d_url}")
        detail_html = fetch_html(d_url)
        dp = DetailPageParser()
        dp.feed(detail_html)

        record = {
            "title": dp.title or f"Job Posting #{idx}",
            "institution": pick_field(dp.pairs, ["機関名", "大学名", "Institution"]),
            "job_type": pick_field(dp.pairs, ["職種", "Job type"]),
            "location": pick_field(dp.pairs, ["勤務地", "Work location"]),
            "research_field": pick_field(dp.pairs, ["研究分野", "Research field"]),
            "salary": pick_field(dp.pairs, ["給与", "年収", "Salary"]),
            "conditions": pick_field(dp.pairs, ["勤務形態", "待遇", "条件", "Employment status"]),
            "requirements": pick_field(dp.pairs, ["応募資格", "Qualifications"]),
            "url": d_url,
        }
        records.append(record)
        time.sleep(0.5)  # Polite pause between requests

    # Save JSON (used by index.html on GitHub Pages) and CSV
    out_json = Path("data/jobs.json")
    out_json.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "source_site": TARGET_SITE_URL,
        "search_url": search_url,
        "jobs": records,
    }
    out_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    out_csv = Path("data/jobs.csv")
    fieldnames = [
        "title",
        "institution",
        "job_type",
        "location",
        "research_field",
        "salary",
        "conditions",
        "requirements",
        "url",
    ]
    with out_csv.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(records)

    print(f"\nDone! Saved {len(records)} jobs to data/jobs.json and data/jobs.csv.")


if __name__ == "__main__":
    main()
