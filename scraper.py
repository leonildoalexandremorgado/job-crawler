import time
from urllib.parse import urljoin
from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright


class SandboxJobCrawler:
    """
    Base-model crawler for modal-driven search portals (e.g., JREC-IN style).
    Students adapt the SELECTORS dictionary when moving to a new sandbox site.
    """

    # Centralized selectors make it easy for beginners to adapt to new sites
    SELECTORS = {
        "triggers": {
            "job_type": "text=職種",          # Button/trigger opening 職種 modal
            "location": "text=勤務地",        # Button/trigger opening 勤務地 modal
            "research_field": "text=研究分野", # Button/trigger opening 研究分野 modal
        },
        "modal_apply_btn": "button:has-text('設定する')",
        "modal_close_btn": "button:has-text('×'), .modal-close",
        "search_submit_btn": "button:has-text('検索'), input[type='submit'][value*='検索']",
        "result_cards": ".search-result-item, article.job-item, tr.result-row",
        "detail_link": "a[href*='SeekJorDetail'], a.job-title",
    }

    def __init__(self, base_url: str, headless: bool = True):
        self.base_url = base_url
        self.headless = headless

    def fetch_search_options(self) -> dict:
        """
        Opens the target URL, triggers each modal so JS/AJAX populates the DOM,
        and extracts available checkbox labels and values.
        """
        options = {"job_type": [], "location": [], "research_field": []}

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=self.headless)
            page = browser.new_page()
            page.goto(self.base_url, wait_until="networkidle")

            for category, trigger_selector in self.SELECTORS["triggers"].items():
                trigger = page.locator(trigger_selector).first
                if trigger.count() == 0:
                    continue

                trigger.click()
                # Wait briefly for AJAX-loaded trees (specifically 研究分野)
                page.wait_for_timeout(800)

                # Extract visible checkboxes inside the active modal
                checkboxes = page.locator("input[type='checkbox']:visible")
                count = checkboxes.count()

                seen_labels = set()
                for i in range(count):
                    cb = checkboxes.nth(i)
                    val = cb.get_attribute("value") or ""
                    cb_id = cb.get_attribute("id")

                    # Resolve label text via <label for="..."> or parent element
                    label_text = ""
                    if cb_id:
                        lbl = page.locator(f"label[for='{cb_id}']").first
                        if lbl.count() > 0:
                            label_text = lbl.inner_text().strip()
                    if not label_text:
                        label_text = cb.evaluate(
                            "el => el.parentElement ? el.parentElement.innerText.trim() : ''"
                        )

                    if label_text and label_text not in seen_labels:
                        seen_labels.add(label_text)
                        options[category].append({"label": label_text, "value": val})

                # Close modal before opening the next one
                close_btn = page.locator(self.SELECTORS["modal_close_btn"]).first
                if close_btn.count() > 0 and close_btn.is_visible():
                    close_btn.click()
                    page.wait_for_timeout(300)

            browser.close()
        return options

    def run_search_and_crawl(
        self, selected_options: dict, max_pages: int = 2, fetch_details: bool = True
    ) -> list[dict]:
        """
        Selects the chosen parameters in each modal, clicks 設定する (Apply),
        submits 検索 (Search), and parses result pages into structured records.
        """
        results = []

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=self.headless)
            page = browser.new_page()
            page.goto(self.base_url, wait_until="networkidle")

            # 1. Apply parameter selections in each modal
            for category, chosen_items in selected_options.items():
                if not chosen_items:
                    continue

                trigger = page.locator(self.SELECTORS["triggers"][category]).first
                trigger.click()
                page.wait_for_timeout(800)

                for item in chosen_items:
                    # Match by checkbox value if available, otherwise by label text
                    if item.get("value"):
                        cb = page.locator(
                            f"input[type='checkbox'][value='{item['value']}']:visible"
                        ).first
                    else:
                        cb = page.get_by_label(item["label"]).first

                    if cb.count() > 0 and not cb.is_checked():
                        cb.check()

                apply_btn = page.locator(self.SELECTORS["modal_apply_btn"]).first
                if apply_btn.count() > 0:
                    apply_btn.click()
                    page.wait_for_timeout(400)

            # 2. Submit the search form (triggers GET navigation to /seek/SeekJorSearch)
            search_btn = page.locator(self.SELECTORS["search_submit_btn"]).first
            search_btn.click()
            page.wait_for_load_state("networkidle")

            # 3. Crawl search results (and optionally visit each detail page)
            for current_page in range(1, max_pages + 1):
                soup = BeautifulSoup(page.content(), "html.parser")
                cards = soup.select(self.SELECTORS["result_cards"])

                for card in cards:
                    link_el = card.select_one(self.SELECTORS["detail_link"])
                    detail_url = (
                        urljoin(page.url, link_el["href"])
                        if link_el and link_el.has_attr("href")
                        else ""
                    )

                    record = {
                        "Title": link_el.get_text(strip=True) if link_el else "N/A",
                        "Institution": self._extract_by_header(card, ["機関名", "大学名", "Institution"]),
                        "Job Category": self._extract_by_header(card, ["職種", "Job Type"]),
                        "Location": self._extract_by_header(card, ["勤務地", "Location"]),
                        "Research Field": self._extract_by_header(card, ["研究分野", "Field"]),
                        "Salary / Conditions": "See detail page",
                        "Requirements": "See detail page",
                        "Detail URL": detail_url,
                    }

                    if fetch_details and detail_url:
                        detail_data = self._scrape_detail_page(browser, detail_url)
                        record.update(detail_data)

                    results.append(record)

                # Check for a "Next" pagination link (次へ)
                next_link = page.locator("a:has-text('次へ')").first
                if next_link.count() > 0 and next_link.is_visible():
                    next_link.click()
                    page.wait_for_load_state("networkidle")
                else:
                    break

            browser.close()
        return results

    def _scrape_detail_page(self, browser, url: str) -> dict:
        """Visits an individual job posting page to extract salary, conditions, and requirements."""
        detail_page = browser.new_page()
        try:
            detail_page.goto(url, wait_until="domcontentloaded")
            soup = BeautifulSoup(detail_page.content(), "html.parser")
            return {
                "Institution": self._extract_by_header(soup, ["機関名", "大学名"]) or "N/A",
                "Salary / Conditions": self._extract_by_header(soup, ["給与", "待遇", "勤務形態"]) or "N/A",
                "Requirements": self._extract_by_header(soup, ["応募資格", "着任時期"]) or "N/A",
            }
        finally:
            detail_page.close()

    @staticmethod
    def _extract_by_header(soup_node, keywords: list[str]) -> str:
        """
        Finds a <th> or <dt> containing any of the Japanese/English field labels
        and returns the adjacent <td> or <dd> text. Resilient to minor layout changes.
        """
        for tag in soup_node.find_all(["th", "dt"]):
            header_text = tag.get_text(strip=True)
            if any(kw in header_text for kw in keywords):
                sibling = tag.find_next_sibling(["td", "dd"])
                if sibling:
                    return " ".join(sibling.get_text(" ", strip=True).split())
        return ""
