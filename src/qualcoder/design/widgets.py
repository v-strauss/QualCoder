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

"""Building blocks of the fork's views (DES-01, DES-05, DES-06).

Everything sits in a Pane (docks, tabs) or a PaneDialog. The pane carries stylesheet and
palette and follows the light or dark look of the program by itself. Blocks ask theme_of()
for colours when they paint; blocks with icons set them in apply_theme().
tools/design_preview.py shows all of them.
"""

from PyQt6 import QtCore, QtGui, QtWidgets
from PyQt6.QtCore import Qt, pyqtSignal

from ..fork_i18n import tr
from . import style
from . import tokens as t
from .colors import readable
from .icons import icon
from .tokens import Theme

COLOR_ROLE = Qt.ItemDataRole.UserRole + 101  # colour of a code or relation type
COUNT_ROLE = Qt.ItemDataRole.UserRole + 102  # number shown in brackets behind the name
ICON_ROLE = Qt.ItemDataRole.UserRole + 103  # name from icons.ICONS
WARN_ROLE = Qt.ItemDataRole.UserRole + 104  # True: show the warning icon (incomplete relation)
CODE_ROLE = Qt.ItemDataRole.UserRole + 105  # True: the colour is that of a code (filled dot instead of a ring)
NOTE_ROLE = Qt.ItemDataRole.UserRole + 106  # quiet text behind the name, e.g. the category of a code


# ---- panes -----------------------------------------------------------------------------

class _PaneMixin:
    """Root widget that gives its content the look of the design system."""

    def init_pane(self, theme: Theme | None = None, base_size: int | None = None) -> None:
        """Args:
            theme: fixed theme (only for the preview); None follows the program
            base_size: font size from the settings
        """

        self._fixed_theme = theme
        self._base_size = base_size or t.DEFAULT_POINT_SIZE
        self.theme = theme or style.current_theme()
        self.setProperty('kind', 'pane')
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.restyle()
        if theme is None:
            QtWidgets.QApplication.instance().paletteChanged.connect(self._follow_program)

    def _follow_program(self, *_args) -> None:
        theme = style.current_theme()
        if theme is not self.theme:
            self.theme = theme
            self.restyle()

    @property
    def base_size(self) -> int:
        return self._base_size

    def set_base_size(self, base_size: int) -> None:
        self._base_size = base_size
        self.restyle()

    def restyle(self) -> None:
        self.setPalette(style.palette(self.theme))
        self.setStyleSheet(style.stylesheet(self.theme, self._base_size))
        for child in self.findChildren(QtWidgets.QWidget):
            if isinstance(child, _Themed):
                child.apply_theme(self.theme)
            child.update()


class Pane(_PaneMixin, QtWidgets.QWidget):
    """Content of a dock or a tab."""

    def __init__(self, parent=None, theme: Theme | None = None, base_size: int | None = None):
        super().__init__(parent)
        self.init_pane(theme, base_size)


class PaneDialog(_PaneMixin, QtWidgets.QDialog):
    """Dialog in the look of the design system."""

    def __init__(self, parent=None, theme: Theme | None = None, base_size: int | None = None):
        super().__init__(parent)
        self.init_pane(theme, base_size)


def theme_of(widget: QtWidgets.QWidget | None) -> Theme:
    """Theme of the pane a widget is in."""

    while widget is not None:
        if isinstance(widget, _PaneMixin):
            return widget.theme
        widget = widget.parentWidget()
    return style.current_theme()


class _Themed:
    """Widget that has to do something itself when the theme changes, mostly icons."""

    def apply_theme(self, theme: Theme) -> None:
        raise NotImplementedError

    def event(self, event: QtCore.QEvent) -> bool:
        if event.type() == QtCore.QEvent.Type.Show:  # only now it is surely inside its pane
            self.apply_theme(theme_of(self))
        return super().event(event)


# ---- layout and text -------------------------------------------------------------------

def vbox(*items, spacing: int = t.SPACE_S, margin: int = 0) -> QtWidgets.QVBoxLayout:
    return _box(QtWidgets.QVBoxLayout(), items, spacing, margin)


