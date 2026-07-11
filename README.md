# E-Commerce Product Web Scraper

A robust, paginated, and rate-limited Python web scraper that extracts product details (title, price, star ratings, stock availability, and direct link) from [Books to Scrape](http://books.toscrape.com/), a sandbox e-commerce platform.

This scraper writes all extracted data to a structured `products.csv` file, and uses the `rich` library to present a modern, visually stunning command-line interface (CLI) with real-time scraping progress and book previews.

## Features

- **Robust HTML Parsing**: Uses `BeautifulSoup` to extract details, including parsing textual star ratings ("Three") to numeric equivalents (`3`) and resolving relative URLs.
- **Incremental CSV Output**: Writes products to `products.csv` as it scrapes, preventing data loss if the program is cancelled.
- **Smart Rate Limiting**: Built-in delay configuration (`-d`/`--delay`) to prevent spamming the target server.
- **Interactive UI**: A rich console display showcasing real-time progress bars, spinners, and live tables of scraped items.
- **Configurable Scraping**: Customize the page limit (e.g. scrape 1 page, 5 pages, or all 50 pages) and output filename.

---

## Installation & Setup

1. **Prerequisites**: Ensure you have Python 3.8+ installed on your system.
2. **Create a Virtual Environment**:
   ```bash
   # Windows PowerShell
   python -m venv venv
   ```
3. **Install Dependencies**:
   ```bash
   # Windows PowerShell (without script execution restriction issues)
   .\venv\Scripts\python -m pip install -r requirements.txt
   ```

---

## Usage

You can run the scraper using the virtual environment's Python interpreter:

```bash
# Run the scraper with default options (Scrapes 5 pages, saves to products.csv)
.\venv\Scripts\python scraper.py
```

### Running the Web Dashboard

We also provide a premium web dashboard interface. Start the Flask server:

```bash
# Run the Flask web application
.\venv\Scripts\python app.py
```

Once running, open your web browser and navigate to:
**`http://127.0.0.1:5000`**

From the dashboard, you can visually configure pages, set delays, click to start scraping, view live metric counts and tables, and click download once completed.

### CLI Arguments

The scraper comes with flexible command-line arguments:

```bash
.\venv\Scripts\python scraper.py [options]
```

| Argument | Description | Default | Example |
| :--- | :--- | :--- | :--- |
| `-p`, `--pages` | Number of pages to scrape (or `all` to scrape all 50 pages) | `5` | `.\venv\Scripts\python scraper.py -p 10` or `.\venv\Scripts\python scraper.py -p all` |
| `-o`, `--output` | Target path for the output CSV file | `products.csv` | `.\venv\Scripts\python scraper.py -o out.csv` |
| `-d`, `--delay` | Delay in seconds between page requests (politeness) | `0.3` | `.\venv\Scripts\python scraper.py -d 1.0` |

---

## Output Format

The output is written to a comma-separated values (CSV) file containing the following fields:

- **Title**: The complete book title (e.g., *A Light in the Attic*).
- **Price (GBP)**: The book price in British Pounds as a float (e.g., `51.77`).
- **Rating (Stars)**: Numeric star rating on a scale from 1 to 5 (e.g., `3`).
- **Availability**: Current stock status (e.g., *In stock*).
- **Product URL**: The direct absolute link to the book product page.

---

## Technical Details

- **User-Agents**: Custom headers simulating a standard desktop browser are sent with each request to emulate human browsing behaviors.
- **Error Handling**: Gracefully handles request timeouts, network connection drops, or HTTP status issues, logging clean diagnostic errors to the console.
