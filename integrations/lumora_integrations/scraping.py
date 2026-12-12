"""Small, deliberate HTML collector: explicit pages, CSS subset, robots and public HTTPS."""
from dataclasses import dataclass, field
from html.parser import HTMLParser
import re
import time
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser
from .transport import IntegrationError, endpoint, request

USER_AGENT = "LumoraTools-WebCollector/0.1"
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}


@dataclass
class Element:
    tag: str
    attrs: dict
    children: list = field(default_factory=list)

    def text(self):
        if self.tag in {"script", "style", "noscript"}:
            return ""
        return " ".join(c if isinstance(c, str) else c.text() for c in self.children)


class Document(HTMLParser):
    def __init__(self, html):
        super().__init__(convert_charrefs=True)
        self.root = Element("document", {})
        self.stack = [self.root]
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        node = Element(tag, dict(attrs))
        self.stack[-1].children.append(node)
        if tag not in VOID:
            if len(self.stack) > 100:
                raise IntegrationError("HTML_TOO_DEEP")
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        for i in range(len(self.stack)-1, 0, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]
                break

    def handle_data(self, data):
        self.stack[-1].children.append(data)


def select(root, selector):
    """Supports tag, #id, .class, tag.class and descendant combinators only."""
    parts = selector.split()
    if not parts or len(parts) > 6 or any(not re.fullmatch(r"(?:[a-zA-Z][\w-]*)?(?:[.#][\w-]+)?", p) for p in parts):
        raise IntegrationError("UNSUPPORTED_SELECTOR")
    def matches(node, part):
        match = re.fullmatch(r"([a-zA-Z][\w-]*)?([.#][\w-]+)?", part)
        tag, attr = match.groups()
        return (not tag or node.tag == tag.lower()) and (not attr or (node.attrs.get("id") == attr[1:] if attr[0] == "#" else attr[1:] in (node.attrs.get("class") or "").split()))
    def walk(node, ancestors):
        found = []
        if matches(node, parts[-1]):
            pos = len(parts)-2
            for parent in reversed(ancestors):
                if pos >= 0 and matches(parent, parts[pos]):
                    pos -= 1
            if pos < 0:
                found.append(node)
        for child in node.children:
            if isinstance(child, Element):
                found.extend(walk(child, ancestors + [node]))
        return found
    return walk(root, [])


def extract(html, config):
    root = Document(html).root
    records = []
    fields = config.get("fields", {})
    if not fields or len(fields) > 30:
        raise IntegrationError("INVALID_FIELDS")
    for node in select(root, config["rows"]):
        record = {}
        for key, spec in fields.items():
            matches = select(node, spec["selector"]) if spec.get("selector") else [node]
            value = None
            if matches:
                attribute = spec.get("attribute")
                if attribute and attribute not in {"href", "src", "title", "datetime", "content", "value"} and not re.fullmatch(r"data-[a-z-]+", attribute):
                    raise IntegrationError("UNSUPPORTED_ATTRIBUTE")
                value = matches[0].attrs.get(attribute) if attribute else " ".join(matches[0].text().split())
                if value and len(value) > 4000:
                    raise IntegrationError("EXTRACTED_VALUE_TOO_LARGE")
            record[key] = value
        records.append(record)
        if len(records) > 1000:
            raise IntegrationError("TOO_MANY_ROWS")
    return records


def collect(config, *, transport=request, pause=time.sleep):
    origins = set(config.get("allowedOrigins", []))
    urls = config.get("urls", [])
    delay = config.get("delaySeconds", 2)
    if not origins or not 1 <= len(urls) <= 20 or not isinstance(delay, (int, float)) or not 1 <= delay <= 60:
        raise IntegrationError("INVALID_COLLECTION_CONFIG")
    robots, result, previous = {}, [], None
    def fetch(url):
        for _ in range(4):
            p = endpoint(url, public=True)
            origin = p.scheme + "://" + p.netloc
            if origin not in origins or p.username or p.query and len(p.query) > 2000:
                raise IntegrationError("ORIGIN_NOT_ALLOWED")
            status, headers, raw = transport(url, headers={"User-Agent": USER_AGENT, "Accept": "text/html,text/plain"}, public=True, max_bytes=2_000_000)
            if status in {301, 302, 303, 307, 308}:
                destination = urljoin(url, headers.get("location", ""))
                # Never bypass robots with redirects to an unchecked page.
                if destination != url and p.path == "/robots.txt" and urlsplit(destination).path == "/robots.txt":
                    url = destination
                    continue
                raise IntegrationError("PAGE_REDIRECT_REQUIRES_EXPLICIT_URL")
            return status, headers, raw
        raise IntegrationError("TOO_MANY_REDIRECTS")
    for url in urls:
        p = endpoint(url, public=True)
        origin = p.scheme + "://" + p.netloc
        if origin not in origins:
            raise IntegrationError("ORIGIN_NOT_ALLOWED")
        if origin not in robots:
            status, _, raw = fetch(origin + "/robots.txt")
            if status == 404:
                robot = RobotFileParser(); robot.parse([])
            elif status == 200:
                robot = RobotFileParser(); robot.parse(raw.decode("utf-8", errors="replace").splitlines())
            else:
                raise IntegrationError("ROBOTS_UNAVAILABLE")
            robots[origin] = robot
            pause(delay)
        robot = robots[origin]
        if not robot.can_fetch(USER_AGENT, url):
            raise IntegrationError("ROBOTS_DISALLOWED")
        interval = max(delay, robot.crawl_delay(USER_AGENT) or 0)
        rate = robot.request_rate(USER_AGENT)
        if rate:
            interval = max(interval, rate.seconds / max(1, rate.requests))
        if interval > 60:
            raise IntegrationError("CRAWL_INTERVAL_REQUIRES_SCHEDULE")
        if previous is not None:
            pause(interval)
        status, headers, raw = fetch(url)
        if status != 200 or "text/html" not in headers.get("content-type", ""):
            raise IntegrationError("HTML_PAGE_UNAVAILABLE")
        # UTF-8 is the initial supported encoding; no JS, login or browser session.
        result.extend({"sourceUrl": url, **row} for row in extract(raw.decode("utf-8", errors="replace"), config))
        if len(result) > 1000:
            raise IntegrationError("TOO_MANY_ROWS")
        previous = url
    return {"source": "web-collector", "records": result}
