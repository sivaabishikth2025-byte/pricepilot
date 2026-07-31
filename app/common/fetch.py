"""Fetch a product page and reduce it to text Nova can read.

Two fetch modes:
  * If SCRAPER_API_KEY is set, requests are routed through ScraperAPI, which runs
    a real browser (JS rendering) and rotates IPs so PricePilot works across
    virtually any retailer, not just sites that allow plain server-side fetches.
  * Otherwise it falls back to a direct standard-library fetch (good for simple
    sites and local testing).

We also respect each site's robots.txt before fetching, and we keep the whole
module dependency-free (standard library only) so the Lambda has no build step.
"""
import gzip
import os
import re
import urllib.parse
import urllib.request
import urllib.robotparser

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/125.0 Safari/537.36 PricePilot/1.0"
)
MAX_BYTES = 3_000_000  # cap ingested HTML
SCRAPER_ENDPOINT = "https://api.scraperapi.com/"

_robots_cache: dict[str, urllib.robotparser.RobotFileParser] = {}


class RobotsDisallowed(Exception):
    """Raised when a site's robots.txt forbids fetching the URL."""


def _scraper_key() -> str:
    return os.environ.get("SCRAPER_API_KEY", "").strip()


def robots_allows(url: str) -> bool:
    """Check robots.txt for our user agent. Fails open if robots.txt is unreachable."""
    try:
        parts = urllib.parse.urlparse(url)
        base = f"{parts.scheme}://{parts.netloc}"
        rp = _robots_cache.get(base)
        if rp is None:
            rp = urllib.robotparser.RobotFileParser()
            rp.set_url(base + "/robots.txt")
            try:
                # Fetch robots.txt directly (never through the paid scraper).
                req = urllib.request.Request(base + "/robots.txt", headers={"User-Agent": USER_AGENT})
                with urllib.request.urlopen(req, timeout=8) as resp:
                    rp.parse(resp.read().decode("utf-8", errors="ignore").splitlines())
            except Exception:
                rp = None  # unreachable robots.txt -> allow
            _robots_cache[base] = rp
        if rp is None:
            return True
        return rp.can_fetch("PricePilot", url)
    except Exception:
        return True


def _direct_fetch(url: str) -> str:
    req = urllib.request.Request(url, headers={
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml",
        "Accept-Encoding": "gzip",
        "Accept-Language": "en-US,en;q=0.9",
    })
    with urllib.request.urlopen(req, timeout=20) as resp:
        raw = resp.read(MAX_BYTES)
        if resp.headers.get("Content-Encoding") == "gzip":
            try:
                raw = gzip.decompress(raw)
            except OSError:
                pass
    return raw.decode("utf-8", errors="ignore")


def _scraper_fetch(url: str, premium: bool = False) -> str:
    query = {
        "api_key": _scraper_key(),
        "url": url,
        "render": "true",          # execute JavaScript so prices resolve
        "country_code": "us",
    }
    if premium:
        # Needed for protected/anti-bot domains (slower, costs more credits).
        query["premium"] = "true"
    params = urllib.parse.urlencode(query)
    req = urllib.request.Request(f"{SCRAPER_ENDPOINT}?{params}", headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=90) as resp:
        return resp.read(MAX_BYTES).decode("utf-8", errors="ignore")


def fetch_html(url: str, premium: bool = False) -> str:
    if not robots_allows(url):
        raise RobotsDisallowed(f"robots.txt disallows fetching {url}")
    if _scraper_key():
        return _scraper_fetch(url, premium)
    return _direct_fetch(url)


def extract_title(html: str) -> str | None:
    for pattern in (
        r'<meta[^>]+property=["\']og:title["\'][^>]+content=["\']([^"\']+)["\']',
        r"<title[^>]*>([^<]+)</title>",
    ):
        m = re.search(pattern, html, re.IGNORECASE)
        if m:
            return re.sub(r"\s+", " ", m.group(1)).strip()
    return None


def extract_price_candidates(html: str, limit: int = 20) -> list:
    """Pull likely price strings straight from the HTML so Nova has strong signal
    even when the visible text is huge and gets truncated."""
    candidates, seen = [], set()
    patterns = [
        r'itemprop=["\']price["\'][^>]*content=["\']([\d,]+\.\d{2})["\']',
        r'content=["\']([\d,]+\.\d{2})["\'][^>]*itemprop=["\']price["\']',
        r'"price"\s*:\s*"?\$?([\d,]+\.\d{2})"?',
        r'"amount"\s*:\s*"?([\d,]+\.\d{2})"?',
        r'(?:[$£€]|USD|GBP|EUR)\s?([\d,]{1,7}\.\d{2})',
    ]
    for pat in patterns:
        for m in re.finditer(pat, html, re.IGNORECASE):
            val = m.group(1).replace(",", "")
            if val not in seen:
                seen.add(val)
                candidates.append(val)
            if len(candidates) >= limit:
                return candidates
    return candidates


def extract_image(html: str) -> str | None:
    for pattern in (
        r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)["\']',
        r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:image["\']',
        r'<meta[^>]+name=["\']twitter:image["\'][^>]+content=["\']([^"\']+)["\']',
    ):
        m = re.search(pattern, html, re.IGNORECASE)
        if m:
            return m.group(1)
    return None


def html_to_text(html: str) -> str:
    html = re.sub(r"<script\b[^>]*>.*?</script>", " ", html, flags=re.DOTALL | re.IGNORECASE)
    html = re.sub(r"<style\b[^>]*>.*?</style>", " ", html, flags=re.DOTALL | re.IGNORECASE)
    html = re.sub(r"<noscript\b[^>]*>.*?</noscript>", " ", html, flags=re.DOTALL | re.IGNORECASE)
    html = re.sub(r"<!--.*?-->", " ", html, flags=re.DOTALL)
    text = re.sub(r"<[^>]+>", " ", html)
    text = (text.replace("&nbsp;", " ").replace("&amp;", "&")
                .replace("&lt;", "<").replace("&gt;", ">").replace("&#36;", "$"))
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def fetch_product_page(url: str, premium: bool = False) -> dict:
    """Return {text, image, title_hint, price_candidates} for a product URL."""
    html = fetch_html(url, premium)
    return {
        "text": html_to_text(html),
        "image": extract_image(html),
        "title_hint": extract_title(html),
        "price_candidates": extract_price_candidates(html),
    }
