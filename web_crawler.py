# web_crawler.py

import urllib.parse
import urllib.request
import json
import re
from html.parser import HTMLParser
from urllib.robotparser import RobotFileParser


# ---------------------------------------------------------
# HTML PARSER FOR SEARCH RESULTS (DuckDuckGo HTML)
# ---------------------------------------------------------

class DuckDuckGoHTMLResultParser(HTMLParser):
    """
    Parse DuckDuckGo's HTML results page and extract:
      - title
      - snippet
      - url
    """
    def __init__(self, max_results=10):
        super().__init__()
        self.max_results = max_results

        self.in_title = False
        self.in_snippet = False

        self.current_title = ""
        self.current_url = ""
        self.current_snippet = ""

        self.results = []

    def handle_starttag(self, tag, attrs):
        if len(self.results) >= self.max_results:
            return

        attrs = dict(attrs)
        class_attr = attrs.get("class", "")

        # Search result title link
        if tag == "a" and "result__a" in class_attr:
            self.in_title = True
            self.current_title = ""
            self.current_url = attrs.get("href", "")

        # Search result snippet
        if tag in ("a", "span") and "result__snippet" in class_attr:
            self.in_snippet = True
            self.current_snippet = ""

    def handle_endtag(self, tag):
        if self.in_title and tag == "a":
            self.in_title = False

        if self.in_snippet and tag in ("a", "span"):
            self.in_snippet = False
            if self.current_title or self.current_snippet:
                self._store_result()

    def handle_data(self, data):
        if self.in_title:
            self.current_title += data
        if self.in_snippet:
            self.current_snippet += data

    def _clean_url(self, url):
        from urllib.parse import urlparse, parse_qs, unquote, urljoin

        if not url:
            return url

        # relative redirect links
        if url.startswith("/"):
            url = urljoin("https://duckduckgo.com", url)

        parsed = urlparse(url)

        # handle DuckDuckGo redirect /l/?uddg=...
        if parsed.path == "/l/":
            qs = parse_qs(parsed.query)
            target = qs.get("uddg")
            if target:
                return unquote(target[0])

        return url

    def _store_result(self):
        title = self.current_title.strip()
        snippet = self.current_snippet.strip()
        url = self._clean_url(self.current_url.strip())

        if not (title or snippet or url):
            return

        self.results.append(
            {
                "title": title,
                "snippet": snippet,
                "url": url,
            }
        )
        self.current_snippet = ""

    def get_results(self):
        return self.results


# ---------------------------------------------------------
# HTML → MARKDOWN PARSER FOR CRAWLED PAGES
# ---------------------------------------------------------

class SimplePageParser(HTMLParser):
    """
    Simple HTML-to-markdown converter:

    - Headings -> #, ##, ### ...
    - Paragraphs -> separated by blank lines
    - Lists -> "- item"
    - Links -> inline [text](url) and collected for a Links section
    - Images -> ![alt](src)
    - Ignores script/style
    """

    def __init__(self):
        super().__init__()
        self.in_script = False
        self.in_style = False

        self.current_heading_level = 0
        self.in_paragraph = False
        self.in_list_item = False

        self.current_block_chunks = []
        self.blocks = []

        self.current_link_href = None
        self.current_link_text = []

        self.links = []

    def _flush_block(self):
        if not self.current_block_chunks:
            return
        text = " ".join(self.current_block_chunks).strip()
        self.current_block_chunks = []
        if not text:
            return

        if self.current_heading_level > 0:
            prefix = "#" * self.current_heading_level
            md = f"{prefix} {text}"
        elif self.in_list_item:
            md = f"- {text}"
        else:
            md = text

        self.blocks.append(md)

    def _start_new_block(self):
        self._flush_block()

    def _append_text(self, text):
        if text:
            self.current_block_chunks.append(text)

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()

        if tag == "script":
            self.in_script = True
            return
        if tag == "style":
            self.in_style = True
            return

        if self.in_script or self.in_style:
            return

        if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self._start_new_block()
            self.current_heading_level = int(tag[1])
            return

        if tag == "p":
            self._start_new_block()
            self.in_paragraph = True
            return

        if tag in ("ul", "ol"):
            return

        if tag == "li":
            self._start_new_block()
            self.in_list_item = True
            return

        if tag == "a":
            attrs = dict(attrs)
            href = attrs.get("href")
            if href:
                self.current_link_href = href
                self.current_link_text = []
            return

        if tag == "img":
            attrs = dict(attrs)
            src = attrs.get("src")
            alt = attrs.get("alt", "").strip()
            if src:
                if not alt:
                    alt = "image"
                self._append_text(f"![{alt}]({src})")
            return

        if tag == "br":
            self._append_text("\n")

    def handle_endtag(self, tag):
        tag = tag.lower()

        if tag == "script":
            self.in_script = False
            return
        if tag == "style":
            self.in_style = False
            return

        if self.in_script or self.in_style:
            return

        if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self._flush_block()
            self.current_heading_level = 0
            return

        if tag == "p":
            self._flush_block()
            self.in_paragraph = False
            return

        if tag == "li":
            self._flush_block()
            self.in_list_item = False
            return

        if tag == "a":
            if self.current_link_href:
                text = " ".join(self.current_link_text).strip()
                if not text:
                    text = self.current_link_href
                link_md = f"[{text}]({self.current_link_href})"
                self._append_text(link_md)
                self.links.append((text, self.current_link_href))
            self.current_link_href = None
            self.current_link_text = []
            return

    def handle_data(self, data):
        if self.in_script or self.in_style:
            return
        text = data.strip()
        if not text:
            return

        if self.current_link_href is not None:
            self.current_link_text.append(text)
        self._append_text(text)

    def get_markdown(self):
        self._flush_block()
        md_body = "\n\n".join(self.blocks).strip()

        links_lines = []
        if self.links:
            links_lines.append("---")
            links_lines.append("Links:")
            seen = set()
            for text, href in self.links:
                if href in seen:
                    continue
                seen.add(href)
                safe_text = text.replace("[", "\\[").replace("]", "\\]")
                links_lines.append(f"- [{safe_text}]({href})")

        if links_lines:
            return md_body + "\n\n" + "\n".join(links_lines)
        else:
            return md_body


