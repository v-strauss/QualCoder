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

"""Adding files, links and text (SIM-03). No test uses the network."""

import io
import plistlib
from unittest.mock import patch

import pymupdf
import pytest
import requests
from PyQt6 import QtGui

from qualcoder.simple import add, web
from qualcoder.simple.store import Store, media_file

PAGE = """<html><head><title>Titel der Seite</title></head><body><nav>Start Kontakt Impressum</nav>
<article><header><h1>Überschrift</h1></header><p>Der erste Absatz mit <b>fettem</b> Text, der lang genug ist.</p>
<p>Der zweite Absatz steht darunter und ist auch lang genug.</p></article>
<footer>Alle Rechte vorbehalten</footer></body></html>"""


@pytest.fixture
def library(rel_project, qapp):
    return rel_project[0], Store(rel_project[1], 'tester')


def put(item, library):
    fid, new = add.finish(add.bring(item, library[0]), library[1])
    return library[1].source(fid), new


def make_pdf(path, text="Ein Satz auf der Seite."):
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), text)
    doc.save(path)
    return path


def test_text_becomes_a_note_named_after_its_first_line(library):
    source, _ = put("\n  Gedanke   zum Lesen\r\n\r\nMehr dazu 😀", library)
    assert (source.name, source.kind) == ("Gedanke zum Lesen", 'text')
    assert library[1].text(source.fid).endswith("\n\nMehr dazu 😀")
    assert put("Gedanke zum Lesen", library)[0].name != source.name


def test_a_pdf_is_copied_and_known_the_second_time(library, tmp_path):
    path = make_pdf(tmp_path / "Bericht.pdf")
    source, new = put(path, library)
    assert new and source.kind == 'pdf'
    assert media_file(library[0], source.mediapath).read_bytes() == path.read_bytes()
    assert "Ein Satz" in library[1].text(source.fid)
    again, new = put(path, library)
    assert not new and again.fid == source.fid
    (tmp_path / "x").mkdir()
    other, new = put(make_pdf(tmp_path / "x" / "Bericht.pdf", "Anders."), library)
    assert new and other.mediapath != source.mediapath


def test_pictures_in_other_formats_become_png(library, tmp_path):
    picture = QtGui.QImage(20, 10, QtGui.QImage.Format.Format_RGB32)
    picture.fill(0)
    path = tmp_path / "bild.bmp"
    assert picture.save(str(path))
    source, _ = put(path, library)
    assert source.kind == 'image' and source.mediapath.endswith(".png")
    assert put(picture, library)[0].kind == 'image'  # from the clipboard


def test_what_cannot_be_read_leaves_nothing_behind(library, tmp_path):
    before = sorted(library[0].rglob("*")), len(library[1].sources())
    broken, empty, strange = tmp_path / "kaputt.pdf", tmp_path / "leer.txt", tmp_path / "x.exe"
    broken.write_bytes(b"%PDF-1.4 nothing")
    empty.write_text("  \n")
    strange.write_bytes(b"MZ")
    for path in (broken, empty, strange, tmp_path / "fehlt.txt"):
        with pytest.raises(add.AddError):
            put(path, library)
    assert (sorted(library[0].rglob("*")), len(library[1].sources())) == before


def test_folders_bring_their_files_without_hidden_ones(tmp_path):
    (tmp_path / "a").mkdir()
    for name in ("b.txt", ".versteckt", "a/c.txt"):
        (tmp_path / name).write_text("x")
    assert [p.name for p in add.all_files([tmp_path])] == ["c.txt", "b.txt"]


def test_the_text_of_a_page_comes_without_menus():
    title, text = web.readable_text(PAGE.encode(), 'utf-8')
    assert title == "Titel der Seite"
    assert "Überschrift" in text and "mit fettem Text" in text and "\n" in text
    assert "Impressum" not in text and "Rechte" not in text


def test_a_link_keeps_its_address(library, tmp_path):
    path = tmp_path / "Seite.webloc"
    path.write_bytes(plistlib.dumps({'URL': "https://example.org/a"}))
    with patch.object(web, 'fetch', return_value=web.Fetched("https://example.org/a", "Seite", "Ein Text")) as fetch:
        source, _ = put("https://example.org/a", library)
        put(path, library)
    assert [call.args for call in fetch.call_args_list] == [("https://example.org/a",)] * 2
    assert source.name == "Seite" and source.memo.splitlines()[0] == "https://example.org/a"


@pytest.mark.parametrize("text, expected", [("https://a.org/b?c=1", True), (" http://a.org ", True), ("a.org", False),
                                            ("siehe https://a.org", False), ("file:///etc/hosts", False)])
def test_what_counts_as_a_link(text, expected):
    assert web.is_link(text) is expected


@pytest.mark.parametrize("status, words", [(403, "Save the page as a PDF"), (404, "404")])
def test_refused_pages_say_what_to_do(status, words):
    answer = requests.Response()
    answer.status_code, answer.url, answer.raw = status, "https://example.org", io.BytesIO()
    with patch.object(web.requests, 'get', return_value=answer), pytest.raises(web.LinkError, match=words):
        web.fetch("https://example.org")


def test_a_page_that_cannot_be_reached(library):
    with patch.object(web.requests, 'get', side_effect=requests.ConnectionError), pytest.raises(web.LinkError):
        web.fetch("https://example.org")
