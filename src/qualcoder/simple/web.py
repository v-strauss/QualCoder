# -*- coding: utf-8 -*-

"""
This file is part of QualCoder.

QualCoder is free software: you can redistribute it and/or modify it under the
terms of the GNU Lesser General Public License as published by the Free Software
Foundation, either version 3 of the License, or (at your option) any later version.

QualCoder is distributed in the hope that it will be useful, but WITHOUT ANY WARRANTY;
without even the implied warranty of MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.
See the GNU General Public License for more details.

You should have received a copy of the GNU Lesser General Public License along with QualCoder.
If not, see <https://www.gnu.org/licenses/>.

Author: Volker Peter Strauß (fork with relation level)
https://github.com/v-strauss/QualCoder
https://github.com/ccbogel/QualCoder
"""

"""Fetch a link and keep its readable text (SIM-03). Only called for links the user adds."""

import re
from dataclasses import dataclass
from pathlib import PurePosixPath
from urllib.parse import unquote, urlsplit

import requests
from lxml import etree, html

from ..fork_i18n import tr

LIMIT = 100 * 1024 * 1024
TIMEOUT = 20
AGENT = "Mozilla/5.0 (compatible; QualCoder)"
NOISE = ("script", "style", "noscript", "template", "svg", "nav", "header", "footer", "aside", "form", "button",
         "select", "iframe", "figure", "dialog")
NOISE_WORDS = re.compile(r"cookie|consent|newsletter|comment|share|social|sidebar|related|promo|advert|breadcrumb|menu",
                         re.IGNORECASE)
BLOCKS = {"p", "h1", "h2", "h3", "h4", "h5", "h6", "li", "blockquote", "pre", "dt", "dd", "tr", "div", "section",
          "article", "main", "ul", "ol", "table", "body", "td", "figcaption"}


class LinkError(Exception):
    """The link cannot be fetched; the message is for the user."""


@dataclass(frozen=True)
class Fetched:
    """What is behind a link: text of a page, or the bytes of a file with its suffix."""
    url: str
    title: str
    text: str = ""
    data: bytes = b""
    suffix: str = ""


def is_link(text: str) -> bool:
    text = text.strip()
    return bool(re.fullmatch(r"https?://[^\s/]+\S*", text, re.IGNORECASE)) and "\n" not in text


def fetch(url: str) -> Fetched:
    """Args:
        url: http or https
    """

    try:
        with requests.get(url, stream=True, timeout=TIMEOUT, headers={'User-Agent': AGENT}) as answer:
            answer.raise_for_status()
            data = b""
            for chunk in answer.iter_content(256 * 1024):
                data += chunk
                if len(data) > LIMIT:
                    raise LinkError(tr("The file behind the link is too large."))
            kind = answer.headers.get('Content-Type', "").split(";")[0].strip().lower()
            charset = requests.utils.get_encoding_from_headers(answer.headers) if 'charset' in answer.headers.get(
                'Content-Type', "").lower() else None
            final = answer.url
    except requests.HTTPError as err:
        if err.response.status_code in (401, 403, 429):
            raise LinkError(tr("This site does not let programs load its pages. Save the page as a PDF in your browser "
                               "and drop that file here.")) from None
        raise LinkError(tr("The page answered with error %d.") % err.response.status_code) from None
    except requests.RequestException:
        raise LinkError(tr("The page could not be reached.")) from None
    name = unquote(PurePosixPath(urlsplit(final).path).name)
    if data.startswith(b"%PDF") or kind == "application/pdf":
        return Fetched(final, PurePosixPath(name).stem or urlsplit(final).netloc, data=data, suffix=".pdf")
    if kind.startswith("image/") and kind != "image/svg+xml":
        return Fetched(final, PurePosixPath(name).stem or urlsplit(final).netloc, data=data,
                       suffix="." + kind.split("/")[1].replace("jpeg", "jpg"))
    if kind in ("text/plain", "text/markdown"):
        return Fetched(final, name or urlsplit(final).netloc, data.decode(charset or 'utf-8', 'replace'))
    if kind and "html" not in kind and "xml" not in kind:
        raise LinkError(tr("There is no page, PDF or picture behind this link."))
    title, text = readable_text(data, charset)
    return Fetched(final, title or urlsplit(final).netloc, text)


def readable_text(data: bytes | str, charset: str | None = None) -> tuple[str, str]:
    """Title and main text of a page, without menus and advertising.
    A page without readable text, e.g. a video, gives its short description."""

    parser = html.HTMLParser(encoding=charset) if isinstance(data, bytes) and charset else None
    try:
        page = html.document_fromstring(data, parser=parser)
    except (etree.LxmlError, ValueError, LookupError):
        return "", ""
    meta = {(m.get('property') or m.get('name') or "").lower(): m.get('content') or "" for m in page.iter('meta')}
    title = " ".join((meta.get('og:title') or page.findtext('.//title') or page.findtext('.//h1') or "").split())
    about = " ".join((meta.get('og:description') or meta.get('description') or "").split())
    for node in list(page.iter(etree.Comment, *NOISE)):
        # A header inside the article holds its heading.
        if node.tag == 'header' and next(node.iterancestors('article', 'main'), None) is not None:
            continue
        if node.getparent() is not None:
            node.drop_tree()
    for node in list(page.iter()):
        marks = f"{node.get('class') or ''} {node.get('id') or ''}"
        if node.tag not in ('html', 'body', 'article', 'main') and NOISE_WORDS.search(marks) \
                and _length(node) < 0.3 * max(1, _length(page)) and node.getparent() is not None:
            node.drop_tree()
    text = _blocks(_main_part(page))
    return title, text if len(text) > len(about) else about


def _length(node) -> int:
    return sum(len(" ".join(p.text_content().split())) for p in node.iter('p')) if node.tag != 'p' \
        else len(node.text_content())


def _main_part(page):
    """The article, or the part that holds the most text in paragraphs."""

    for tag in ('article', 'main'):
        parts = sorted(page.iter(tag), key=_length)
        if parts and _length(parts[-1]) > 0.4 * _length(page):
            return parts[-1]
    scores: dict = {}
    for paragraph in page.iter('p'):
        length = len(" ".join(paragraph.text_content().split()))
        parent = paragraph.getparent()
        if length < 25 or parent is None:
            continue
        scores[parent] = scores.get(parent, 0) + length
        if parent.getparent() is not None:
            scores[parent.getparent()] = scores.get(parent.getparent(), 0) + length / 2
    body = page.find('body')
    best = max(scores, key=scores.get) if scores else None
    if best is not None and _length(best) > 0.5 * _length(page):
        return best
    return page if body is None else body


def _blocks(root) -> str:
    """Text with an empty line between paragraphs."""

    parts: list[str] = []
    line: list[str] = []

    def end() -> None:
        text = "\n".join(" ".join(row.split()) for row in "".join(line).split("\n")).strip()
        line.clear()
        if text:
            parts.append(text)

    def walk(node) -> None:
        block = node.tag in BLOCKS
        if block:
            end()
        if node.tag == 'br':
            line.append("\n")
        if node.tag == 'li':
            line.append("• ")
        if node.tag == 'td':
            line.append(" ")
        if node.text:
            line.append(node.text if node.tag == 'pre' else node.text.replace("\n", " "))
        for child in node:
            if isinstance(child.tag, str):
                walk(child)
            if child.tail:
                line.append(child.tail.replace("\n", " "))
        if block:
            end()

    walk(root)
    return "\n\n".join(part for part in parts if part != "•")
