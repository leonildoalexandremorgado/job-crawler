import pandas as pd
import streamlit as st
from scraper import SandboxJobCrawler

st.set_page_config(page_title="Sandbox Web Crawler", layout="wide")
st.title("University Sandbox Job Crawler")
st.caption("Base-model parameter crawler for modal-based search portals.")

# Session state stores scraped filter options so toggles persist across reruns
if "site_options" not in st.session_state:
    st.session_state.site_options = None

# --- Step 1: Target Website Input ---
with st.container(border=True):
    col1, col2 = st.columns([4, 1])
    target_url = col1.text_input(
        "Sandbox Website URL",
        placeholder="http://sandbox.university.local/seek/",
    )
    headless_mode = col2.toggle("Headless Browser", value=True, help="Turn off to watch the browser click modals live!")

    if st.button("1. Load Website Parameters", type="primary", disabled=not target_url):
        with st.spinner("Opening modals and extracting built-in parameters..."):
            crawler = SandboxJobCrawler(target_url, headless=headless_mode)
            st.session_state.site_options = crawler.fetch_search_options()
        st.success("Parameters loaded from website!")

# --- Step 2: Dynamic Parameter Toggles ---
if st.session_state.site_options:
    opts = st.session_state.site_options
    st.subheader("2. Configure Search Parameters")

    c1, c2, c3 = st.columns(3)

    with c1:
        st.markdown("**職種 (Job Category)**")
        selected_jobs = [
            item for item in opts["job_type"]
            if st.toggle(item["label"], key=f"job_{item['label']}")
        ]

    with c2:
        st.markdown("**勤務地 (Location)**")
        selected_locations = [
            item for item in opts["location"]
            if st.toggle(item["label"], key=f"loc_{item['label']}")
        ]

    with c3:
        st.markdown("**研究分野 (Research Field)**")
        selected_fields = [
            item for item in opts["research_field"]
            if st.toggle(item["label"], key=f"fld_{item['label']}")
        ]

    # --- Step 3: Crawl Execution & CSV Export ---
    st.divider()
    opt_col1, opt_col2 = st.columns(2)
    max_pages = opt_col1.slider("Max Result Pages to Crawl", min_value=1, max_value=10, value=2)
    fetch_details = opt_col2.checkbox("Visit each job page for Salary & Requirements", value=True)

    if st.button("3. Run Crawler", type="primary"):
        selections = {
            "job_type": selected_jobs,
            "location": selected_locations,
            "research_field": selected_fields,
        }
        with st.spinner("Applying filters, submitting search, and extracting records..."):
            crawler = SandboxJobCrawler(target_url, headless=headless_mode)
            records = crawler.run_search_and_crawl(
                selected_options=selections,
                max_pages=max_pages,
                fetch_details=fetch_details,
            )

        if records:
            df = pd.DataFrame(records)
            st.success(f"Extracted {len(df)} job entries.")
            st.dataframe(df, use_container_width=True)

            # UTF-8 with BOM (utf-8-sig) ensures Japanese characters open cleanly in Excel
            csv_data = df.to_csv(index=False).encode("utf-8-sig")
            st.download_button(
                label="Download Results as CSV",
                data=csv_data,
                file_name="sandbox_jobs.csv",
                mime="text/csv",
            )
        else:
            st.warning("No matching entries found. Check your CSS selectors in scraper.py.")

