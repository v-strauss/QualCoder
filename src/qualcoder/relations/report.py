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

"""Report of relations with all their evidence as docx or html, as a basis for writing (REL-24).

report() collects the content as a list of blocks, write() turns them into a file. A docx file is
a zip file with a few XML parts; the ones needed here are written directly, without a library."""

import bisect
import datetime
import html
import logging
import re
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from ..design.tokens import LIGHT
from ..fork_i18n import tr
from .model import Passage, RelationsModel
from .ui_common import passage_text, status_choices

logger = logging.getLogger(__name__)

# Characters that XML does not allow; texts from PDFs can hold them.
_FORBIDDEN = re.compile("[^\t\n\r -퟿-�\U00010000-\U0010ffff]")


@dataclass(frozen=True)
class Block:
    """A paragraph. style: title, info, type, relation, text, quote or source; lead is bold."""
    style: str
    text: str
    lead: str = ""


class Pages:
    """Page numbers of passages in PDFs. QualCoder stores only the position in the text."""

    def __init__(self, model: RelationsModel, project_path: str):
        self.model, self.project_path = model, project_path
        self._starts: dict[int, list[int]] = {}

    def __call__(self, passage: Passage) -> int | None:
        """Page counted from 1, None when the source is no PDF or its text does not fit the file."""

        if passage.kind == 'image':
            return None if passage.pdf_page is None else passage.pdf_page + 1
        if passage.kind != 'text' or passage.pos0 is None or passage.needs_review:
            return None
        if passage.fid not in self._starts:
            self._starts[passage.fid] = self._page_starts(passage.fid)
        return bisect.bisect_right(self._starts[passage.fid], passage.pos0) or None

    def _page_starts(self, fid: int) -> list[int]:
        """Position of the first character of every page, as in QualCoder's PDF view."""

        mediapath, fulltext = self.model.source_file(fid)
        if not mediapath.lower().endswith(".pdf"):
            return []
        if mediapath.startswith("/docs/"):
            path = Path(self.project_path) / "documents" / mediapath[6:]
        else:
            path = Path(mediapath.removeprefix("docs:"))
        import pymupdf

        from ..pdf_utils import _extract_page
        try:
            with pymupdf.open(path) as document:
                for join_lines in (False, True):  # QualCoder has two ways to read a PDF
                    starts, parts, offset = [], [], 0
                    for page in document:
                        starts.append(offset)
                        text, _words, offset = _extract_page(page, offset, join_lines)
                        parts.append(text)
                    if "".join(parts) == fulltext:
                        return starts
        except Exception as err:  # missing or damaged file: the report just has no page numbers
            logger.warning("No page numbers for %s: %s", path, err)
        return []


def report(model: RelationsModel, relids: list[int], title: str,
           page_of: Callable[[Passage], int | None] = lambda passage: None) -> list[Block]:
    """Relations by type, each with its members, memo and evidence.
    Args:
        relids: relations to include
        page_of: page of a passage, see Pages
    """

    model.sync_text()
    status = dict(status_choices())
    wanted = [model.get_relation(relid) for relid in relids]
    evidence = sum(len(r.evidence) for r in wanted)
    today = datetime.date.today().isoformat()
    blocks = [Block('title', title),
              Block('info', " · ".join([tr("Relations: %d") % len(wanted), tr("Evidence: %d") % evidence, today]))]
    for rel_type in model.list_types():
        relations = [r for r in wanted if r.rtid == rel_type.rtid]
        if not relations:
            continue
        blocks.append(Block('type', rel_type.name))
        if rel_type.memo:
            blocks.append(Block('text', rel_type.memo))
        for label, relation in sorted(((model.relation_label(r.relid), r) for r in relations),
                                      key=lambda pair: (pair[0].casefold(), pair[1].relid)):
            blocks.append(Block('relation', label))
            facts = [status[relation.status]]
            if relation.weight is not None:
                facts.append(tr("Weight: %s") % f"{relation.weight:g}")
            if relation.incomplete:
                facts.append(tr("Incomplete"))
            blocks.append(Block('info', " · ".join(facts)))
            for role in rel_type.roles:
                names = [_member(model, m) for m in relation.members if m.roleid == role.roleid]
                if names:
                    blocks.append(Block('text', ", ".join(names), role.name + ": "))
            if relation.memo:
                blocks.append(Block('text', relation.memo, tr("Memo") + ": "))
            if not relation.evidence:
                blocks.append(Block('info', tr("No evidence yet.")))
            for piece in relation.evidence:
                passage = piece.passage
                source, page = model.source_info(passage.fid)[0], page_of(passage)
                if page:
                    source += ", " + tr("PDF page %d") % page
                if passage.needs_review:
                    source += " · " + tr("position has to be checked")
                blocks.append(Block('quote', passage_text(passage)))
                blocks.append(Block('source', source))
                if piece.comment:
                    blocks.append(Block('source', piece.comment, tr("Comment") + ": "))
    return blocks


