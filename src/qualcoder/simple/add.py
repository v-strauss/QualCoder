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

"""Turns files, links, pictures and text into sources of the library (SIM-03).

Two steps: bring() gets the file into the library and may run beside the window, because
loading a link or copying a video takes time. finish() reads the text and writes the source."""

import datetime
import filecmp
import plistlib
import re
import shutil
import tempfile
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import pymupdf
from lxml import etree
from PyQt6 import QtCore, QtGui
from striprtf.striprtf import rtf_to_text

from ..docx import getdocumenttext, opendocx
from ..fork_i18n import tr
from ..helpers import extract_epub_fulltext
from ..latex_import import tex_file_to_plain_text
from ..pdf_utils import extract_pdf_fulltext
from ..text_decoding import decode_text_with_best_encoding
from . import web
from .store import NewSource, Store

TEXTS = {'.txt', '.md', '.docx', '.odt', '.rtf', '.epub', '.htm', '.html', '.tex'}
IMAGES = {'.jpg', '.jpeg', '.png'}
OTHER_IMAGES = {'.gif', '.webp', '.tif', '.tiff', '.bmp', '.heic', '.heif'}  # stored as png, QualCoder opens no others
AUDIO = {'.flac', '.m4a', '.mp3', '.ogg', '.wav'}
VIDEO = {'.mkv', '.mov', '.mp4', '.m4v', '.wmv', '.webm'}
LINK_FILES = {'.webloc', '.url'}


class AddError(Exception):
    """Something cannot be added; the message is for the user."""


@dataclass
class Brought:
    """A file on its way into the library, or only text."""
    name: str
    file: Path | None = None
    folder: str = ""  # documents, images, audio, video
    text: str | None = None
    memo: str = ""
    existing: str = ""  # mediapath when the library holds this file already


def all_files(paths: list[Path]) -> list[Path]:
    """The files, and those in the folders, without hidden ones."""

    result = []
    for path in paths:
        if path.is_dir() and path.suffix.lower() != ".qda":
            result += sorted(p for p in path.rglob("*") if p.is_file()
                             and not any(part.startswith(".") for part in p.relative_to(path).parts))
        else:
            result.append(path)
    return result


def title_of(text: str) -> str:
    """Name of a note: its first line."""

    line = next((" ".join(row.split()) for row in text.splitlines() if row.strip()), "")
    if len(line) > 60:
        line = line[:60].rsplit(" ", 1)[0] + " …"
    return line or tr("Note")


# ---- step 1 --------------------------------------------------------------------------------

def bring(item: Path | str | QtGui.QImage, project: Path) -> Brought:
    """Get a file, link, text or picture into the library folder.
    Args:
        item: path of a file, a link or text, or a picture from the clipboard
    """

    if isinstance(item, QtGui.QImage):
        target = _free(project / "images" / f"{tr('Picture')} {datetime.datetime.now():%Y-%m-%d %H.%M.%S}.png")
        if not item.save(str(target)):
            raise AddError(tr("The picture cannot be read."))
        return Brought(target.name, target, "images")
    if isinstance(item, str):
        return _bring_link(item.strip(), project) if web.is_link(item) else Brought(title_of(item), text=item)
    if not item.is_file():
        raise AddError(tr("The file does not exist."))
    if item.suffix.lower() in LINK_FILES:
        return _bring_link(_link_in(item), project)
    return _bring_file(item, project, item.name)


def _link_in(path: Path) -> str:
    if path.suffix.lower() == '.webloc':
        link = plistlib.loads(path.read_bytes()).get('URL', "")
    else:
        match = re.search(r"^URL=(\S+)", path.read_text(encoding='utf-8', errors='replace'), re.MULTILINE)
        link = match.group(1) if match else ""
    if not web.is_link(link):
        raise AddError(tr("There is no web address in this file."))
    return link


def _bring_link(url: str, project: Path) -> Brought:
    try:
        found = web.fetch(url)
    except web.LinkError as err:
        raise AddError(str(err)) from None
    memo = f"{found.url}\n" + tr("Saved on %s") % f"{datetime.datetime.now():%Y-%m-%d %H:%M}"
    title = _file_name(_pdf_title(found.data) or found.title if found.suffix == '.pdf' else found.title)
    if found.data:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / (title + found.suffix)
            path.write_bytes(found.data)
            brought = _bring_file(path, project, path.name)
        brought.memo = memo
        return brought
    return Brought(title, text=found.text.strip() or found.url, memo=memo)


def _pdf_title(data: bytes) -> str:
    """Title that the author gave the PDF; file names on the web are often only numbers."""

    try:
        with pymupdf.open(stream=data) as document:
            title = " ".join((document.metadata.get('title') or "").split())
    except Exception:  # damaged: finish() will say so
        return ""
    return title if " " in title else ""


def _bring_file(path: Path, project: Path, name: str) -> Brought:
    suffix = path.suffix.lower()
    folder = next((f for kinds, f in ((TEXTS | {'.pdf'}, "documents"), (IMAGES | OTHER_IMAGES, "images"),
                                      (AUDIO, "audio"), (VIDEO, "video")) if suffix in kinds), None)
    if folder is None:
        raise AddError(tr("This kind of file cannot be added: %s") % (suffix or path.name))
    if folder == "images":
        image = _upright(path, suffix)
        if image is not None:
            target = _free(project / folder / (Path(name).stem + (".png" if suffix in OTHER_IMAGES else suffix)))
            if not image.save(str(target), quality=95):
                raise AddError(tr("The picture cannot be read."))
            return Brought(target.name, target, folder)
    for other in (project / folder).iterdir():
        if other.is_file() and other.suffix.lower() == suffix and other.stat().st_size == path.stat().st_size \
                and filecmp.cmp(other, path, shallow=False):
            return Brought(name, other, folder, existing=_mediapath(folder, other.name))
    target = _free(project / folder / name)
    shutil.copyfile(path, target)
    return Brought(target.name, target, folder)