def hbox(*items, spacing: int = t.SPACE_S, margin: int = 0) -> QtWidgets.QHBoxLayout:
    return _box(QtWidgets.QHBoxLayout(), items, spacing, margin)


def _box(layout, items, spacing, margin):
    """Items are widgets, layouts or None for a stretch."""

    layout.setSpacing(spacing)
    layout.setContentsMargins(margin, margin, margin, margin)
    for item in items:
        if item is None:
            layout.addStretch(1)
        elif isinstance(item, QtWidgets.QLayout):
            layout.addLayout(item)
        else:
            layout.addWidget(item)
    return layout


def label(text: str, kind: str = 'text', wrap: bool = False) -> QtWidgets.QLabel:
    """Text in one of the steps title, heading, text, hint."""

    result = QtWidgets.QLabel(text)
    result.setTextFormat(Qt.TextFormat.PlainText)
    result.setProperty('kind', kind)
    result.setWordWrap(wrap)
    return result


def badge(text: str, state: str = 'neutral') -> QtWidgets.QLabel:
    """Short state: neutral, accent, success, warning, danger."""

    result = label(text, f'badge-{state}')
    result.setSizePolicy(QtWidgets.QSizePolicy.Policy.Maximum, QtWidgets.QSizePolicy.Policy.Maximum)
    return result


def line() -> QtWidgets.QFrame:
    result = QtWidgets.QFrame()
    result.setProperty('kind', 'line')
    result.setFixedHeight(1)
    return result


def holder(layout: QtWidgets.QLayout) -> QtWidgets.QWidget:
    """Widget without a look of its own around a layout."""

    result = QtWidgets.QWidget()
    result.setProperty('kind', 'plain')
    result.setLayout(layout)
    return result


class _ScrollArea(QtWidgets.QScrollArea):
    def minimumSizeHint(self) -> QtCore.QSize:
        size = super().minimumSizeHint()
        if self.widget() is not None:
            size.setWidth(max(size.width(), self.widget().minimumSizeHint().width() + 10))  # 10: scroll bar
        return size


def scroll(content: QtWidgets.QWidget) -> QtWidgets.QScrollArea:
    """Content that scrolls up and down; its width is never cut off."""

    area = _ScrollArea()
    area.setWidgetResizable(True)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    content.setProperty('kind', 'plain')
    area.setWidget(content)
    area.viewport().setAutoFillBackground(False)
    return area


def section(text: str) -> QtWidgets.QWidget:
    """Heading in the accent colour with a fine line below. It replaces frames around groups."""

    result = QtWidgets.QWidget()
    result.setProperty('kind', 'plain')
    result.setLayout(vbox(label(text, 'section'), line(), spacing=5))
    return result


class Card(QtWidgets.QWidget):
    """Floating surface with a soft shadow: what is being worked on right now. One per view."""

    def __init__(self, *items, spacing: int = t.SPACE_M, margin: int = t.SPACE_L):
        super().__init__()
        self.setLayout(vbox(*items, spacing=spacing, margin=margin + t.SHADOW_SIZE))

    def paintEvent(self, event):
        theme = theme_of(self)
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        size = t.SHADOW_SIZE
        rect = QtCore.QRectF(self.rect()).adjusted(size, size, -size, -size)
        shadow = QtGui.QColor(Qt.GlobalColor.black)
        shadow.setAlpha(4 if theme.dark else 1)
        painter.setBrush(shadow)
        for grow in range(size - 4, 0, -1):  # overlapping layers get darker towards the card
            painter.drawRoundedRect(rect.adjusted(-grow, -grow + 4, grow, grow + 4), t.RADIUS_L + grow,
                                    t.RADIUS_L + grow)
        painter.setPen(QtGui.QPen(QtGui.QColor(theme.border), 1))
        painter.setBrush(QtGui.QColor(theme.surface))
        painter.drawRoundedRect(rect.adjusted(0.5, 0.5, -0.5, -0.5), t.RADIUS_L, t.RADIUS_L)


