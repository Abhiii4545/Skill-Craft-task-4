#!/usr/bin/env python3
"""
E-commerce Product Web Scraper
Extracts product information (Title, Price, Rating, Availability, URL)
from http://books.toscrape.com/ and stores the data in a CSV file.
Includes a modern and beautiful command-line interface using the 'rich' library.
"""

import argparse
import csv
import re
import sys
import time
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.progress import Progress, SpinnerColumn, BarColumn, TextColumn, TimeElapsedColumn
from rich.live import Live
from rich.align import Align

# Reconfigure stdout/stderr to use UTF-8 to prevent UnicodeEncodeError on Windows terminals
if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

# Initialize Rich Console
console = Console()

# Mapping for textual rating classes to numeric values
RATING_MAP = {
    "zero": 0,
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5
}

# Standard user agent header for HTTP requests
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.5",
}

def format_rating_stars(rating):
    """
    Returns a console-safe representation of the star ratings.
    Attempts to use unicode stars, falling back to ASCII if the console doesn't support them.
    """
    try:
        stars = "★" * rating + "☆" * (5 - rating)
        # Test if terminal supports encoding these characters
        stars.encode(sys.stdout.encoding or "utf-8")
        return stars
    except (UnicodeEncodeError, TypeError):
        return f"{rating}/5"

def format_price(price, currency_symbol="£"):
    """
    Returns a console-safe representation of the price.
    Attempts to use the currency symbol, falling back to standard text if needed.
    """
    try:
        price_str = f"{currency_symbol}{price:.2f}"
        price_str.encode(sys.stdout.encoding or "utf-8")
        return price_str
    except (UnicodeEncodeError, TypeError):
        return f"GBP {price:.2f}"

def parse_rating(classes):
    """
    Parses the rating number from the classes of the star-rating paragraph element.
    Example: ['star-rating', 'Three'] -> 3
    """
    for cls in classes:
        cls_lower = cls.lower()
        if cls_lower in RATING_MAP:
            return RATING_MAP[cls_lower]
    return 0

def clean_price(price_text):
    """
    Removes currency symbols (like £ or Â£) and parses the price as a float.
    Example: '£51.77' -> 51.77
    """
    # Replace non-numeric and non-dot characters
    cleaned = re.sub(r'[^\d.]', '', price_text)
    try:
        return float(cleaned)
    except ValueError:
        return 0.0

def scrape_product(article, current_url):
    """
    Parses a single product element (article.product_pod) and returns product data.
    """
    # 1. Product Title
    # The title inside the <a> tag's "title" attribute contains the full, non-truncated text.
    title_el = article.find("h3").find("a")
    title = title_el.get("title", title_el.text).strip()

    # 2. Product URL (absolute)
    href = title_el.get("href", "")
    # Note: Books to scrape uses relative links, resolve them relative to current_url
    product_url = urljoin(current_url, href)

    # 3. Price
    price_el = article.find("p", class_="price_color")
    price_raw = price_el.text if price_el else "£0.00"
    price = clean_price(price_raw)

    # 4. Rating
    rating_el = article.find("p", class_="star-rating")
    rating_classes = rating_el.get("class", []) if rating_el else []
    rating = parse_rating(rating_classes)

    # 5. Availability
    avail_el = article.find("p", class_="instock availability")
    availability = avail_el.text.strip() if avail_el else "Unknown"

    return {
        "Title": title,
        "Price (GBP)": price,
        "Rating (Stars)": rating,
        "Availability": availability,
        "Product URL": product_url
    }

def get_total_pages_count(soup):
    """
    Finds the total pages count from pagination element if available.
    For Books to Scrape, it displays 'Page 1 of 50' in the current class.
    """
    current_el = soup.find("li", class_="current")
    if current_el:
        text = current_el.text.strip()
        match = re.search(r'of\s+(\d+)', text)
        if match:
            return int(match.group(1))
    return 1