def _member(model: RelationsModel, member) -> str:
    info = model.item_info(member.item_type, member.item_id)
    if info is None:
        return "?"
    return info.name + (f" ({info.place})" if info.place and member.item_type in ('ctid', 'passage') else "")


def write(blocks: list[Block], path: str) -> None:
    """Write a Word document, or a web page when the name ends with .html."""

    blocks = [Block(b.style, _FORBIDDEN.sub("", b.text), _FORBIDDEN.sub("", b.lead)) for b in blocks]
    if Path(path).suffix.lower() in (".html", ".htm"):
        Path(path).write_text(_html(blocks), encoding='utf-8')
    else:
        _write_docx(blocks, path)


# ---- html ----------------------------------------------------------------------------------

_TAGS = {'title': 'h1', 'type': 'h2', 'relation': 'h3', 'quote': 'blockquote'}


def _html(blocks: list[Block]) -> str:
    lines = []
    for block in blocks:
        tag = _TAGS.get(block.style, 'p')
        kind = f' class="{block.style}"' if block.style in ('info', 'source') else ""
        lead = f"<strong>{html.escape(block.lead)}</strong>" if block.lead else ""
        lines.append(f"<{tag}{kind}>{lead}{html.escape(block.text).replace(chr(10), '<br>')}</{tag}>")
    css = (f"body {{ font: 16px/1.5 -apple-system, 'Segoe UI', sans-serif; color: {LIGHT.text}; max-width: 46em; "
           f"margin: 3em auto; padding: 0 1em }} h2 {{ margin-top: 2.5em }} h3 {{ margin: 2em 0 0 }} p {{ margin: .3em 0 }} "
           f".info, .source {{ color: {LIGHT.text_muted}; font-size: .9em }} .source {{ margin-left: 1.2em }} "
           f"blockquote {{ margin: 1em 0 .2em; padding-left: 1em; border-left: 2px dashed {LIGHT.border_strong} }}")
    return (f'<!DOCTYPE html>\n<html>\n<head>\n<meta charset="utf-8">\n<title>{html.escape(blocks[0].text)}</title>\n'
            f"<style>{css}</style>\n</head>\n<body>\n" + "\n".join(lines) + "\n</body>\n</html>\n")


# ---- docx ----------------------------------------------------------------------------------

_W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
_XML = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
_OFFICE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_PACKAGE = "http://schemas.openxmlformats.org/package/2006"
_MAIN = "application/vnd.openxmlformats-officedocument.wordprocessingml"
# Word's own names, so that its navigation, table of contents and style sets work with them:
# id, name, size in half points, space before and after in twentieths of a point, more of the paragraph and of the text
_STYLES = {
    'title': ('Title', 'Title', 44, 0, 80, '<w:keepNext/>', '<w:b/>'),
    'type': ('Heading1', 'heading 1', 32, 480, 80, '<w:keepNext/>', '<w:b/>'),
    'relation': ('Heading2', 'heading 2', 26, 320, 20, '<w:keepNext/>', '<w:b/>'),
    'quote': ('Quote', 'Quote', 22, 160, 20, '<w:keepNext/>', '<w:i/>'),
    'info': ('RelationInfo', 'Relation info', 20, 0, 80, '', ''),
    'source': ('RelationSource', 'Relation source', 20, 0, 40, '', ''),
}