class ElidedLabel(QtWidgets.QLabel):
    """One line that is cut with … when it does not fit. The tooltip has the whole text."""

    def __init__(self, text: str, kind: str = 'text'):
        super().__init__(text)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setProperty('kind', kind)
        self.setToolTip(text)
        self.setSizePolicy(QtWidgets.QSizePolicy.Policy.Ignored, QtWidgets.QSizePolicy.Policy.Preferred)
        self.setMinimumWidth(40)

    def paintEvent(self, event):
        painter = QtGui.QPainter(self)
        painter.setPen(self.palette().color(QtGui.QPalette.ColorRole.WindowText))
        text = self.fontMetrics().elidedText(self.text(), Qt.TextElideMode.ElideRight, self.width())
        painter.drawText(self.rect(), int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft), text)


# ---- controls --------------------------------------------------------------------------

class Button(_Themed, QtWidgets.QPushButton):
    """kind: primary (one per view), secondary, quiet (text only), danger, pill (small, shows a value)."""

    def __init__(self, text: str, kind: str = 'secondary', icon_name: str | None = None):
        super().__init__(text)
        self.setProperty('kind', kind)
        self._icon_name = icon_name
        self.setIconSize(QtCore.QSize(t.ICON_SIZE, t.ICON_SIZE))
        self.setAutoDefault(False)

    def apply_theme(self, theme: Theme) -> None:
        if self._icon_name:
            colors = {'primary': theme.on_accent, 'quiet': theme.text_muted, 'danger': theme.danger}
            self.setIcon(icon(self._icon_name, theme, colors.get(self.property('kind'), theme.text)))


class LinkLabel(QtWidgets.QLabel):
    """Text that opens something with a click or Return. Unlike a button it can wrap."""

    clicked = pyqtSignal()

    def __init__(self, text: str):
        super().__init__(text)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setWordWrap(True)
        self.setProperty('kind', 'link')
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName(text)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit()

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.clicked.emit()
        else:
            super().keyPressEvent(event)


class IconButton(_Themed, QtWidgets.QToolButton):
    """Icon without text. The tooltip is also the name for screen readers."""

    def __init__(self, icon_name: str, tooltip: str):
        super().__init__()
        self._icon_name = icon_name
        self.setToolTip(tooltip)
        self.setAccessibleName(tooltip)
        self.setIconSize(QtCore.QSize(t.ICON_SIZE, t.ICON_SIZE))
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def apply_theme(self, theme: Theme) -> None:
        self.setIcon(icon(self._icon_name, theme))


class SearchField(_Themed, QtWidgets.QLineEdit):
    def __init__(self, placeholder: str):
        super().__init__()
        self.setPlaceholderText(placeholder)
        self.setClearButtonEnabled(True)
        self._action = self.addAction(QtGui.QIcon(), QtWidgets.QLineEdit.ActionPosition.LeadingPosition)

    def apply_theme(self, theme: Theme) -> None:
        self._action.setIcon(icon('search', theme))


class ComboBox(QtWidgets.QComboBox):
    """Combo box with a drawn arrow: the stylesheet would need an image file for it."""

    def paintEvent(self, event):
        super().paintEvent(event)
        theme = theme_of(self)
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        painter.setPen(QtGui.QPen(QtGui.QColor(theme.text_muted if self.isEnabled() else theme.text_disabled), 1.6,
                                  cap=Qt.PenCapStyle.RoundCap, join=Qt.PenJoinStyle.RoundJoin))
        x, y = self.width() - 16, self.height() / 2
        painter.drawPolyline([QtCore.QPointF(x - 4, y - 2), QtCore.QPointF(x, y + 2), QtCore.QPointF(x + 4, y - 2)])


class CheckBox(QtWidgets.QCheckBox):
    """Check box with a drawn tick, for the same reason as the arrow of ComboBox."""

    def paintEvent(self, event):
        super().paintEvent(event)
        if not self.isChecked():
            return
        option = QtWidgets.QStyleOptionButton()
        self.initStyleOption(option)
        rect = QtCore.QRectF(self.style().subElementRect(
            QtWidgets.QStyle.SubElement.SE_CheckBoxIndicator, option, self))
        theme = theme_of(self)
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        painter.setPen(QtGui.QPen(QtGui.QColor(theme.on_accent if self.isEnabled() else theme.text_disabled), 1.8,
                                  cap=Qt.PenCapStyle.RoundCap, join=Qt.PenJoinStyle.RoundJoin))
        center = rect.center()
        painter.drawPolyline([center + QtCore.QPointF(*p) for p in ((-3.6, 0.2), (-1.0, 2.8), (3.8, -2.6))])


