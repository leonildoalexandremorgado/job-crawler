import csv
import json
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen


class _SimpleHTMLTableParser(HTMLParser):
    """Extracts text blocks and table/definition rows using Python's built-in parser."""

    def __init__(self):
        super().__init__()
        self.in_target = False
        self.current_tag = None
        self.rows = []
        self._buf = []

    def handle_starttag(self, tag, attrs):
        if tag in ("th", "td", "dt", "dd", "h2", "h3", "a", "li", "p"):
            self.in_target = True
            self.current_tag = tag
            self._buf = []

    def handle_endtag(self, tag):
        if self.in_target and tag == self.current_tag:
            text = " ".join("".join(self._buf).split())
            if text:
                self.rows.append((tag, text))
            self.in_target = False
            self.current_tag = None
            self._buf = []

    def handle_data(self, data):
        if self.in_target:
            self._buf.append(data)


def build_search_url(base_url: str, job_type: str = "", location: str = "", research_field: str = "") -> str:
    """Appends non-empty query parameters to a sandbox URL."""
    params = {}
    if job_type:
        params["job_type"] = job_type
    if location:
        params["location"] = location
    if research_field:
        params["research_field"] = research_field
    if not params:
        return base_url
    sep = "&" if "?" in base_url else "?"
    return f"{base_url}{sep}{urlencode(params)}"


def fetch_page_html(url: str) -> str:
    """Fetches HTML using only Python's standard library."""
    req = Request(url, headers={"User-Agent": "Mozilla/5.0 (JuniorHighSandboxCrawler/1.0)"})
    with urlopen(req, timeout=15) as resp:
        raw = resp.read()
    for enc in ("utf-8", "cp932", "euc-jp", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def parse_jobs_from_html(html: str, source_url: str, filters: dict) -> list[dict]:
    """
    Parses extracted text pairs into structured job records.
    Students can adjust field keywords here for a new sandbox site.
    """
    parser = _SimpleHTMLTableParser()
    parser.feed(html)

    records = []
    current = {
        "title": "Sandbox Job Posting",
        "institution": "University Sandbox",
        "job_type": filters.get("job_type") or "General",
        "location": filters.get("location") or "Japan",
        "research_field": filters.get("research_field") or "Interdisciplinary",
        "salary": "See posting details",
        "conditions": "See posting details",
        "requirements": "See posting details",
        "url": source_url,
    }

    label_map = {
        "institution": ("機関名", "大学名", "institution", "university"),
        "salary": ("給与", "年収", "salary"),
        "conditions": ("勤務形態", "待遇", "条件", "conditions"),
        "requirements": ("応募資格", "資格", "requirements"),
    }

    last_header = ""
    for tag, text in parser.rows:
        if tag in ("th", "dt"):
            last_header = text.lower()
        elif tag in ("td", "dd") and last_header:
            for field, keys in label_map.items():
                if any(k.lower() in last_header for k in keys):
                    current[field] = text
            last_header = ""
        elif tag in ("h2", "h3") and len(text) > 3:
            if current.get("_has_data"):
                current.pop("_has_data", None)
                records.append(current)
                current = {
                    "title": text,
                    "institution": "University Sandbox",
                    "job_type": filters.get("job_type") or "General",
                    "location": filters.get("location") or "Japan",
                    "research_field": filters.get("research_field") or "Interdisciplinary",
                    "salary": "See posting details",
                    "conditions": "See posting details",
                    "requirements": "See posting details",
                    "url": source_url,
                }
            else:
                current["title"] = text
            current["_has_data"] = True

    current.pop("_has_data", None)
    if not records:
        records.append(current)
    return records


def save_outputs(records: list[dict], json_path: str = "data/jobs.json", csv_path: str = "data/jobs.csv") -> None:
    out_json = Path(json_path)
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")

    out_csv = Path(csv_path)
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
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(records)


def main():
    print("=== Sandbox Job Crawler (Zero Dependencies) ===")
    base_url = input("Enter sandbox URL: ").strip()
    job_type = input("Job Type / 職種 (optional, press Enter to skip): ").strip()
    location = input("Location / 勤務地 (optional, press Enter to skip): ").strip()
    research_field = input("Research Field / 研究分野 (optional, press Enter to skip): ").strip()

    target_url = build_search_url(base_url, job_type, location, research_field)
    print(f"Fetching: {target_url}")

    html = fetch_page_html(target_url)
    records = parse_jobs_from_html(
        html,
        source_url=target_url,
        filters={
            "job_type": job_type,
            "location": location,
            "research_field": research_field,
        },
    )
    save_outputs(records)
    print(f"Saved {len(records)} record(s) to data/jobs.json and data/jobs.csv")


if __name__ == "__main__":
    main()
