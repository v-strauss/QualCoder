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

"""Stylesheet and palette from the tokens (DES-01, DES-02, DES-03).

The stylesheet is set on a Pane (widgets.py), never on the application: Qt then applies it
to the pane and the widgets inside it, and upstream's views and theme tests stay untouched.
"""

from pathlib import Path

from PyQt6 import QtGui, QtWidgets

from . import tokens as t
from .colors import blend
from .tokens import Theme

_fonts_loaded = False


def load_fonts() -> None:
    """Register the fonts in design/fonts, once."""

    global _fonts_loaded
    if _fonts_loaded:
        return
    _fonts_loaded = True
    for path in sorted((Path(__file__).resolve().parent / "fonts").glob("*.[ot]tf")):
        QtGui.QFontDatabase.addApplicationFont(str(path))


def font_family() -> str:
    """The bundled font, or the font of the operating system."""

    load_fonts()
    if t.FONT_FAMILY in QtGui.QFontDatabase.families():
        return t.FONT_FAMILY
    return QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.SystemFont.GeneralFont).family()


def current_theme() -> Theme:
    """Light or dark as the application is shown now. The setting "native" follows the system."""

    base = QtWidgets.QApplication.palette().color(QtGui.QPalette.ColorRole.Base)
    return t.DARK if base.lightness() < 128 else t.LIGHT


def palette(theme: Theme) -> QtGui.QPalette:
    """Palette for what the stylesheet leaves to Fusion, e.g. the arrows of a tree."""

    roles, groups = QtGui.QPalette.ColorRole, QtGui.QPalette.ColorGroup
    result = QtGui.QPalette()
    for role, color in {
        roles.Window: theme.window, roles.WindowText: theme.text, roles.Base: theme.surface,
        roles.AlternateBase: theme.surface_alt, roles.Text: theme.text, roles.Button: theme.surface,
        roles.ButtonText: theme.text, roles.BrightText: theme.on_accent, roles.Highlight: theme.accent,
        roles.HighlightedText: theme.on_accent, roles.Accent: theme.accent, roles.Link: theme.accent,
        roles.LinkVisited: theme.accent, roles.PlaceholderText: theme.text_muted,
        roles.ToolTipBase: theme.text, roles.ToolTipText: theme.window, roles.Light: theme.surface,
        roles.Midlight: theme.hover, roles.Mid: theme.border, roles.Dark: theme.border_strong,
        roles.Shadow: theme.border_strong,
    }.items():
        result.setColor(role, QtGui.QColor(color))
    for role in (roles.WindowText, roles.Text, roles.ButtonText):
        result.setColor(groups.Disabled, role, QtGui.QColor(theme.text_disabled))
    return result


