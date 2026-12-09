"""
JREC-IN Job Crawler  (zero dependencies - Python standard library only)

What it does
  1. Builds a search URL from the 職種 (job type) and 勤務地 (location) you choose.
  2. Downloads ONE page of search results (10, 20 or 50 postings - your choice).
  3. Reads the details of every posting directly from that page.
  4. Saves data/options.json, data/jobs.json and data/jobs.csv.

Run it:
  - On your computer:   python crawler.py
  - In GitHub Actions:  it reads CRAWL_* environment variables instead of asking questions.

NOTE: JREC-IN refuses searches with no conditions, so you must choose at least one
職種 or 勤務地.

PLEASE READ: JREC-IN's terms of use forbid downloading large amounts of data by
automated means. That is why this tool makes ONE request per run and never keeps more
than 50 postings. Do not loop it to download everything. For classroom use, ask JST
(jrecinportal@jst.go.jp) first, or point TARGET_SITE_URL / SEARCH_ENDPOINT at your
own sandbox copy of the site.
"""

import csv
import json
import os
import re
import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

TARGET_SITE_URL = "https://jrecin.jst.go.jp/seek/SeekTop"
SEARCH_ENDPOINT = "https://jrecin.jst.go.jp/seek/SeekJorSearch"
DETAIL_URL = "https://jrecin.jst.go.jp/seek/SeekJorDetail?id="
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)

# One request per run, at most this many postings (see the note at the top).
MAX_POSTINGS_PER_RUN = 50
PAGE_SIZES = (10, 20, 50)  # the page sizes the site itself offers (表示件数)

# ---------------------------------------------------------------------------
# Search options. These codes were copied from the real SeekTop page
# (the links under 職種から探す / 勤務地から探す).
# 研究分野 (research field) is left empty on purpose: its list is built by
# JavaScript and its URL parameter has not been found yet. See README.
# ---------------------------------------------------------------------------
def _job(label, value):
    return {"label": label, "param": "jobkind", "value": value}


def _area(label, value):
    return {"label": label, "param": "area", "value": value}


def _pref(label, value):
    return {"label": label, "param": "prefecture", "value": value}


