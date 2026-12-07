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

"""One-time import of a MAXQDA project with PDFs (RFI-01, RFI-03), with a made-up project."""

import importlib.util
import sqlite3
import zipfile
from pathlib import Path

import pymupdf
import pytest

from qualcoder.pdf_utils import extract_pdf_fulltext

TOOL = Path(__file__).resolve().parents[2] / "tools" / "import_maxqda_pdf.py"
HEIGHT, STEP, TOP = 842, 14, 100
ONE_COLUMN = ["Trust grows slowly. Pressure rises when people are", "missing in the team. Nobody talks about it any more.",
              "That is how mistakes happen every single week."]
LEFT = ["Work has changed. Today nobody", "knows the plan. Every change", "comes as a surprise and"]
RIGHT = ["costs a lot of time. People", "stop asking. They wait for", "someone else to decide."]


@pytest.fixture(scope="module")
def tool():
    spec = importlib.util.spec_from_file_location("import_maxqda_pdf", TOOL)
    module = importlib.util.module_from_spec(spec)
    import sys
    sys.modules[spec.name] = module  # dataclasses look it up
    spec.loader.exec_module(module)
    return module


def write(page, x, lines):
    page.insert_text((x, TOP), lines, fontsize=11, lineheight=STEP / 11)


def selection(page, x0, first, x1, last, code, when="10:00:00", area=False, memo=""):
    """A rectangle as MAXQDA writes it: from the baseline of the last line to just above that of the first."""

    low, high = HEIGHT - (TOP + last * STEP), HEIGHT - (TOP + first * STEP) + 2
    y0, y1 = (high, low) if area else (low, high)
    memo = f"<Description>{memo}</Description>" if memo else ""
    return (f'<PDFSelection guid="s" page="{page}" firstX="{x0}" firstY="{y0}" secondX="{x1}" secondY="{y1}" '
            f'creatingUser="u1" creationDateTime="2026-12-01T{when}Z">{memo}'
            f'<Coding guid="c"><CodeRef targetGUID="{code}"/></Coding></PDFSelection>')


@pytest.fixture
def imported(tool, tmp_path):
    pdf = pymupdf.open()
    for lines in (ONE_COLUMN, ONE_COLUMN):
        write(pdf.new_page(width=595, height=HEIGHT), 60, lines)
    page = pdf.new_page(width=595, height=HEIGHT)
    write(page, 60, LEFT)
    write(page, 320, RIGHT)
    selections = [
        selection(0, 60, 0, 330, 1, "k1", memo="a comment"),  # two lines, starts and ends inside them
        selection(0, 60, 2, 120, 2, "k2"),  # part of one line
        selection(0, 60, 0, 300, 2, "k1", "11:00:00", area=True),
        selection(0, 60, 2, 330, 2, "k2", "12:00:00"), selection(1, 60, 0, 330, 1, "k2", "12:00:00"),  # over the page
        selection(2, 60, 0, 480, 2, "k3", "13:00:00")]  # across two columns
    qde = f'''<?xml version="1.0" encoding="utf-8"?>
<Project xmlns="urn:QDA-XML:project:1.0" name="x" origin="MAXQDA" modifiedDateTime="2026-12-02T10:00:00Z">
<Users><User guid="u1" name="anna"/></Users>
<CodeBook><Codes><Code guid="k1" name="Pressure" color="#FF0000" isCodable="true"><Description>memo</Description>
<Code guid="k2" name="Mistakes" color="#00FF00" isCodable="true"/></Code>
<Code guid="k3" name="Pressure" color="#0000FF" isCodable="true"/></Codes></CodeBook>
<Sources><PDFSource guid="p1" name="Report: 1" path="internal://p1.pdf" creationDateTime="2026-12-01T09:00:00Z">
{"".join(selections)}</PDFSource></Sources>
<Sets><Set guid="g" name="Reports"><MemberSource targetGUID="p1"/></Set></Sets></Project>'''
    with zipfile.ZipFile(tmp_path / "x.qdpx", "w") as file:
        file.writestr("project.qde", qde)
        file.writestr("sources/p1.pdf", pdf.tobytes())
    importer = tool.Importer(tmp_path / "x.qdpx", tmp_path / "x.qda")
    importer.run()
    conn = sqlite3.connect(tmp_path / "x.qda" / "data.qda")
    yield tmp_path / "x.qda", conn, importer
    conn.close()


def test_passages(imported):
    project, conn, importer = imported
    name, text = conn.execute("select name, fulltext from source").fetchone()
    assert name == "Report_ 1.pdf"
    assert text == extract_pdf_fulltext(str(project / "documents" / name), join_lines=True)  # QualCoder can show it
    rows = conn.execute("select n.name, seltext, t.memo, t.owner, pos0, pos1 from code_text t join code_name n using (cid) "
                        "order by ctid").fetchall()
    assert all(text[r[4]:r[5]] == r[1] and r[3] == "anna" for r in rows)
    assert [r[:3] for r in rows[:2]] == [
        ("Pressure", "Pressure rises when people are missing in the team. Nobody talks about it any more.", "a comment"),
        ("Mistakes", "That is how", "")]
    over_page, columns = rows[2], rows[3]
    assert over_page[1].startswith("That is how mistakes") and over_page[1].endswith("about it any more.")
    assert columns[0] == "Pressure_2"
    assert " ".join(columns[1].split()) == "Every change comes as a surprise and costs a lot of time."
    assert "prüfen" in columns[2]
    assert importer.counts == {'codes': 3, 'PDFs': 1, 'text codings': 4, 'areas': 1, 'continued on the next page': 1}
    assert len(importer.check) == 2  # the double code name and the passage across columns


def test_area_codes_and_groups(imported):
    _, conn, _ = imported
    assert conn.execute("select x1, y1, width, height, pdf_page from code_image").fetchall() == [(60, 98, 240, 30, 0)]
    assert conn.execute("select p.name, p.memo from code_name c join code_name p on p.cid = c.supercid").fetchall() == [
        ("Pressure", "memo")]
    assert conn.execute("select name, value from attribute").fetchall() == [("Dokumentgruppe", "Reports")]


def test_opens_in_the_program(imported, headless_main_window):
    project, conn, _ = imported
    conn.close()
    headless_main_window.app.settings['codername'] = "anna"
    headless_main_window.open_project(str(project))
    assert headless_main_window.app.conn.execute("select count(*) from code_text_visible").fetchone()[0] == 4
    assert headless_main_window.relation_views.model.coding_counts('code', 1) == (2, 1)