def stylesheet(theme: Theme, base_size: int = t.DEFAULT_POINT_SIZE) -> str:
    """Stylesheet of a pane. Variants are chosen with the dynamic property "kind"."""

    c = theme
    # Controls grow with the font, otherwise a narrow layout would cut their text.
    font = QtGui.QFont(font_family(), t.point_size('text', base_size))
    inner = max(t.CONTROL_HEIGHT - 12, QtGui.QFontMetrics(font).height())
    size = {step: t.point_size(step, base_size) for step in t.TEXT_STEPS}
    title_height = QtGui.QFontMetrics(QtGui.QFont(font_family(), size['title'], 700)).height() + 2
    labels = "\n".join(f'QLabel[kind="{step}"] {{ font-size: {size[step]}pt; font-weight: {weight}; }}'
                       for step, (_, weight) in t.TEXT_STEPS.items())
    states = "\n".join(
        f'QLabel[kind="badge-{name}"] {{ color: {fg}; background: {bg}; }}\n'
        f'QFrame[kind="banner-{name}"] {{ background: {bg}; border: none; border-radius: {t.RADIUS_S}px; }}'
        for name, fg, bg in (("neutral", c.text_muted, c.hover), ("accent", c.accent, c.selected),
                             ("success", c.success, c.success_soft), ("warning", c.warning, c.warning_soft),
                             ("danger", c.danger, c.danger_soft)))
    return f"""
* {{ font-family: "{font_family()}"; font-size: {size['text']}pt; color: {c.text}; }}
*:disabled {{ color: {c.text_disabled}; }}
QWidget[kind="pane"] {{ background: {c.window}; }}
QWidget[kind="sidebar"] {{ background: {c.sidebar}; }}
QWidget[kind="plain"], QLabel, QScrollArea {{ background: transparent; }}
QScrollArea {{ border: none; }}
{labels}
QLabel[kind="hint"] {{ color: {c.text_muted}; }}
QLabel[kind="link"] {{ font-weight: 500; }}
QLabel[kind="link"]:hover {{ color: {c.accent}; }}
QLabel[kind="link"]:focus {{ color: {c.accent}; text-decoration: underline; }}
QLabel[kind="section"] {{ color: {c.accent}; font-size: {size['heading']}pt; font-weight: 600; }}
QLabel[kind^="badge"] {{ font-size: {size['hint']}pt; font-weight: 500; padding: 2px 8px; border-radius: {t.RADIUS_S}px; }}
{states}

QFrame[kind="line"] {{ background: {c.border}; border: none; }}
QFrame[kind="chip"] {{ min-height: {inner + 6}px; background: transparent; border: 1px solid transparent;
    border-radius: {t.RADIUS_S}px; }}
QFrame[kind="chip"]:hover {{ background: {c.hover}; }}
QFrame[kind="chip"]:focus {{ background: {c.selected}; border-color: {c.accent}; }}
QFrame[kind="drop"] {{ background: transparent; border: 1px solid transparent; border-radius: {t.RADIUS_S}px; }}
QFrame[kind="drop-active"] {{ background: {c.selected}; border: 1px solid {c.accent}; border-radius: {t.RADIUS_S}px; }}

QPushButton {{ min-height: {inner}px; padding: 4px 13px; border-radius: {t.RADIUS_S}px;
    background: {c.surface_alt}; border: 1px solid transparent; font-weight: 500; }}
QPushButton:hover {{ background: {c.hover}; }}
QPushButton:pressed {{ background: {c.selected}; }}
QPushButton:focus {{ border: 2px solid {c.accent}; padding: 3px 12px; }}
QPushButton[kind="primary"] {{ background: {c.accent}; color: {c.on_accent}; }}
QPushButton[kind="primary"]:hover, QPushButton[kind="primary"]:pressed {{ background: {c.accent_hover}; }}
QPushButton[kind="primary"]:focus {{ border: 2px solid {c.text}; }}
QPushButton[kind="primary"]:disabled {{ background: {c.surface_alt}; color: {c.text_disabled}; }}
QPushButton[kind="quiet"], QPushButton[kind="danger"] {{ background: transparent; color: {c.text_muted};
    padding: 4px 7px; }}
QPushButton[kind="danger"] {{ color: {c.danger}; }}
QPushButton[kind="quiet"]:hover {{ background: {c.hover}; color: {c.text}; }}
QPushButton[kind="danger"]:hover {{ background: {c.danger_soft}; }}
QPushButton[kind="quiet"]:focus, QPushButton[kind="danger"]:focus {{ padding: 3px 6px; }}
QPushButton[kind="quiet"]:disabled, QPushButton[kind="danger"]:disabled {{ color: {c.text_disabled}; }}
QPushButton[kind="pill"] {{ padding: 2px 10px; }}
QPushButton[kind="pill"]:focus {{ padding: 1px 9px; }}
QPushButton::menu-indicator {{ image: none; width: 0; }}
QToolButton {{ background: transparent; border: 1px solid transparent; border-radius: {t.RADIUS_S}px; padding: 4px; }}
QToolButton:hover {{ background: {c.hover}; }}
QToolButton:pressed, QToolButton:checked {{ background: {c.selected}; }}
QToolButton:focus {{ border-color: {c.accent}; }}
QToolButton::menu-indicator {{ image: none; }}

QWidget[kind="segmented"] QPushButton {{ background: transparent; color: {c.text_muted}; padding: 3px 11px; }}
QWidget[kind="segmented"] QPushButton:hover {{ color: {c.text}; }}
QWidget[kind="segmented"] QPushButton:checked {{ background: {c.hover}; color: {c.text}; font-weight: 600; }}
QWidget[kind="segmented"] QPushButton:focus {{ padding: 2px 10px; }}

QLineEdit, QComboBox, QAbstractSpinBox {{ min-height: {inner}px; padding: 4px 9px; background: {c.surface_alt};
    border: 1px solid transparent; border-radius: {t.RADIUS_S}px;
    selection-background-color: {c.accent}; selection-color: {c.on_accent}; }}
QLineEdit {{ placeholder-text-color: {c.text_muted}; }}
QLineEdit:focus, QComboBox:focus, QAbstractSpinBox:focus {{ border: 2px solid {c.accent}; padding: 3px 8px; }}
QLineEdit[invalid="true"] {{ border-color: {c.danger}; }}
QPlainTextEdit, QTextEdit {{ background: {c.surface_alt}; border: 1px solid transparent;
    border-radius: {t.RADIUS_S}px; padding: 6px; selection-background-color: {c.accent};
    selection-color: {c.on_accent}; }}
QPlainTextEdit:focus, QTextEdit:focus {{ border: 2px solid {c.accent}; padding: 5px; }}
QLineEdit[kind="bare"], QPlainTextEdit[kind="bare"], QTextEdit[kind="document"], QLineEdit[kind="bare"]:focus,
QLineEdit[kind="title"], QLineEdit[kind="title"]:focus, QPlainTextEdit[kind="bare"]:focus, QTextEdit[kind="document"]:focus {{ background: transparent; border: none;
    border-radius: 0; padding: 0; }}
QLineEdit[kind="bare"] {{ font-size: {size['heading']}pt; font-weight: 600; }}
QLineEdit[kind="title"] {{ font-size: {size['title']}pt; font-weight: 700; min-height: {title_height}px; }}
QLineEdit[kind="bare"]:hover, QLineEdit[kind="title"]:hover {{ background: {c.surface_alt}; }}
QCheckBox {{ spacing: {t.SPACE_S}px; background: transparent; }}
QCheckBox::indicator {{ width: 14px; height: 14px; border: 1px solid {c.border_strong}; border-radius: 4px;
    background: transparent; }}
QCheckBox::indicator:hover, QCheckBox::indicator:focus {{ border-color: {c.accent}; }}
QCheckBox::indicator:checked {{ background: {c.accent}; border-color: {c.accent}; }}
QCheckBox::indicator:disabled {{ background: {c.surface_alt}; border-color: {c.border}; }}
QCheckBox:focus {{ color: {c.accent}; }}
QComboBox::drop-down {{ border: none; width: 26px; }}
QComboBox::down-arrow {{ image: none; }}
QComboBox QAbstractItemView {{ background: {c.surface}; border: 1px solid {c.border}; outline: none;
    selection-background-color: {c.selected}; selection-color: {c.text}; }}

QTreeView, QListView, QTableView {{ background: transparent; border: none; outline: none;
    selection-background-color: {c.selected}; selection-color: {c.text}; }}
QTreeView {{ selection-background-color: transparent; }}
QTableView::item {{ padding: 5px 8px; border: none; border-bottom: 1px solid {c.border}; }}
QTableView::item:selected {{ background: {c.selected}; }}
QHeaderView, QTableCornerButton::section {{ background: transparent; border: none; }}
QHeaderView::section {{ background: transparent; color: {c.text_muted}; font-size: {size['hint']}pt;
    font-weight: 500; border: none; border-bottom: 1px solid {c.border}; padding: 5px 8px; }}

QTabWidget::pane {{ border: none; }}
QTabBar {{ background: transparent; }}
QTabBar::tab {{ background: transparent; color: {c.text_muted}; padding: 5px 12px; margin: 8px 4px 8px 0;
    border: 1px solid transparent; border-radius: {t.RADIUS_S}px; }}
QTabBar::tab:hover {{ color: {c.text}; }}
QTabBar::tab:selected {{ color: {c.text}; background: {c.surface_alt}; }}
QTabBar::tab:focus {{ border-color: {c.accent}; }}

QMenu {{ background: {c.surface}; border: 1px solid {c.border}; padding: 5px; }}
QMenu::item {{ padding: 5px 24px 5px 12px; border-radius: {t.RADIUS_S - 2}px; }}
QMenu::item:selected {{ background: {c.accent}; color: {c.on_accent}; }}
QMenu::item:disabled {{ color: {c.text_disabled}; }}
QMenu::separator {{ height: 1px; background: {c.border}; margin: 5px 8px; }}
QToolTip {{ background: {c.text}; color: {c.window}; border: none; padding: 5px 8px; }}

QSplitter::handle {{ background: {c.border}; }}
QSplitter::handle:horizontal {{ width: 1px; }}
QSplitter::handle:vertical {{ height: 1px; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle {{ background: {blend(c.border_strong, c.window, 0.45)}; border-radius: 3px; }}
QScrollBar::handle:hover {{ background: {c.border_strong}; }}
QScrollBar::handle:vertical {{ min-height: 28px; }}
QScrollBar::handle:horizontal {{ min-width: 28px; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent;
    width: 0; height: 0; }}
"""
