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

"""Design system: tokens, style, building blocks and preview (DES-01 to DES-07, DES-10)."""

import importlib.util
import re
from pathlib import Path

import pytest
from PyQt6 import QtCore, QtGui, QtWidgets

from qualcoder.design import icons, style, tokens, widgets
from qualcoder.design.colors import contrast, ink_on, readable
from qualcoder.design.marks import EvidenceLayer, Mark
from qualcoder.themes import theme_palette

ROOT = Path(__file__).resolve().parents[2]
THEMES = [tokens.LIGHT, tokens.DARK]


@pytest.fixture
def program_palette(qapp):
    """Switch the program between light and dark as App.apply_theme does; restored afterwards."""
    before = QtGui.QPalette(qapp.palette())
    yield lambda name: qapp.setPalette(theme_palette(name, before))
    qapp.setPalette(before)


@pytest.mark.parametrize("theme", THEMES, ids=lambda t: t.name)
def test_contrast_after_wcag_aa(theme):
    """DES-10: 4.5:1 for text, 3:1 for the outlines of controls and the focus frame."""
    pairs = [(theme.text, b) for b in (theme.window, theme.surface, theme.surface_alt, theme.hover, theme.selected)]
    pairs += [(theme.text_muted, b) for b in (theme.window, theme.surface, theme.surface_alt, theme.hover,
                                              theme.selected)]
    pairs += [(theme.accent, b) for b in (theme.window, theme.surface, theme.hover, theme.selected)]
    pairs += [(theme.on_accent, theme.accent), (theme.on_accent, theme.accent_hover)]
    for state in ('danger', 'warning', 'success'):
        soft = getattr(theme, f'{state}_soft')
        pairs += [(getattr(theme, state), soft), (getattr(theme, state), theme.surface), (theme.text, soft)]
    low = [(a, b, round(contrast(a, b), 2)) for a, b in pairs if contrast(a, b) < 4.5]
    low += [(theme.border_strong, b, round(contrast(theme.border_strong, b), 2))
            for b in (theme.window, theme.surface) if contrast(theme.border_strong, b) < 3]
    assert low == []


@pytest.mark.parametrize("theme", THEMES, ids=lambda t: t.name)
def test_code_and_relation_colors_stay_readable(theme):
    """DES-02"""
    for color in (*tokens.RELATION_COLORS, "#ffff00", "#ffffff", "#000000", "#101080", None, "no colour"):
        assert contrast(readable(color, theme), theme.surface) >= 3
        assert contrast(readable(color, theme, 4.5), theme.surface) >= 4.5
    assert readable(theme.accent, theme) == theme.accent  # enough contrast: unchanged
    for background in ("#f2b84b", "#202060", "#808080"):
        assert contrast(ink_on(background), background) >= 4.5


def test_colors_are_only_in_the_tokens():
    """DES-01: no colour literals in the design package and in the fork's views."""
    package = ROOT / "src" / "qualcoder"
    files = [*(package / "design").glob("*.py"), *(package / "relations").glob("*.py"),
             *(package / "simple").glob("*.py")]
    found = [f"{f.name}: {m}" for f in files if f.name != "tokens.py"
             for m in re.findall(r"[\"']#[0-9a-fA-F]{3,8}[\"']", f.read_text(encoding="utf-8"))]
    assert set(found) <= {"colors.py: \"#ffffff\"", "colors.py: \"#000000\""}  # ends of the lightness scale


def test_style_stays_inside_the_pane(qtbot, qapp):
    """DES-01: upstream's widgets and the application keep their look."""
    before = qapp.styleSheet()
    outside = QtWidgets.QPushButton("outside")
    qtbot.addWidget(outside)
    height = outside.sizeHint().height()
    pane = widgets.Pane(theme=tokens.DARK)
    qtbot.addWidget(pane)
    assert pane.styleSheet() and qapp.styleSheet() == before and outside.styleSheet() == ""
    assert outside.sizeHint().height() == height


def test_pane_follows_the_program(qtbot, program_palette):
    """DES-02: light and dark change while the pane is open, also for icons."""
    program_palette('original')
    pane = widgets.Pane()
    qtbot.addWidget(pane)
    button = widgets.IconButton('add', "Add")
    pane.setLayout(widgets.vbox(button))
    pane.show()
    assert pane.theme is tokens.LIGHT
    light = button.icon().pixmap(32, 32).toImage()
    program_palette('dark')
    qtbot.waitUntil(lambda: pane.theme is tokens.DARK)
    assert tokens.DARK.window in pane.styleSheet()
    assert button.icon().pixmap(32, 32).toImage() != light
    assert widgets.theme_of(button) is tokens.DARK


def test_font_size_from_the_settings(qtbot):
    """DES-03"""
    pane = widgets.Pane(theme=tokens.LIGHT, base_size=12)
    qtbot.addWidget(pane)
    labels = {kind: widgets.label("x", kind) for kind in tokens.TEXT_STEPS}
    pane.setLayout(widgets.vbox(*labels.values()))
    pane.show()
    sizes = {kind: item.font().pointSize() for kind, item in labels.items()}
    assert sizes['title'] > sizes['heading'] > sizes['text'] > sizes['hint']
    pane.set_base_size(20)
    assert labels['text'].font().pointSize() == 20