# ---------------------------------------------------------
# WEB SEARCH + CRAWLER CLASS
# ---------------------------------------------------------

class WebSearchAndCrawler:
    def __init__(self, max_results=10):
        self.base_html = "https://duckduckgo.com/html/"
        self.max_results = max_results
        self._robots_cache = {}

    # ---- low-level fetch ----

    def _fetch(self, url: str) -> str:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.read().decode("utf-8", errors="ignore")

    # ---- search ----

    def html_search(self, query: str):
        url = self.base_html + "?q=" + urllib.parse.quote(query)
        try:
            html = self._fetch(url)
        except Exception as e:
            print(f"[search] Error fetching DuckDuckGo HTML: {e}")
            return []

        parser = DuckDuckGoHTMLResultParser(max_results=self.max_results)
        parser.feed(html)
        return parser.get_results()

    def search(self, query: str) -> dict:
        """
        Perform web search and return:
        {
          "answer": "...",
          "results": [
             { "title": "...", "snippet": "...", "url": "..." }, ...
          ]
        }
        """
        results = self.html_search(query)
        if not results:
            return {"answer": "No results found.", "results": []}

        first = results[0]
        title = first["title"]
        snippet = first["snippet"]
        answer = f"{title} – {snippet}"
        return {"answer": answer, "results": results}

    # ---- robots.txt ----

    def is_allowed_by_robots(self, url: str, user_agent: str = "*") -> bool:
        parsed = urllib.parse.urlparse(url)
        if not parsed.scheme or not parsed.netloc:
            # malformed or relative -> treat as allowed
            return True

        key = (parsed.scheme, parsed.netloc)
        if key not in self._robots_cache:
            robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
            rp = RobotFileParser()
            try:
                rp.set_url(robots_url)
                rp.read()
                self._robots_cache[key] = rp
            except Exception as e:
                print(f"[robots] Failed to read {robots_url}: {e}")
                self._robots_cache[key] = None

        rp = self._robots_cache.get(key)
        if rp is None:
            # if robots.txt unavailable, be lenient and allow
            return True

        try:
            return rp.can_fetch(user_agent, url)
        except Exception:
            return True

    # ---- crawl one page ----

    def crawl_to_markdown(self, url: str) -> dict:
        """
        Crawl a single URL:
          - checks robots.txt
          - fetches HTML if allowed
          - converts to Markdown
        Returns dict: { "url", "allowed", "markdown" }
        """
        allowed = self.is_allowed_by_robots(url)
        if not allowed:
            return {"url": url, "allowed": False, "markdown": ""}

        try:
            html = self._fetch(url)
        except Exception as e:
            return {
                "url": url,
                "allowed": True,
                "markdown": f"Error fetching page: {e}",
            }

        parser = SimplePageParser()
        parser.feed(html)
        markdown = parser.get_markdown()

        return {"url": url, "allowed": True, "markdown": markdown}

    # ---- optional: crawl many at once ----

    def crawl_many(self, urls):
        results = []
        for u in urls:
            results.append(self.crawl_to_markdown(u))
        return results