OPTIONS = {
    "job_type": [
        _job("機関の長相当 (Head of institution)", "00011"),
        _job("教授相当 (Professor)", "00012"),
        _job("准教授相当 (Associate Professor)", "00022"),
        _job("講師相当 (Lecturer)", "00023"),
        _job("助教相当 (Assistant Professor)", "00014"),
        _job("研究員・ポスドク相当 (Researcher / Postdoc)", "00015"),
        _job("非常勤講師相当 (Part-time Lecturer)", "00016"),
        _job("研究・教育補助者相当 (Research / Teaching Assistant)", "00017"),
        _job("研究管理者相当 (Research Administrator)", "00018"),
        _job("研究開発・技術者相当 (R&D / Engineer)", "00019"),
        _job("専門学校・小中高等の教員相当 (Vocational / K-12 Teacher)", "00020"),
        _job("コミュニケーター相当 (Communicator)", "00021"),
        _job("主任研究員相当 (Senior Researcher)", "00024"),
        _job("企画系管理職（民間企業） (Planning manager, company)", "00025"),
        _job("技術系管理職（民間企業） (Technical manager, company)", "00026"),
        _job("営業系管理職（民間企業） (Sales manager, company)", "00027"),
        _job("事務系管理職（民間企業） (Office manager, company)", "00028"),
        _job("企画系スタッフ（民間企業） (Planning staff, company)", "00029"),
        _job("技術系スタッフ（民間企業） (Technical staff, company)", "00030"),
        _job("営業系スタッフ（民間企業） (Sales staff, company)", "00031"),
        _job("その他スタッフ（民間企業） (Other staff, company)", "00033"),
        _job("その他 (Other)", "99999"),
    ],
    "location": [
        _area("北海道 (Hokkaido)", "00001"),
        _area("東北 (Tohoku region)", "00002"),
        _pref("青森県 (Aomori)", "00002"),
        _pref("岩手県 (Iwate)", "00003"),
        _pref("宮城県 (Miyagi)", "00004"),
        _pref("秋田県 (Akita)", "00005"),
        _pref("山形県 (Yamagata)", "00006"),
        _pref("福島県 (Fukushima)", "00007"),
        _area("関東 (Kanto region)", "00003"),
        _pref("茨城県 (Ibaraki)", "00008"),
        _pref("栃木県 (Tochigi)", "00009"),
        _pref("群馬県 (Gunma)", "00010"),
        _pref("埼玉県 (Saitama)", "00011"),
        _pref("千葉県 (Chiba)", "00012"),
        _pref("東京都 (Tokyo)", "00013"),
        _pref("神奈川県 (Kanagawa)", "00014"),
        _area("北陸・甲信越 (Hokuriku-Koshinetsu region)", "00004"),
        _pref("新潟県 (Niigata)", "00015"),
        _pref("富山県 (Toyama)", "00016"),
        _pref("石川県 (Ishikawa)", "00017"),
        _pref("福井県 (Fukui)", "00018"),
        _pref("山梨県 (Yamanashi)", "00019"),
        _pref("長野県 (Nagano)", "00020"),
        _area("東海 (Tokai region)", "00005"),
        _pref("岐阜県 (Gifu)", "00021"),
        _pref("静岡県 (Shizuoka)", "00022"),
        _pref("愛知県 (Aichi)", "00023"),
        _pref("三重県 (Mie)", "00024"),
        _area("近畿 (Kinki region)", "00006"),
        _pref("滋賀県 (Shiga)", "00025"),
        _pref("京都府 (Kyoto)", "00026"),
        _pref("大阪府 (Osaka)", "00027"),
        _pref("兵庫県 (Hyogo)", "00028"),
        _pref("奈良県 (Nara)", "00029"),
        _pref("和歌山県 (Wakayama)", "00030"),
        _area("中国 (Chugoku region)", "00007"),
        _pref("鳥取県 (Tottori)", "00031"),
        _pref("島根県 (Shimane)", "00032"),
        _pref("岡山県 (Okayama)", "00033"),
        _pref("広島県 (Hiroshima)", "00034"),
        _pref("山口県 (Yamaguchi)", "00035"),
        _area("四国 (Shikoku region)", "00008"),
        _pref("徳島県 (Tokushima)", "00036"),
        _pref("香川県 (Kagawa)", "00037"),
        _pref("愛媛県 (Ehime)", "00038"),
        _pref("高知県 (Kochi)", "00039"),
        _area("九州・沖縄 (Kyushu-Okinawa region)", "00009"),
        _pref("福岡県 (Fukuoka)", "00040"),
        _pref("佐賀県 (Saga)", "00041"),
        _pref("長崎県 (Nagasaki)", "00042"),
        _pref("熊本県 (Kumamoto)", "00043"),
        _pref("大分県 (Oita)", "00044"),
        _pref("宮崎県 (Miyazaki)", "00045"),
        _pref("鹿児島県 (Kagoshima)", "00046"),
        _pref("沖縄県 (Okinawa)", "00047"),
        _area("その他 (Other)", "99999"),
    ],
    "research_field": [],
}

# ---------------------------------------------------------------------------
# Reading the results page
# ---------------------------------------------------------------------------
BLOCK_TAGS = {
    "p", "div", "li", "ul", "ol", "dl", "dt", "dd", "tr", "td", "th", "table",
    "section", "article", "header", "footer", "br",
    "h1", "h2", "h3", "h4", "h5", "h6",
}
DETAIL_ID_RE = re.compile(r"SeekJorDetail\?id=([A-Za-z0-9]+)")
STATUS_RE = re.compile(r"(?:New|募集中|募集終了|締切間近)(?:\s+(?:New|募集中|募集終了|締切間近))*")
PAGER_RE = re.compile(r"[-–\d\s»«]+")
SEPARATOR_RE = re.compile(r"[-–|]+")
TOTAL_RE = re.compile(r"([\d,]+)\s*件中\s*([\d,]+)\s*[~〜～\-]\s*([\d,]+)\s*件を表示")
END_MARKERS = ("検索条件を変更する", "設立年", "外部リンク")