class Segmented(QtWidgets.QWidget):
    """A few exclusive choices next to each other, e.g. the status of a relation."""

    changed = pyqtSignal(object)

    def __init__(self, choices: list[tuple[object, str]], value: object = None):
        super().__init__()
        self.setProperty('kind', 'segmented')
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setSizePolicy(QtWidgets.QSizePolicy.Policy.Maximum, QtWidgets.QSizePolicy.Policy.Fixed)
        self._group = QtWidgets.QButtonGroup(self)
        self._values = [v for v, _ in choices]
        layout = hbox(spacing=0)
        for i, (_, text) in enumerate(choices):
            button = QtWidgets.QPushButton(text)
            button.setCheckable(True)
            button.setAutoDefault(False)
            self._group.addButton(button, i)
            layout.addWidget(button)
        self.setLayout(layout)
        self.set_value(self._values[0] if value is None else value)
        self._group.idClicked.connect(lambda i: self.changed.emit(self._values[i]))

    def value(self) -> object:
        return self._values[self._group.checkedId()]

    def set_value(self, value: object) -> None:
        self._group.button(self._values.index(value)).setChecked(True)


class ChoicePill(QtWidgets.QPushButton):
    """Small button that shows a value and offers the others in a menu, e.g. type or status."""

    changed = pyqtSignal(object)

    def __init__(self, name: str, choices: list[tuple[object, str]], value: object = None):
        super().__init__()
        self.setProperty('kind', 'pill')
        self.setAutoDefault(False)
        self._name, self._choices = name, dict(choices)
        menu = QtWidgets.QMenu(self)
        for key, text in choices:
            menu.addAction(text).triggered.connect(lambda _=False, k=key: self._choose(k))
        self.setMenu(menu)
        self.set_value(choices[0][0] if value is None else value)

    def _choose(self, value: object) -> None:
        if value != self._value:
            self.set_value(value)
            self.changed.emit(value)

    def value(self) -> object:
        return self._value

    def set_value(self, value: object) -> None:
        self._value = value
        self.setText(self._choices[value])
        self.setToolTip(self._name)
        self.setAccessibleName(f"{self._name}: {self._choices[value]}")


# ---- codes, relations and evidence -----------------------------------------------------

class ColorDot(QtWidgets.QWidget):
    """Colour of a code (filled) or of a relation type (ring)."""

    def __init__(self, color: str | None, ring: bool = False):
        super().__init__()
        self._color, self._ring = color, ring
        self.setFixedSize(12, 12)

    def set_color(self, color: str | None) -> None:
        self._color = color
        self.update()

    def paintEvent(self, event):
        painter = QtGui.QPainter(self)
        draw_dot(painter, QtCore.QRectF(self.rect()), self._color, theme_of(self), self._ring)


def draw_dot(painter: QtGui.QPainter, rect: QtCore.QRectF, color: str | None, theme: Theme, ring: bool) -> None:
    painter.save()
    painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
    outline = QtGui.QColor(readable(color, theme))
    if ring:
        painter.setPen(QtGui.QPen(outline, t.MARK_WIDTH))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(rect.adjusted(1.5, 1.5, -1.5, -1.5))
    else:
        # The code's own colour, as in the text; the outline keeps pale colours visible.
        painter.setPen(QtGui.QPen(outline, 1))
        painter.setBrush(QtGui.QColor(color) if color else outline)
        painter.drawEllipse(rect.adjusted(1, 1, -1, -1))
    painter.restore()