def _docx_styles() -> str:
    def style(id_, name, size, before, after, paragraph, text, key):
        indent = '<w:ind w:left="425"/>' if key in ('quote', 'source') else ""
        level = {'type': '<w:outlineLvl w:val="0"/>', 'relation': '<w:outlineLvl w:val="1"/>'}.get(key, "")
        color = f'<w:color w:val="{LIGHT.text_muted[1:]}"/>' if key in ('info', 'source') else ""
        return (f'<w:style w:type="paragraph" w:styleId="{id_}"><w:name w:val="{name}"/><w:basedOn w:val="Normal"/>'
                f'<w:qFormat/><w:pPr>{paragraph}<w:spacing w:before="{before}" w:after="{after}"/>{indent}{level}</w:pPr>'
                f'<w:rPr>{text}{color}<w:sz w:val="{size}"/></w:rPr></w:style>')
    own = "".join(style(*values, key) for key, values in _STYLES.items())
    return (f'{_XML}<w:styles {_W}><w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" '
            f'w:cs="Calibri"/><w:sz w:val="22"/></w:rPr></w:rPrDefault></w:docDefaults>'
            f'<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/><w:qFormat/>'
            f'<w:pPr><w:spacing w:after="60" w:line="264" w:lineRule="auto"/></w:pPr></w:style>{own}</w:styles>')


def _docx_paragraph(block: Block) -> str:
    def run(text: str, bold: bool = False) -> str:
        lines = '</w:t><w:br/><w:t xml:space="preserve">'.join(html.escape(line, quote=False)
                                                               for line in text.splitlines())
        return f'<w:r>{"<w:rPr><w:b/></w:rPr>" if bold else ""}<w:t xml:space="preserve">{lines}</w:t></w:r>'
    style = f'<w:pPr><w:pStyle w:val="{_STYLES[block.style][0]}"/></w:pPr>' if block.style in _STYLES else ""
    return f"<w:p>{style}{run(block.lead, True) if block.lead else ''}{run(block.text)}</w:p>"


def _write_docx(blocks: list[Block], path: str) -> None:
    body = "".join(map(_docx_paragraph, blocks))
    page = ('<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1417" w:right="1417" w:bottom="1134" '
            'w:left="1417" w:header="708" w:footer="708" w:gutter="0"/></w:sectPr>')
    parts = {
        '[Content_Types].xml':
            f'{_XML}<Types xmlns="{_PACKAGE}/content-types"><Default Extension="rels" '
            f'ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            f'<Default Extension="xml" ContentType="application/xml"/>'
            f'<Override PartName="/word/document.xml" ContentType="{_MAIN}.document.main+xml"/>'
            f'<Override PartName="/word/styles.xml" ContentType="{_MAIN}.styles+xml"/></Types>',
        '_rels/.rels':
            f'{_XML}<Relationships xmlns="{_PACKAGE}/relationships"><Relationship Id="rId1" '
            f'Type="{_OFFICE}/officeDocument" Target="word/document.xml"/></Relationships>',
        'word/_rels/document.xml.rels':
            f'{_XML}<Relationships xmlns="{_PACKAGE}/relationships"><Relationship Id="rId1" '
            f'Type="{_OFFICE}/styles" Target="styles.xml"/></Relationships>',
        'word/styles.xml': _docx_styles(),
        'word/document.xml': f"{_XML}<w:document {_W}><w:body>{body}{page}</w:body></w:document>",
    }
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as file:
        for name, content in parts.items():
            file.writestr(name, content)
