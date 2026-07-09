# Islamabad Food Chains Menu Scraper

This repository contains a highly-concurrent, heavily modernized Python web scraping pipeline designed to extract, clean, and validate menu items from 17 distinct food chain businesses across Islamabad, Pakistan. 

The pipeline automatically pushes the unified, structured dataset directly to a live Google Sheet.

## 🚀 Features & Architecture

The architecture was intentionally designed for high performance, data integrity, and evasion of basic bot protections.

*   **Concurrent Orchestration**: Utilizes `concurrent.futures.ThreadPoolExecutor` to run 17 scraping jobs in parallel, reducing execution time from 15+ minutes to just a few minutes.
*   **Modern Networking (`httpx`)**: Replaces standard `requests` with `httpx` (featuring full HTTP/2 support) to ensure faster, modern browser-like requests.
*   **Anti-Bot Evasion (`fake-useragent`)**: Dynamically injects randomized `User-Agent` strings into the session headers to mimic real human traffic across Windows and macOS environments.
*   **Resilience & Exponential Back-off (`Tenacity`)**: Network endpoints often throttle or fail (HTTP 429/500). `Tenacity` decorators automatically retry failed requests with exponential back-off, allowing massive scrapes (like Tehzeeb Bakers' 250+ individual HTML pages) to succeed without crashing the pipeline.
*   **Strict Schema Validation (`Pydantic`)**: Raw extracted data is immediately passed through a `MenuItem` Pydantic BaseModel. This enforces strict typing (e.g., ensuring prices are numbers) and runs automated cleaning validators (e.g., stripping HTML tags from descriptions).
*   **Vectorized Data Cleaning (`Pandas`)**: Replaces slow manual CSV processing. `Pandas` is used to load all local output files, standardise messy categories (e.g., merging "Add-ons" and "Addons" via regex), patch missing descriptions, and deduplicate identical items before final export.

## 🛠️ Setup & Installation

**1. Clone the repository and navigate into the directory:**
```bash
git clone <your-repo-url>
cd foodmenu_scraper
```

**2. Install dependencies:**
```bash
pip install -r requirements.txt
```

**3. Setup Google Sheets Credentials:**
* Create a Google Cloud Project, enable the **Google Sheets API**.
* Create a Service Account and download the JSON key.
* Rename the key to `key.json` and place it in the root directory (it is ignored by Git for security).
* Ensure your target Google Sheet is shared with the Service Account email.

## 🏃 Usage

Run the master orchestrator to scrape all chains, compile the dataset, and upload it to Google Sheets:

```bash
python run_all.py --upload --gsheets-creds key.json
```

If you wish to generate a local, styled Excel file alongside the upload:
```bash
python run_all.py --upload --gsheets-creds key.json && python build_xlsx.py
```