class Chip(QtWidgets.QFrame):
    """A code, category, segment or passage as a part of a relation. Del or × removes it."""

    removed = pyqtSignal()
    _removable = False  # Qt sends events before __init__ is through

    def __init__(self, text: str, color: str | None = None, icon_name: str | None = None, removable: bool = True):
        super().__init__()
        self.setProperty('kind', 'chip')
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus if removable else Qt.FocusPolicy.NoFocus)
        self.setAccessibleName(text)
        self._removable = removable
        layout = hbox(spacing=6)
        layout.setContentsMargins(4, 2, 3 if removable else 4, 2)
        if color:
            layout.addWidget(ColorDot(color))
        if icon_name:
            layout.addWidget(IconLabel(icon_name))
        layout.addWidget(ElidedLabel(text), 1)
        if removable:
            button = IconButton('remove', tr("Remove"))
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # the chip itself has the focus
            button.setIconSize(QtCore.QSize(14, 14))
            button.clicked.connect(self.removed)
            policy = button.sizePolicy()
            policy.setRetainSizeWhenHidden(True)
            button.setSizePolicy(policy)
            button.hide()  # only with the mouse or the focus on the chip
            self._button = button
            layout.addWidget(button)
        self.setLayout(layout)

    def event(self, event: QtCore.QEvent) -> bool:
        kinds = QtCore.QEvent.Type
        if self._removable and event.type() in (kinds.Enter, kinds.Leave, kinds.FocusIn, kinds.FocusOut):
            self._button.setVisible(event.type() in (kinds.Enter, kinds.FocusIn)
                                    or (event.type() == kinds.Leave and self.hasFocus()))
        return super().event(event)

    def keyPressEvent(self, event):
        if self._removable and event.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self.removed.emit()
        else:
            super().keyPressEvent(event)


class IconLabel(_Themed, QtWidgets.QLabel):
    """Icon as part of a text. color: name of a Theme field."""

    def __init__(self, icon_name: str, color: str = 'text_muted', size: int = t.ICON_SIZE):
        super().__init__()
        self._icon_name, self._color, self._size = icon_name, color, size
        self.setFixedSize(size, size)

    def apply_theme(self, theme: Theme) -> None:
        self.setPixmap(icon(self._icon_name, theme, getattr(theme, self._color)).pixmap(
            QtCore.QSize(self._size, self._size), self.devicePixelRatioF()))


class RoleField(QtWidgets.QFrame):
    """One role of a relation with its members; also the target for drag and drop (UI-02)."""

    add_clicked = pyqtSignal()

    def __init__(self, name: str, rule: str = ""):
        super().__init__()
        self.setProperty('kind', 'drop')
        self._chips = vbox(spacing=0)
        self._hint = label(tr("Drag codes, categories or segments here"), 'hint', wrap=True)
        add = Button(tr("Add …"), 'quiet', 'add')
        add.clicked.connect(self.add_clicked)
        header = hbox(label(name, 'section'), None, label(rule, 'hint'))
        self.setLayout(vbox(vbox(header, line(), spacing=5), self._chips, self._hint, hbox(add, None), None,
                            spacing=t.SPACE_XS, margin=t.SPACE_XS))

    def add_chip(self, chip: Chip) -> None:
        self._chips.addWidget(chip)
        self._hint.hide()
        chip.removed.connect(lambda: self.remove_chip(chip))

    def remove_chip(self, chip: Chip) -> None:
        self._chips.removeWidget(chip)
        chip.hide()
        chip.deleteLater()
        self._hint.setVisible(self._chips.count() == 0)

    def chips(self) -> list[Chip]:
        return [self._chips.itemAt(i).widget() for i in range(self._chips.count())]

    def set_active(self, active: bool) -> None:
        """Show that the dragged items can be dropped here."""

        self.setProperty('kind', 'drop-active' if active else 'drop')
        self.style().unpolish(self)
        self.style().polish(self)


