import http.cookiejar
import ipaddress
import re
import socket
import time
import urllib.parse
import urllib.request
from collections.abc import Iterator
from datetime import timedelta
from html import unescape
from html.parser import HTMLParser
from http.client import HTTPResponse
from typing import cast

from afam_archive.model import Document, Download, Query, Source

BASE = "https://servizi1.isidata.net"


class Page(HTMLParser):
    def __init__(self, html: str) -> None:
        super().__init__(convert_charrefs=True)
        self.fields: dict[str, str] = {}
        self.rows: list[tuple[str, list[str]]] = []
        self.row: list[str] | None = None
        self.links: list[str] = []
        self.codes: dict[int, str] = {}
        self.hidden = False
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "input" and a.get("type") == "hidden" and a.get("name"):
            self.fields[a["name"]] = a.get("value", "")
        if tag == "span" and a.get("id", "").endswith("lblPadre"):
            self.hidden = True
        if tag == "tr":
            self.row = []
            self.links = []
        if tag == "a" and self.row is not None and a.get("href"):
            self.links.append(a["href"])

    def handle_data(self, data):
        if self.hidden and self.row is not None:
            self.codes[len(self.rows)] = data.strip()
        elif self.row is not None and data.strip():
            self.row.append(data.strip())

    def handle_endtag(self, tag):
        if tag == "span":
            self.hidden = False
        if tag == "tr" and self.row is not None:
            self.rows.append((" ".join(self.row), self.links))
            self.row = None


def parse(html: str, source: Source) -> list[Document]:
    result = []
    page = Page(html)
    rows = page.rows
    for i, (text, links) in enumerate(rows):
        for link in links:
            url = urllib.parse.urljoin(source.url, link)
            parts = urllib.parse.urlsplit(url)
            params = urllib.parse.parse_qs(parts.query)
            if (
                not parts.path.lower().endswith("/download.aspx")
                or "IDDoc" not in params
            ):
                continue
            if (
                parts.scheme != "https"
                or parts.netloc != "servizi1.isidata.net"
                or parts.path.lower()
                != f"/{source.section}/docindex/download.aspx".lower()
                or params.get("Ist") != [source.institution]
                or len(params["IDDoc"]) != 1
            ):
                raise ValueError("Unexpected document source")
            values = {}
            for label, _ in rows[i + 1 : i + 4]:
                for key in ("Oggetto", "Data pubblicazione", "Categoria"):
                    if label.startswith(key):
                        values[key] = label[len(key) :].strip()
            if len(values) != 3:
                raise ValueError("Incomplete document metadata")
            result.append(
                Document(
                    source,
                    params["IDDoc"][0],
                    values["Oggetto"],
                    values["Data pubblicazione"],
                    values["Categoria"],
                    url,
                    page.codes.get(i + 1, ""),
                )
            )
    return list({d.native_id: d for d in result}.values())


def validate_response(html: str, institution: str, stage: str) -> Page:
    """Reject assistance pages and responses with an unexpected institution."""
    title = re.search(r"<title[^>]*>(.*?)</title>", html, re.IGNORECASE | re.DOTALL)
    if title and "assistenza" in title.group(1).casefold():
        raise ValueError(
            f"ISIDATA assistance page during {stage}; section availability or query support unconfirmed"
        )
    page = Page(html)
    if page.fields.get("Istituto_VI") != institution:
        raise ValueError(f"Institution mismatch during {stage}")
    return page


def public_https(url: str) -> None:
    parts = urllib.parse.urlsplit(url)
    if (
        parts.scheme != "https"
        or not parts.hostname
        or parts.username
        or parts.password
        or parts.port not in (None, 443)
    ):
        raise ValueError("Only public HTTPS destinations are allowed")
    addresses = socket.getaddrinfo(parts.hostname, 443, type=socket.SOCK_STREAM)
    if not addresses or any(
        not ipaddress.ip_address(a[4][0]).is_global for a in addresses
    ):
        raise ValueError("Non-public destination blocked")


class PublicRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        public_https(newurl)
        if (
            req.data is not None
            and urllib.parse.urlsplit(newurl).hostname
            != urllib.parse.urlsplit(req.full_url).hostname
        ):
            raise ValueError("Cross-host form redirect blocked")
        redirected = super().redirect_request(req, fp, code, msg, headers, newurl)
        if redirected is not None:
            redirected.remove_header("Referer")
        return redirected