def _upright(path: Path, suffix: str) -> QtGui.QImage | None:
    """The picture when it has to be stored anew: another format, or turned by the camera.
    QualCoder ignores the mark for turned pictures, so it would show them lying on the side."""

    reader = QtGui.QImageReader(str(path))
    reader.setAutoTransform(True)
    turned = reader.transformation() != QtGui.QImageIOHandler.Transformation.TransformationNone
    if suffix in IMAGES and not turned:
        return None
    image = reader.read()
    if image.isNull():
        raise AddError(tr("The picture cannot be read."))
    return image


def _file_name(title: str) -> str:
    name = " ".join(re.sub(r'[\\/:*?"<>|\x00-\x1f]+', " ", title).split()).strip(". ")
    return name[:100].strip() or tr("Page")


def _free(path: Path) -> Path:
    number, result = 1, path
    while result.exists():
        number += 1
        result = path.with_name(f"{path.stem} {number}{path.suffix}")
    return result


def _mediapath(folder: str, name: str) -> str:
    return f"/{'docs' if folder == 'documents' else folder}/{name}"


# ---- step 2 --------------------------------------------------------------------------------

def finish(brought: Brought, store: Store, progress: Callable[[int, int], None] | None = None) -> tuple[int, bool]:
    """Write the source.
    Args:
        progress: called with page and number of pages of a PDF
    Returns:
        id of the source, and whether it is new
    """

    if brought.existing:
        known = next((s for s in store.sources() if s.mediapath == brought.existing), None)
        if known is not None:
            return known.fid, False
    text = brought.text
    try:
        if brought.folder == "documents":
            text = read_text(brought.file, progress)
        if text is not None:
            if brought.file is None or brought.file.suffix.lower() != '.pdf':  # PDF: positions belong to the pages
                text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "").lstrip("﻿")
                text = text.encode('utf-8', 'replace').decode()  # SQLite takes no half characters
            if not text.strip() and (brought.file is None or brought.file.suffix.lower() != '.pdf'):
                raise AddError(tr("There is no text in it."))
    except AddError:
        if brought.file is not None and not brought.existing:
            brought.file.unlink(missing_ok=True)
        raise
    mediapath = _mediapath(brought.folder, brought.file.name) if brought.file else None
    return store.add_source(NewSource(store.free_name(brought.name), text, mediapath, brought.memo)), True


def read_text(path: Path, progress: Callable[[int, int], None] | None = None) -> str:
    """Text of a document, as QualCoder's own import makes it. Raises AddError."""

    suffix = path.suffix.lower()
    try:
        if suffix == '.pdf':
            with pymupdf.open(path) as document:
                if document.needs_pass:
                    raise AddError(tr("The PDF is protected with a password."))
            return extract_pdf_fulltext(str(path), progress, join_lines=True)
        if suffix == '.docx':
            return "\n\n".join(getdocumenttext(opendocx(str(path))))
        if suffix == '.odt':
            return _odt_text(path)
        if suffix == '.rtf':
            return rtf_to_text(path.read_text(encoding='latin-1'))
        if suffix == '.epub':
            return extract_epub_fulltext(str(path))
        if suffix in ('.htm', '.html'):
            return web.readable_text(path.read_bytes())[1]
        if suffix == '.tex':
            return tex_file_to_plain_text(str(path))
        return decode_text_with_best_encoding(str(path))[0]
    except AddError:
        raise
    except Exception as err:  # every library has its own errors for a damaged file
        raise AddError(tr("The file is damaged or cannot be read.")) from err


def _odt_text(path: Path) -> str:
    with zipfile.ZipFile(path) as archive:
        root = etree.fromstring(archive.read('content.xml'), etree.XMLParser(resolve_entities=False))
    space = "{urn:oasis:names:tc:opendocument:xmlns:text:1.0}"
    parts = []
    for node in root.iter(space + "p", space + "h"):
        for child in node.iter(space + "tab", space + "line-break", space + "s"):
            child.text = {"tab": "\t", "line-break": "\n"}.get(child.tag[len(space):],
                                                               " " * int(child.get(space + "c", 1)))
        parts.append("".join(node.itertext()))
    return "\n\n".join(part for part in parts if part.strip())


# ---- beside the window -----------------------------------------------------------------------

class Bringer(QtCore.QThread):
    """Runs bring() for several items, one after the other."""

    brought = QtCore.pyqtSignal(object)  # Brought
    failed = QtCore.pyqtSignal(str, str)  # name, message

    def __init__(self, items: list, project: Path, parent=None):
        super().__init__(parent)
        self.items, self.project = items, project

    def run(self) -> None:
        for item in self.items:
            if self.isInterruptionRequested():
                return
            try:
                self.brought.emit(bring(item, self.project))
            except AddError as err:
                self.failed.emit(name_of(item), str(err))
            except Exception as err:  # e.g. no room on the disk; the rest still arrives
                self.failed.emit(name_of(item), str(err))


def name_of(item) -> str:
    if isinstance(item, Path):
        return item.name
    return tr("Picture") if isinstance(item, QtGui.QImage) else title_of(item)