class Quote(QtWidgets.QWidget):
    """Evidence: the passage with its source, marked with the dashed line of the type.
    A click or Return asks to show the passage in its source."""

    clicked = pyqtSignal()

    def __init__(self, text: str, source: str, color: str | None, icon_name: str = 'text'):
        super().__init__()
        self._color = color
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName(f"{text} ({source})")
        layout = vbox(label(text, wrap=True), hbox(IconLabel(icon_name, size=14), ElidedLabel(source, 'hint')),
                      spacing=t.SPACE_XS)
        layout.setContentsMargins(t.SPACE_M, 2, 0, 2)
        self.setLayout(layout)

    def set_color(self, color: str | None) -> None:
        self._color = color
        self.update()

    def paintEvent(self, event):
        painter = QtGui.QPainter(self)
        if self.hasFocus():
            painter.setPen(QtGui.QPen(QtGui.QColor(theme_of(self).accent), 1))
            painter.drawRect(self.rect().adjusted(0, 0, -1, -1))
        painter.setPen(dashed_pen(self._color, theme_of(self)))
        painter.drawLine(1, 2, 1, self.height() - 2)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit()

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.clicked.emit()
        else:
            super().keyPressEvent(event)


def dashed_pen(color: str | None, theme: Theme) -> QtGui.QPen:
    """The line that stands for evidence of a relation in all views (UI-03)."""

    pen = QtGui.QPen(QtGui.QColor(readable(color, theme, 4.5)), t.MARK_WIDTH)  # thin line, so more than 3:1
    pen.setDashPattern([3, 2])
    pen.setCapStyle(Qt.PenCapStyle.FlatCap)
    return pen


class Banner(QtWidgets.QFrame):
    """Message inside a view. state: neutral, success, warning, danger."""

    def __init__(self, text: str, state: str = 'neutral', action: Button | None = None):
        super().__init__()
        self.setProperty('kind', f'banner-{state}')
        icon_name, color = {'neutral': ('info', 'text_muted')}.get(state, (state, state))
        layout = hbox(IconLabel(icon_name, color, 18), label(text, wrap=True))
        layout.setContentsMargins(t.SPACE_M, t.SPACE_S, t.SPACE_M, t.SPACE_S)
        layout.setStretch(1, 1)
        if action is not None:
            layout.addWidget(action)
        self.setLayout(layout)


class EmptyState(QtWidgets.QWidget):
    """What a view is for and how to begin, while it has no content."""

    def __init__(self, icon_name: str, title: str, text: str, action: Button | None = None):
        super().__init__()
        self.setProperty('kind', 'plain')
        widgets = [IconLabel(icon_name, size=32), label(title, 'heading'), label(text, 'hint', wrap=True)]
        if action is not None:
            widgets.append(action)
        layout = vbox(None, spacing=t.SPACE_S, margin=t.SPACE_XL)
        for widget in widgets:
            if isinstance(widget, QtWidgets.QLabel) and widget.wordWrap():
                widget.setAlignment(Qt.AlignmentFlag.AlignHCenter)
                layout.addWidget(widget)
            else:
                layout.addWidget(widget, 0, Qt.AlignmentFlag.AlignHCenter)
        layout.addStretch(1)
        self.setLayout(layout)


class Tree(QtWidgets.QTreeWidget):
    """Tree without frame; the selected row is a rounded bar over the whole width.
    whole: as high as its rows, without scrolling (short fixed lists)."""

    def __init__(self, whole: bool = False):
        super().__init__()
        if whole:
            self.setRootIsDecorated(False)
            self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            self.setSizeAdjustPolicy(self.SizeAdjustPolicy.AdjustToContents)
            self.setSizePolicy(QtWidgets.QSizePolicy.Policy.Preferred, QtWidgets.QSizePolicy.Policy.Fixed)
        self.setHeaderHidden(True)
        self.setMouseTracking(True)
        self.setIndentation(16)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setItemDelegate(RowDelegate(self))

    def drawRow(self, painter, option, index):
        theme = theme_of(self)
        hovered = self.indexAt(self.viewport().mapFromGlobal(QtGui.QCursor.pos())) == index and self.underMouse()
        if self.selectionModel().isSelected(index) or hovered:
            painter.save()
            painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
            painter.setPen(QtGui.QPen(QtGui.QColor(theme.accent), 1)
                           if self.hasFocus() and self.currentIndex() == index else Qt.PenStyle.NoPen)
            painter.setBrush(QtGui.QColor(theme.selected if self.selectionModel().isSelected(index) else theme.hover))
            painter.drawRoundedRect(QtCore.QRectF(option.rect).adjusted(0.5, 0.5, -0.5, -0.5), t.RADIUS_S, t.RADIUS_S)
            painter.restore()
        super().drawRow(painter, option, index)


