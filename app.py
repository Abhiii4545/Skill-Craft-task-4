import os
import re
import sys
import time
import csv
import threading
from urllib.parse import urljoin
import requests
from bs4 import BeautifulSoup
from flask import Flask, render_template, jsonify, request, send_file

# Reconfigure stdout/stderr to use UTF-8 to prevent Unicode issues
if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

app = Flask(__name__)

# Global dictionary to store the status of the scraper
state_lock = threading.Lock()
scraping_state = {
    "status": "idle",  # idle, scraping, completed, cancelled, failed
    "progress": 0,
    "current_page": 0,
    "total_pages": 0,
    "items": [],
    "message": "Ready to scrape.",
    "error": None,
    "elapsed_time": 0
}

# CSV output file name
CSV_FILENAME = "products.csv"

# Request headers for scraping
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
}

RATING_MAP = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5
}

def clean_price(price_text):
    cleaned = re.sub(r'[^\d.]', '', price_text)
    try:
        return float(cleaned)
    except ValueError:
        return 0.0

def parse_rating(classes):
    for cls in classes:
        cls_lower = cls.lower()
        if cls_lower in RATING_MAP:
            return RATING_MAP[cls_lower]
    return 0

def scrape_worker(limit_pages, delay):
    global scraping_state
    
    start_time = time.time()
    base_url = "http://books.toscrape.com/catalogue/page-1.html"
    current_url = base_url
    page_count = 0
    total_pages = 50
    items_list = []
    
    # Initialize state
    with state_lock:
        scraping_state["status"] = "scraping"
        scraping_state["progress"] = 0
        scraping_state["current_page"] = 0
        scraping_state["total_pages"] = limit_pages or total_pages
        scraping_state["items"] = []
        scraping_state["message"] = "Initializing scraper..."
        scraping_state["error"] = None
        scraping_state["elapsed_time"] = 0

    # Write CSV header immediately
    headers_list = ["Title", "Price (GBP)", "Rating (Stars)", "Availability", "Product URL"]
    try:
        with open(CSV_FILENAME, mode="w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=headers_list)
            writer.writeheader()
    except Exception as e:
        with state_lock:
            scraping_state["status"] = "failed"
            scraping_state["message"] = f"Failed to initialize CSV: {str(e)}"
            scraping_state["error"] = str(e)
        return

    while current_url and (limit_pages is None or page_count < limit_pages):
        # Check for cancellation
        with state_lock:
            if scraping_state["status"] == "cancelled":
                scraping_state["message"] = "Scraping cancelled by user."
                return

        page_count += 1
        with state_lock:
            scraping_state["current_page"] = page_count
            scraping_state["message"] = f"Fetching page {page_count}..."
            scraping_state["elapsed_time"] = round(time.time() - start_time, 1)

        try:
            response = requests.get(current_url, headers=HEADERS, timeout=10)
            if response.status_code != 200:
                with state_lock:
                    scraping_state["status"] = "failed"
                    scraping_state["message"] = f"Failed to retrieve page {page_count}. HTTP Status: {response.status_code}"
                return
        except Exception as e:
            with state_lock:
                scraping_state["status"] = "failed"
                scraping_state["message"] = f"Network connection error on page {page_count}."
                scraping_state["error"] = str(e)
            return

        soup = BeautifulSoup(response.content, "html.parser")
        
        # Get total pages count if not limited and on first page
        if page_count == 1:
            current_el = soup.find("li", class_="current")
            if current_el:
                text = current_el.text.strip()
                match = re.search(r'of\s+(\d+)', text)
                if match:
                    total_pages = int(match.group(1))
                    with state_lock:
                        if limit_pages is None:
                            scraping_state["total_pages"] = total_pages

        articles = soup.find_all("article", class_="product_pod")
        if not articles:
            break

        page_items = []
        for article in articles:
            # Title
            title_el = article.find("h3").find("a")
            title = title_el.get("title", title_el.text).strip()
            
            # Absolute URL
            href = title_el.get("href", "")
            product_url = urljoin(current_url, href)

            # Price
            price_el = article.find("p", class_="price_color")
            price_raw = price_el.text if price_el else "£0.00"
            price = clean_price(price_raw)

            # Rating
            rating_el = article.find("p", class_="star-rating")
            rating_classes = rating_el.get("class", []) if rating_el else []
            rating = parse_rating(rating_classes)

            # Availability
            avail_el = article.find("p", class_="instock availability")
            availability = avail_el.text.strip() if avail_el else "Unknown"

            item_data = {
                "Title": title,
                "Price (GBP)": price,
                "Rating (Stars)": rating,
                "Availability": availability,
                "Product URL": product_url
            }
            page_items.append(item_data)
            items_list.append(item_data)

        # Write page items to CSV
        try:
            with open(CSV_FILENAME, mode="a", newline="", encoding="utf-8") as f:
                writer = csv.DictWriter(f, fieldnames=headers_list)
                writer.writerows(page_items)
        except Exception as e:
            with state_lock:
                scraping_state["status"] = "failed"
                scraping_state["message"] = f"Failed to write to CSV: {str(e)}"
            return

        # Calculate progress percentage
        max_p = limit_pages or total_pages
        progress_pct = int((page_count / max_p) * 100)

        with state_lock:
            # We store all scraped items, but we only send the latest 100 to the UI for DOM performance
            scraping_state["items"] = items_list
            scraping_state["progress"] = min(progress_pct, 100)
            scraping_state["message"] = f"Scraped page {page_count} ({len(page_items)} products)."
            scraping_state["elapsed_time"] = round(time.time() - start_time, 1)

        # Find next page link
        next_li = soup.find("li", class_="next")
        if next_li:
            next_href = next_li.find("a")["href"]
            current_url = urljoin(current_url, next_href)
        else:
            current_url = None

        # Delay
        if current_url and delay > 0:
            time.sleep(delay)

    with state_lock:
        scraping_state["status"] = "completed"
        scraping_state["progress"] = 100
        scraping_state["message"] = f"Scraping completed! Extracted {len(items_list)} products."
        scraping_state["elapsed_time"] = round(time.time() - start_time, 1)

@app.route("/")
def index():
    return render_template("index.html")

@app.route("/api/start", methods=["POST"])
def start_scraping():
    global scraping_state
    
    with state_lock:
        if scraping_state["status"] == "scraping":
            return jsonify({"status": "error", "message": "Scraper is already running."}), 400

    data = request.get_json() or {}
    pages_raw = data.get("pages", "5")
    delay_raw = data.get("delay", 0.3)

    # Parse inputs
    if str(pages_raw).lower() == "all":
        limit_pages = None
    else:
        try:
            limit_pages = int(pages_raw)
            if limit_pages <= 0:
                limit_pages = 5
        except (ValueError, TypeError):
            limit_pages = 5

    try:
        delay = float(delay_raw)
        if delay < 0:
            delay = 0.0
    except (ValueError, TypeError):
        delay = 0.3

    # Start backend thread
    t = threading.Thread(target=scrape_worker, args=(limit_pages, delay))
    t.daemon = True
    t.start()

    return jsonify({"status": "success", "message": "Scraping thread started."})

@app.route("/api/status", methods=["GET"])
def get_status():
    with state_lock:
        # Avoid sending thousands of items in raw payload; return summary stats and the latest items
        items = scraping_state["items"]
        avg_price = 0.0
        if items:
            avg_price = sum(item["Price (GBP)"] for item in items) / len(items)

        return jsonify({
            "status": scraping_state["status"],
            "progress": scraping_state["progress"],
            "current_page": scraping_state["current_page"],
            "total_pages": scraping_state["total_pages"],
            "total_items": len(items),
            "average_price": round(avg_price, 2),
            "message": scraping_state["message"],
            "elapsed_time": scraping_state["elapsed_time"],
            "error": scraping_state["error"],
            # Return up to the latest 50 items to keep payload snappy, reversed to show newest first
            "preview_items": items[-50:][::-1]
        })

@app.route("/api/cancel", methods=["POST"])
def cancel_scraping():
    global scraping_state
    with state_lock:
        if scraping_state["status"] == "scraping":
            scraping_state["status"] = "cancelled"
            scraping_state["message"] = "Cancellation requested..."
            return jsonify({"status": "success", "message": "Cancellation requested."})
        return jsonify({"status": "error", "message": "Scraper is not running."}), 400

@app.route("/api/download", methods=["GET"])
def download_csv():
    if os.path.exists(CSV_FILENAME):
        return send_file(
            CSV_FILENAME,
            mimetype="text/csv",
            as_attachment=True,
            download_name="scraped_products.csv"
        )
    return jsonify({"status": "error", "message": "CSV file not found. Please run scraper first."}), 404

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=True)