def test_controls_grow_with_the_font(qtbot):
    """DES-03: also in a layout without free space no control gets lower than its text."""
    pane = widgets.Pane(theme=tokens.LIGHT, base_size=24)
    qtbot.addWidget(pane)
    controls = [widgets.Button("Ag", 'primary'), widgets.Chip("Ag"), widgets.SearchField("Ag"), widgets.ComboBox()]
    pane.setLayout(widgets.vbox(*controls))
    pane.show()
    pane.resize(300, 10)
    for control in controls:
        assert control.height() >= QtGui.QFontMetrics(control.font()).height()


def test_icons_exist_in_one_style(qapp):
    """DES-04"""
    assert all(name.startswith('mdi6.') for name in icons.ICONS.values())
    for name in icons.ICONS:
        assert not icons.icon(name, tokens.LIGHT).pixmap(16, 16).isNull()


def test_building_blocks(qtbot):
    pane = widgets.Pane(theme=tokens.LIGHT)
    qtbot.addWidget(pane)
    choice = widgets.Segmented([('a', "A"), ('b', "B")], 'b')
    role = widgets.RoleField("Cause")
    chip = widgets.Chip("Time pressure", "#f2b84b")
    role.add_chip(chip)
    pane.setLayout(widgets.vbox(choice, role))
    pane.show()
    assert choice.value() == 'b'
    with qtbot.waitSignal(choice.changed) as signal:
        qtbot.mouseClick(choice.findChildren(QtWidgets.QPushButton)[0], QtCore.Qt.MouseButton.LeftButton)
    assert signal.args == ['a'] and choice.value() == 'a'
    assert role.chips() == [chip]
    qtbot.keyClick(chip, QtCore.Qt.Key.Key_Delete)  # DES-10: works without the mouse
    assert role.chips() == []
    role.set_active(True)
    assert role.property('kind') == 'drop-active'


def test_choice_pill(qtbot):
    pill = widgets.ChoicePill("Status", [('hypothesis', "Hypothesis"), ('supported', "Supported")], 'supported')
    qtbot.addWidget(pill)
    assert (pill.value(), pill.text(), pill.accessibleName()) == ('supported', "Supported", "Status: Supported")
    with qtbot.waitSignal(pill.changed) as signal:
        pill.menu().actions()[0].trigger()
    assert signal.args == ['hypothesis'] and pill.text() == "Hypothesis"
    with qtbot.assertNotEmitted(pill.changed):
        pill.menu().actions()[0].trigger()


@pytest.mark.parametrize("size", [12, 24])
def test_short_tree_shows_all_rows(qtbot, size):
    pane = widgets.Pane(theme=tokens.LIGHT, base_size=size)
    qtbot.addWidget(pane)
    tree = widgets.Tree(whole=True)
    items = [QtWidgets.QTreeWidgetItem(tree, [text]) for text in ("Sources", "Codes", "Relations", "In progress")]
    items[0].setData(0, widgets.WARN_ROLE, True)
    items[1].setData(0, widgets.COLOR_ROLE, "#c2571a")
    tree.setCurrentItem(items[0])
    pane.setLayout(widgets.vbox(tree, None))
    pane.resize(300, 500)
    pane.show()
    qtbot.waitUntil(lambda: tree.viewport().rect().contains(tree.visualItemRect(items[-1]).bottomLeft()))
    assert not tree.grab().isNull()


def test_evidence_marks_follow_the_text(qtbot):
    """UI-03: one line per text line, nothing below the spaces at the end, the text stays unchanged."""
    edit = QtWidgets.QTextEdit()
    qtbot.addWidget(edit)
    edit.setPlainText("first line of the text\nsecond line\n" + "more\n" * 60)
    edit.resize(400, 200)
    edit.show()
    html = edit.toHtml()
    layer = EvidenceLayer(edit)
    first, second = Mark(6, 34, "#c2571a", 1), Mark(6, 10, "#2f6fb5", 2)
    layer.set_marks([second, first])
    assert [level for _, level in layer._marks] == [0, 1]
    assert layer.marks_at(7) == [first, second] and layer.marks_at(30) == [first] and layer.marks_at(40) == []
    lines = layer.segments(first)
    assert len(lines) == 2 and lines[0][2] < lines[1][2]
    with_space, without = Mark(0, 6, None), Mark(0, 5, None)
    assert layer.segments(with_space) == layer.segments(without)
    edit.verticalScrollBar().setValue(30)
    assert layer.segments(first)[0][2] == pytest.approx(lines[0][2] - 30)
    assert not layer.grab().isNull() and edit.toHtml() == html


@pytest.mark.parametrize("view", range(3))
def test_preview_shows_all_blocks(qtbot, view):
    """DES-06"""
    spec = importlib.util.spec_from_file_location("design_preview", ROOT / "tools" / "design_preview.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    preview = module.Preview('both', view)
    qtbot.addWidget(preview)
    preview.show()
    assert not preview.grab().isNull()
    themes = [p.theme for p in preview.findChildren(widgets.Pane)]
    assert tokens.LIGHT in themes and tokens.DARK in themes
    preview._change(_mode='dark')
    qtbot.waitUntil(lambda: preview.findChildren(widgets.Pane)[-1].theme is tokens.DARK)


def test_palette_matches_the_theme(qapp):
    for theme in THEMES:
        base = style.palette(theme).color(QtGui.QPalette.ColorRole.Base)
        assert base.name() == theme.surface and (base.lightness() < 128) == theme.dark