def fold(text: str, metrics: QtGui.QFontMetrics | QtGui.QFontMetricsF, width: float, lines: int = 2) -> str:
    """Break a name into lines of this width; what does not fit into the last one is cut off."""

    words, found = text.split(), [""]
    while words:
        longer = f"{found[-1]} {words[0]}".strip()
        if len(found) == lines or not found[-1] or metrics.horizontalAdvance(longer) <= width:
            found[-1] = longer
            words.pop(0)
        else:
            found.append("")
    return "\n".join(metrics.elidedText(line, Qt.TextElideMode.ElideRight, int(width + 1)) for line in found)


def fill_row(item: QtWidgets.QTreeWidgetItem, count: int | None = None, color: str | None = None,
             icon_name: str | None = None, warning: str = "", bold: bool = False, code: bool = False,
             note: str = "") -> QtWidgets.QTreeWidgetItem:
    """Set what RowDelegate shows. warning: what is wrong, shown as tooltip."""

    for role, value in ((COUNT_ROLE, count), (COLOR_ROLE, color), (ICON_ROLE, icon_name), (WARN_ROLE, bool(warning)),
                        (CODE_ROLE, code), (NOTE_ROLE, note)):
        item.setData(0, role, value)
    if bold:
        font = QtGui.QFont()
        font.setWeight(QtGui.QFont.Weight.DemiBold)
        item.setFont(0, font)
    item.setToolTip(0, warning or item.text(0))
    return item


class RowDelegate(QtWidgets.QStyledItemDelegate):
    """Row of a tree or list: colour or icon, name, number in brackets, warning (UI-01).
    The row reads the roles at the top of this file; fill_row() sets them."""

    def sizeHint(self, option, index):
        size = super().sizeHint(option, index)
        return QtCore.QSize(size.width() + 60, max(size.height(), option.fontMetrics.height() + 11))

    def paint(self, painter, option, index):
        theme = theme_of(option.widget)
        painter.save()
        rect = option.rect.adjusted(4, 0, -6, 0)
        middle = rect.center().y() + 1
        color, icon_name = index.data(COLOR_ROLE), index.data(ICON_ROLE)
        if icon_name:
            icon(icon_name, theme).paint(painter, QtCore.QRect(rect.left(), middle - 8, 16, 16))
            rect.setLeft(rect.left() + 22)
        elif color:
            draw_dot(painter, QtCore.QRectF(rect.left() + 2, middle - 6, 12, 12), color, theme,
                     ring=not index.data(CODE_ROLE))
            rect.setLeft(rect.left() + 22)
        else:
            rect.setLeft(rect.left() + 10)  # below the name of the type, not below its colour
        if index.data(WARN_ROLE):
            icon('warning', theme, theme.warning).paint(painter, QtCore.QRect(rect.right() - 16, middle - 8, 16, 16))
            rect.setRight(rect.right() - 22)
        count = index.data(COUNT_ROLE)
        count_text = (index.data(NOTE_ROLE) or "") if count is None else f"({count})"
        if count is None:
            count_text = option.fontMetrics.elidedText(count_text, Qt.TextElideMode.ElideRight, rect.width() // 3)
        count_width = option.fontMetrics.horizontalAdvance(count_text) + 8 if count_text else 0
        font = QtGui.QFont(option.font)
        stored = index.data(Qt.ItemDataRole.FontRole)
        if stored is not None:
            font = stored.resolve(font)
        painter.setFont(font)
        metrics = QtGui.QFontMetrics(font)
        text = metrics.elidedText(str(index.data() or ""), Qt.TextElideMode.ElideRight, rect.width() - count_width)
        flags = int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
        painter.setPen(QtGui.QColor(theme.text))
        painter.drawText(rect, flags, text)
        if count_text:
            painter.setFont(option.font)
            painter.setPen(QtGui.QColor(theme.text_muted))
            painter.drawText(rect.adjusted(metrics.horizontalAdvance(text) + 6, 0, 0, 0), flags, count_text)
        painter.restore()
