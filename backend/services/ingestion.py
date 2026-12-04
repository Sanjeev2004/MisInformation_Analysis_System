import re
import ipaddress
import socket
import urllib.parse
from bs4 import BeautifulSoup
import httpx

def clean_text(text: str) -> str:
    """Basic text cleanup: normalize whitespaces, remove extra characters."""
    if not text:
        return ""
    text = re.sub(r'\s+', ' ', text)
    return text.strip()

def extract_domain(url: str) -> str:
    """Extracts base domain from a URL (e.g. news.bbc.co.uk -> bbc.co.uk)."""
    try:
        parsed_url = urllib.parse.urlparse(url)
        domain = parsed_url.netloc
        if not domain:
            return ""
        if domain.startswith("www."):
            domain = domain[4:]
        return domain
    except Exception:
        return ""

def _is_safe_url(url: str) -> bool:
    """Blocks SSRF: rejects non-http schemes, private IPs, and metadata endpoints."""
    try:
        parsed = urllib.parse.urlparse(url)
        if parsed.scheme not in ("http", "https"):
            return False
        hostname = parsed.hostname or ""
        if not hostname:
            return False
        # Resolve hostname and check for private/reserved ranges
        for info in socket.getaddrinfo(hostname, None, socket.AF_UNSPEC, socket.SOCK_STREAM):
            addr = info[4][0]
            ip = ipaddress.ip_address(addr)
            if ip.is_private or ip.is_reserved or ip.is_loopback or ip.is_link_local:
                return False
        return True
    except Exception:
        return False

_MAX_PAGE_BYTES = 1_000_000


async def _fetch_public_page(url: str) -> httpx.Response:
    """GET a public page, re-checking every redirect for private addresses."""
    headers = {
        "User-Agent": "SignalWatch/1.0 (educational misinformation analysis)"
    }
    current = url
    async with httpx.AsyncClient(headers=headers, follow_redirects=False, timeout=10.0) as client:
        for _ in range(3):
            response = await client.get(current)
            if response.status_code not in {301, 302, 303, 307, 308}:
                return response
            location = response.headers.get("location")
            if not location:
                raise ValueError("Redirect missing location")
            current = urllib.parse.urljoin(current, location)
            if not _is_safe_url(current):
                raise ValueError("Redirect target rejected: unsafe scheme or private/internal address")
        raise ValueError("Too many redirects")


async def scrape_url(url: str) -> dict:
    """Scrapes a URL to extract its title and a main text snippet."""
    result = {
        "url": url,
        "title": "",
        "snippet": "",
        "domain": extract_domain(url),
        "error": None
    }

    # SSRF protection: block private IPs, non-http schemes, and redirects onto them.
    if not _is_safe_url(url):
        result["error"] = "URL rejected: unsafe scheme or private/internal address"
        return result

    try:
        response = await _fetch_public_page(url)

        if response.status_code != 200:
            result["error"] = f"Failed to fetch content: Status code {response.status_code}"
            return result
        if len(response.content) > _MAX_PAGE_BYTES:
            result["error"] = "Page is too large to ingest"
            return result

        soup = BeautifulSoup(response.text, "html.parser")

        title_tag = soup.find("title")
        if title_tag:
            result["title"] = clean_text(title_tag.get_text())

        meta_desc = soup.find("meta", attrs={"name": "description"}) or soup.find("meta", attrs={"property": "og:description"})
        if meta_desc and meta_desc.get("content"):
            result["snippet"] = clean_text(meta_desc.get("content"))
        else:
            paragraphs = soup.find_all("p")
            p_texts = [clean_text(p.get_text()) for p in paragraphs if len(p.get_text().strip()) > 30]
            result["snippet"] = " ".join(p_texts[:2])[:300]

        if not result["snippet"]:
            headings = soup.find_all(["h1", "h2", "h3"])
            h_texts = [clean_text(h.get_text()) for h in headings if h.get_text().strip()]
            result["snippet"] = " ".join(h_texts[:3])[:300]
    except ValueError as exc:
        result["error"] = str(exc)
    except Exception as exc:
        result["error"] = f"Scraping error: {exc}"

    return result