# Job-type names as they appear on result cards, e.g. "教授相当 : 正職員..."
_KIND_NAMES = sorted(
    {o["label"].split(" (")[0] for o in OPTIONS["job_type"]}, key=len, reverse=True
)
KIND_LINE_RE = re.compile(
    r"^(" + "|".join(re.escape(n) for n in _KIND_NAMES) + r"|その他\s*-\s*[^:：]+?)\s*[:：]\s*(.*)$"
)
FIELD_LINE_RE = re.compile(r"^研究分野\s*[:：]\s*(.*)$")


def clean(text):
    return " ".join(str(text).split())


def shorten(text, limit):
    text = clean(text)
    return text if len(text) <= limit else text[: limit - 1] + "…"


class ResultsParser(HTMLParser):
    """Turns the page into a stream of text lines and posting links."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.items = []  # ("text", str) | ("nl",) | ("link", job_id, title)
        self._skip = 0
        self._link_id = None
        self._link_buf = []

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self._skip += 1
            return
        if tag == "a":
            m = DETAIL_ID_RE.search(dict(attrs).get("href") or "")
            if m:
                self._link_id = m.group(1)
                self._link_buf = []
            return
        if tag in BLOCK_TAGS:
            self.items.append(("nl",))

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self._skip = max(0, self._skip - 1)
            return
        if tag == "a" and self._link_id:
            self.items.append(("link", self._link_id, clean("".join(self._link_buf))))
            self._link_id = None
            return
        if tag in BLOCK_TAGS:
            self.items.append(("nl",))

    def handle_data(self, data):
        if self._skip:
            return
        if self._link_id:
            self._link_buf.append(data)
        else:
            self.items.append(("text", data))


def split_chunks(items):
    """
    Returns (links, chunks). chunks[0] is the text before the first posting link;
    chunks[i+1] is the text after link i (up to the next link).
    """
    links, chunks, buf = [], [[]], []

    def flush():
        line = clean("".join(buf))
        buf.clear()
        if line:
            chunks[-1].append(line)

    for item in items:
        if item[0] == "text":
            buf.append(item[1])
        elif item[0] == "nl":
            flush()
        else:
            flush()
            links.append((item[1], item[2]))
            chunks.append([])
    flush()
    return links, chunks


def split_head(lines):
    """
    Each posting on the page starts with a small header (status, 更新日, 勤務地 ...)
    that comes BEFORE its title. So the text after one title contains the body of
    that posting followed by the header of the next one. Split at the first 更新日.
    """
    for i, line in enumerate(lines):
        if "更新日" in line:
            return lines[:i], lines[i:]
    return lines, []


def clean_body(lines):
    out = []
    for line in lines:
        if any(marker in line for marker in END_MARKERS):
            break
        out.append(line)
    while out and (STATUS_RE.fullmatch(out[-1]) or PAGER_RE.fullmatch(out[-1])):
        out.pop()
    return out


def merge_colons(lines):
    """Some labels have their ':' on a separate line. Glue it back on."""
    merged = []
    for line in lines:
        if line in (":", "：") and merged:
            merged[-1] += " :"
        else:
            merged.append(line)
    return merged


def parse_card(title, body_lines, head_lines):
    lines = merge_colons(body_lines)

    first_is_label = bool(
        lines
        and (
            FIELD_LINE_RE.match(lines[0])
            or KIND_LINE_RE.match(lines[0])
            or lines[0] in ("業務内容", "給与", "応募資格")
        )
    )
    institution = "N/A" if (not lines or first_is_label) else lines[0]
    rest = lines if first_is_label else lines[1:]

    field_parts, kinds, salary_parts, req_parts = [], [], [], []
    mode = "pre"  # pre -> field -> kinds -> duty -> salary -> req
    for line in rest:
        m = FIELD_LINE_RE.match(line)
        if m:
            mode = "field"
            if m.group(1):
                field_parts.append(m.group(1))
            continue
        if line == "業務内容":
            mode = "duty"
            continue
        if line == "給与":
            mode = "salary"
            continue
        if line == "応募資格":
            mode = "req"
            continue

        if mode in ("pre", "field", "kinds"):
            k = KIND_LINE_RE.match(line)
            if k:
                mode = "kinds"
                kinds.append([clean(k.group(1)), [k.group(2)] if k.group(2) else []])
            elif mode == "kinds":
                if not SEPARATOR_RE.fullmatch(line):
                    kinds[-1][1].append(line)
            else:
                field_parts.append(line)
        elif mode == "salary":
            if not SEPARATOR_RE.fullmatch(line):
                salary_parts.append(line)
        elif mode == "req":
            if not SEPARATOR_RE.fullmatch(line):
                req_parts.append(line)
        # mode == "duty": job description is skipped to keep the data small

    # Conditions: keep each distinct employment description once
    condition_texts = []
    for _, details in kinds:
        text = " / ".join(clean(d) for d in details if clean(d))
        if text and text not in condition_texts:
            condition_texts.append(text)

    head_text = clean(" ".join(head_lines))
    loc = re.search(r"勤務地\s*[:：]\s*(.*?)\s*(?:公開開始日|$)", head_text)

    return {
        "title": title or "N/A",
        "institution": institution,
        "job_type": " | ".join(label for label, _ in kinds) or "N/A",
        "location": clean(loc.group(1)) if loc and loc.group(1) else "N/A",
        "research_field": clean(" ".join(field_parts)) or "N/A",
        "salary": shorten(" ".join(salary_parts).replace("職種共通", ""), 200) or "N/A",
        "conditions": " ; ".join(condition_texts) or "N/A",
        "requirements": shorten(" ".join(req_parts), 300) or "N/A",
    }


def parse_results(html):
    """Returns (list_of_job_dicts, total_matches_text)."""
    parser = ResultsParser()
    parser.feed(html)
    links, chunks = split_chunks(parser.items)

    page_text = " ".join(line for chunk in chunks for line in chunk)
    total = TOTAL_RE.search(page_text)
    total_text = f"{total.group(1)} 件中 {total.group(2)}~{total.group(3)} 件を表示" if total else ""

    splits = [split_head(chunk) for chunk in chunks]

    # The page lists every posting twice (a short view and a detailed view).
    # Keep whichever copy has the most information.
    best, order = {}, []
    for j, (job_id, title) in enumerate(links):
        body = clean_body(splits[j + 1][0])
        head = splits[j][1]
        score = len(" ".join(body))
        record = parse_card(title, body, head)
        record["url"] = DETAIL_URL + job_id
        if job_id not in best:
            order.append(job_id)
            best[job_id] = (score, record)
        elif score > best[job_id][0]:
            best[job_id] = (score, record)

    return [best[i][1] for i in order], total_text


# ---------------------------------------------------------------------------
# Choosing options and downloading
# ---------------------------------------------------------------------------
def resolve_selection(items, raw_input, chosen_labels):
    """Accepts item numbers (1-99), codes (00019), or keywords (山梨 / Yamanashi)."""
    params = []
    for token in (t.strip() for t in raw_input.split(",")):
        if not token:
            continue
        match = None
        for item in items:  # 1) exact code
            if token == item["value"]:
                match = item
                break
        if match is None and token.isdigit() and len(token) <= 2:  # 2) list number
            idx = int(token) - 1
            if 0 <= idx < len(items):
                match = items[idx]
        if match is None:  # 3) keyword inside the label
            for item in items:
                if token.lower() in item["label"].lower():
                    match = item
                    break
        if match is None:
            print(f"  (no match for '{token}', skipped)")
            continue
        pair = (match["param"], match["value"])
        if pair not in params:
            params.append(pair)
            chosen_labels.append(match["label"].split(" (")[0])
    return params


def to_int(text, default, low, high):
    text = str(text).strip()
    return min(high, max(low, int(text))) if text.isdigit() else default


def pick_page_size(wanted):
    for size in PAGE_SIZES:
        if wanted <= size:
            return size
    return PAGE_SIZES[-1]


def build_search_url(params, page=1, per_page=10):
    """Same URL shape the website itself uses: page=N and dispcount=10/20/50."""
    query = [("fn", "0"), ("dt", "2"), ("page", str(page)), ("sort", "0")]
    query += params + [("dispcount", str(per_page))]
    return f"{SEARCH_ENDPOINT}?{urlencode(query)}"


def fetch_html(url):
    req = Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept-Language": "ja,en-US;q=0.9,en;q=0.8",
            "Referer": TARGET_SITE_URL,
        },
    )
    with urlopen(req, timeout=30) as resp:
        raw = resp.read()
    for enc in ("utf-8", "cp932", "euc-jp"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def ask_questions():
    for title, key in (("職種 (Job type)", "job_type"), ("勤務地 (Location)", "location")):
        print(f"\n=== {title} ===")
        for i, item in enumerate(OPTIONS[key], start=1):
            print(f"  {i:2d}. {item['label']}")
    print("\nType numbers, codes or keywords separated by commas. Example: 山梨   or   2,5")
    job_raw = input("職種: ").strip()
    loc_raw = input("勤務地: ").strip()
    max_raw = input(f"How many postings? 10 / 20 / up to {MAX_POSTINGS_PER_RUN} (Enter = 10): ").strip()
    page_raw = input("Which page of results? (Enter = 1; page 2 = the next batch): ").strip()
    return job_raw, loc_raw, max_raw, page_raw


def main():
    data_dir = Path("data")
    data_dir.mkdir(exist_ok=True)
    (data_dir / "options.json").write_text(
        json.dumps(OPTIONS, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    if os.getenv("GITHUB_ACTIONS") == "true":
        job_raw = os.getenv("CRAWL_JOB_TYPE", "").strip()
        loc_raw = os.getenv("CRAWL_LOCATION", "").strip()
        max_raw = os.getenv("CRAWL_MAX_JOBS", "10")
        page_raw = os.getenv("CRAWL_PAGE", "1")
    else:
        job_raw, loc_raw, max_raw, page_raw = ask_questions()

    job_labels, loc_labels = [], []
    params = []
    params += resolve_selection(OPTIONS["job_type"], job_raw, job_labels)
    params += resolve_selection(OPTIONS["location"], loc_raw, loc_labels)

    if not params:
        sys.exit("Please choose at least one 職種 or 勤務地 (JREC-IN needs one search condition).")

    want = to_int(max_raw, 10, 1, MAX_POSTINGS_PER_RUN)
    page = to_int(page_raw, 1, 1, 1000)
    per_page = pick_page_size(want)
    search_url = build_search_url(params, page=page, per_page=per_page)
    print(f"\nSearching (page {page}, {per_page} per page, keeping {want}): {search_url}")
    try:
        html = fetch_html(search_url)
    except (HTTPError, URLError) as exc:
        sys.exit(f"Could not download the results page: {exc}")

    # Keep the raw page so you can open it and inspect it if parsing looks wrong
    (data_dir / "debug_results.html").write_text(html, encoding="utf-8")

    jobs, total_text = parse_results(html)
    jobs = jobs[:want]
    print(f"Page says: {total_text or '(count not found)'}")
    print(f"Kept {len(jobs)} postings.")

    if not jobs:
        preview = clean(re.sub(r"<[^>]+>", " ", html))[:400]
        print(f"Response preview: {preview}")
        sys.exit("No postings found - data files were NOT changed.")

    if loc_labels:
        for job in jobs:
            if job["location"] == "N/A":
                job["location"] = ", ".join(loc_labels)

    first = jobs[0]
    print("\nFirst posting, as parsed:")
    for key in ("title", "institution", "job_type", "location", "research_field", "salary", "conditions"):
        print(f"  {key}: {first[key]}")

    payload = {
        "source_site": TARGET_SITE_URL,
        "search_url": search_url,
        "total_matches": total_text,
        "jobs": jobs,
    }
    (data_dir / "jobs.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    fieldnames = [
        "title", "institution", "job_type", "location", "research_field",
        "salary", "conditions", "requirements", "url",
    ]
    with (data_dir / "jobs.csv").open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(jobs)

    print(f"\nSaved {len(jobs)} jobs to data/jobs.json and data/jobs.csv.")


if __name__ == "__main__":
    main()
