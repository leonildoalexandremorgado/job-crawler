# Sandbox Job Crawler

A simple crawler and dashboard for viewing university job postings by **職種 (Job Category)**, **勤務地 (Location)**, and **研究分野 (Research Field)**.

## How It Works
1. Run `crawler.py` with Python (no extra packages required) to fetch a sandbox page and update `data/jobs.json`.
2. Commit `data/jobs.json` to GitHub.
3. Open your GitHub Pages link (`index.html`) to toggle filters and download results as a CSV.

## Adapting to Another Sandbox Site
- Update the field keywords inside `parse_jobs_from_html()` in `crawler.py` if the new sandbox site uses different labels for institution, salary, conditions, or requirements.
- Commit your updated `data/jobs.json` and check your GitHub Pages dashboard.