class Isidata:
    name = "isidata"

    def __init__(self) -> None:
        self.opener = urllib.request.build_opener(
            PublicRedirect(),
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()),
        )
        self._names: dict[str, str] | None = None
        self.last = 0.0

    def detect(self, url: str) -> bool:
        return urllib.parse.urlsplit(url).hostname == "servizi1.isidata.net"

    def capabilities(self) -> set[str]:
        return {"institutions", "date_filter", "expired", "download"}

    def request(self, url: str, data: dict[str, str] | None = None) -> HTTPResponse:
        public_https(url)
        time.sleep(max(0, 1.5 - (time.monotonic() - self.last)))
        self.last = time.monotonic()
        req = urllib.request.Request(
            url,
            data=urllib.parse.urlencode(data).encode() if data is not None else None,
            headers={
                "User-Agent": "AFAM-Open-Archive/0.1",
                "Referer": url,
                "Cache-Control": "no-cache",
            },
        )
        return cast(HTTPResponse, self.opener.open(req, timeout=60))

    def html(self, url: str, data: dict[str, str] | None = None) -> str:
        with self.request(url, data) as response:
            content = response.read(32 * 1024 * 1024 + 1)
            if len(content) > 32 * 1024 * 1024:
                raise ValueError("Listing exceeds 32 MiB")
            return content.decode("utf-8", errors="replace")

    def institutions(self) -> dict[str, str]:
        if self._names is not None:
            return dict(self._names)
        html = self.html(BASE + "/albopretorio/docindex/DOC.aspx")
        self._names = {
            k: unescape(v)
            for k, v in re.findall(r"\{'value':'([^']*)','text':'([^']*)'\}", html)
            if k != "-1"
            and not re.search(r"\briservat\w*\b|\btest\b", unescape(v), re.IGNORECASE)
        }
        return dict(self._names)

    def sources(self, institution: str) -> Iterator[Source]:
        for section in ("albopretorio", "AmministrazioneTrasparente"):
            yield Source(f"{BASE}/{section}/docindex/DOC.aspx", institution, section)

    def list_documents(self, source: Source, query: Query) -> Iterator[Document]:
        names = self.institutions()
        name = names[source.institution]
        fields = Page(self.html(source.url)).fields
        common = {
            "Istituto": name,
            "Istituto_VI": source.institution,
            "Istituto$DDD$L": source.institution,
            "__EVENTARGUMENT": "",
            "txtOggetto": "",
        }
        fields.update(
            common, __EVENTTARGET="Istituto", txtDal="", txtAl="", rblScad="0"
        )
        selected = self.html(source.url, fields)
        fields = validate_response(selected, source.institution, "selection").fields
        fields.update(
            common,
            __EVENTTARGET="",
            txtDal=query.start.isoformat(),
            txtAl=(query.end + timedelta(days=1)).isoformat(),
            ddlCat="-1",
            rblScad="1",
            lnkVis="Visualizza",
        )
        html = self.html(source.url, fields)
        validate_response(html, source.institution, "filtered query")
        from datetime import datetime

        for doc in parse(html, source):
            published = datetime.strptime(doc.published[:10], "%d/%m/%Y").date()
            if query.start <= published <= query.end:
                yield doc

    def download(self, document: Document) -> Download:
        with self.request(document.url) as response:
            content = response.read(100 * 1024 * 1024 + 1)
            if len(content) > 100 * 1024 * 1024:
                raise ValueError("Download exceeds 100 MiB")
            kind = response.headers.get_content_type()
            if not content:
                raise ValueError("Empty download")
            final_url = response.geturl()
            if kind in ("text/html", "application/xhtml+xml") or content.lstrip()[
                :32
            ].lower().startswith((b"<!doctype html", b"<html")):
                if (
                    urllib.parse.urlsplit(final_url).hostname
                    == urllib.parse.urlsplit(document.url).hostname
                ):
                    raise ValueError("Unexpected HTML from document endpoint")
                return Download(content, kind, "snapshot.html", final_url, "web")
            if kind == "application/pdf" and not content.startswith(b"%PDF-"):
                raise ValueError("Invalid PDF signature")
            return Download(
                content, kind, response.headers.get_filename() or "document", final_url
            )
