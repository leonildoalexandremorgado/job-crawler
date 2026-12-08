# JREC-IN SeekTop Base Crawler

Zero-dependency Python web crawler and GitHub Pages dashboard designed for first-time coders.

## Target Website
- `https://jrecin.jst.go.jp/seek/SeekTop`

## How to Run
1. Run `python crawler.py` (uses Python's built-in libraries only—no `pip install` needed).
2. Choose parameter numbers for **職種 (Job Category)** and **勤務地 (Location)** when prompted.
3. Commit the updated `data/jobs.json` file to GitHub.
4. Open your GitHub Pages link (`index.html`) to toggle filters and download results as CSV.

## Adapting to Another Website
- Change `TARGET_SITE_URL` and `SEARCH_ENDPOINT` at the top of `crawler.py`.
- Adjust the Japanese/English label keywords inside `pick_field()` to match the new site's detail table headers.