def run_scraper(limit_pages=None, output_file="products.csv", delay=0.5):
    """
    Orchestrates the scraping of Books to Scrape, paginating and outputting details to CSV.
    """
    base_url = "http://books.toscrape.com/catalogue/page-1.html"
    current_url = base_url
    scraped_books = []
    page_count = 0
    total_pages = 50  # Books to Scrape defaults to 50 pages

    # Create CSV and write headers
    headers_list = ["Title", "Price (GBP)", "Rating (Stars)", "Availability", "Product URL"]
    try:
        csv_file = open(output_file, mode="w", newline="", encoding="utf-8")
        writer = csv.DictWriter(csv_file, fieldnames=headers_list)
        writer.writeheader()
    except Exception as e:
        console.print(f"[bold red]Error opening CSV file for writing: {e}[/bold red]")
        return []

    console.print(Panel.fit(
        "[bold cyan]E-commerce Product Web Scraper[/bold cyan]\n"
        "[dim]Target: http://books.toscrape.com/[/dim]\n"
        f"[dim]Output: {output_file}[/dim]",
        border_style="cyan"
    ))

    # Initialize live table and progress bar structure
    scraped_table_preview = Table(title="Scraped Books Preview", show_header=True, header_style="bold magenta")
    scraped_table_preview.add_column("Title", style="cyan", max_width=40, overflow="ellipsis")
    scraped_table_preview.add_column("Price (GBP)", justify="right", style="green")
    scraped_table_preview.add_column("Rating", justify="center", style="yellow")
    scraped_table_preview.add_column("Availability", style="blue")

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TextColumn("[progress.percentage]{task.percentage:>3.0f}%"),
        TimeElapsedColumn(),
        console=console
    ) as progress:
        
        # Determine actual page count limit
        limit_desc = f"up to {limit_pages} pages" if limit_pages else "all pages"
        scrape_task = progress.add_task(f"[yellow]Scraping ({limit_desc})...", total=limit_pages or total_pages)

        # We start with page 1, and fetch next pages sequentially
        while current_url and (limit_pages is None or page_count < limit_pages):
            page_count += 1
            progress.update(scrape_task, description=f"[yellow]Scraping page {page_count}...")
            
            try:
                response = requests.get(current_url, headers=HEADERS, timeout=10)
                if response.status_code != 200:
                    console.print(f"\n[bold red]Error: Failed to retrieve page {page_count}. HTTP Status: {response.status_code}[/bold red]")
                    break
            except requests.RequestException as e:
                console.print(f"\n[bold red]Connection Error on page {page_count}: {e}[/bold red]")
                break

            # Parse page HTML
            soup = BeautifulSoup(response.content, "html.parser")
            
            # Update total pages if we can extract it dynamically
            if page_count == 1:
                detected_total = get_total_pages_count(soup)
                if detected_total > 1:
                    total_pages = detected_total
                    if limit_pages is None:
                        progress.update(scrape_task, total=total_pages)

            # Find all products on current page
            articles = soup.find_all("article", class_="product_pod")
            if not articles:
                console.print(f"\n[bold yellow]No products found on page {page_count}. Scraping complete.[/bold yellow]")
                break

            # Process products on page
            for article in articles:
                book_data = scrape_product(article, current_url)
                scraped_books.append(book_data)
                
                # Write directly to CSV
                writer.writerow(book_data)
                
                # Update preview table with latest items (keep last 5 for neatness)
                if len(scraped_table_preview.rows) >= 5:
                    # Clear old rows by making a new table structure to keep it clean
                    scraped_table_preview = Table(title="Scraped Books Preview", show_header=True, header_style="bold magenta")
                    scraped_table_preview.add_column("Title", style="cyan", max_width=40, overflow="ellipsis")
                    scraped_table_preview.add_column("Price (GBP)", justify="right", style="green")
                    scraped_table_preview.add_column("Rating", justify="center", style="yellow")
                    scraped_table_preview.add_column("Availability", style="blue")
                    
                    # Add last 4 items plus the current one
                    for item in scraped_books[-5:]:
                        scraped_table_preview.add_row(
                            item["Title"],
                            format_price(item['Price (GBP)']),
                            format_rating_stars(item["Rating (Stars)"]),
                            item["Availability"]
                        )
                else:
                    scraped_table_preview.add_row(
                        book_data["Title"],
                        format_price(book_data['Price (GBP)']),
                        format_rating_stars(book_data["Rating (Stars)"]),
                        book_data["Availability"]
                    )

            # Print or refresh table visually
            console.clear()
            console.print(Panel.fit(
                "[bold cyan]E-commerce Product Web Scraper[/bold cyan]\n"
                "[dim]Target: http://books.toscrape.com/[/dim]\n"
                f"[dim]Output: {output_file}[/dim]",
                border_style="cyan"
            ))
            console.print(scraped_table_preview)
            
            # Find the next page link
            next_li = soup.find("li", class_="next")
            if next_li:
                next_href = next_li.find("a")["href"]
                current_url = urljoin(current_url, next_href)
            else:
                current_url = None  # No more pages

            # Update progress task
            progress.advance(scrape_task)

            # Politeness delay
            if current_url and delay > 0:
                time.sleep(delay)

    # Close CSV
    csv_file.close()

    # Final summary display
    summary_table = Table(show_header=False, border_style="cyan")
    summary_table.add_row("Total Pages Scraped", str(page_count))
    summary_table.add_row("Total Products Extracted", str(len(scraped_books)))
    summary_table.add_row("Output CSV File Path", output_file)
    avg_price = sum(b['Price (GBP)'] for b in scraped_books) / len(scraped_books) if scraped_books else 0.0
    summary_table.add_row("Average Price", format_price(avg_price))

    console.print("\n")
    console.print(Panel(
        Align.center(summary_table),
        title="[bold green]✓ Scraping Successfully Completed[/bold green]",
        border_style="green",
        expand=False
    ))

    return scraped_books

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Web scraper for Books to Scrape e-commerce website.")
    parser.add_argument(
        "-p", "--pages",
        type=str,
        default="5",
        help="Number of pages to scrape (default is 5, enter 'all' to scrape all 50 pages)"
    )
    parser.add_argument(
        "-o", "--output",
        type=str,
        default="products.csv",
        help="Output CSV file path (default: products.csv)"
    )
    parser.add_argument(
        "-d", "--delay",
        type=float,
        default=0.3,
        help="Delay in seconds between page requests to be polite (default: 0.3)"
    )

    args = parser.parse_args()

    # Parse page limit argument
    if args.pages.lower() == "all":
        limit = None
    else:
        try:
            limit = int(args.pages)
            if limit <= 0:
                raise ValueError()
        except ValueError:
            console.print("[bold red]Error: --pages must be a positive integer or 'all'.[/bold red]")
            sys.exit(1)

    try:
        run_scraper(limit_pages=limit, output_file=args.output, delay=args.delay)
    except KeyboardInterrupt:
        console.print("\n[bold yellow]Scraping interrupted by user. Saved partial data.[/bold yellow]")
        sys.exit(0)
