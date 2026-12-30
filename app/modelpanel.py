"""The window where the user chooses what the Models panel shows: which models, in what order, under what names, their daily limits, and who gets the hard questions.

What he chooses is kept by brains.py in models.json. Hiding a model only takes it out of the panel. It can still step in when the others can't answer, and then it shows."""
import re

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox, QComboBox, QDialog, QHBoxLayout, QLabel, QLineEdit, QPushButton, QSpinBox, QVBoxLayout, QWidget

import brains

WANTS = re.compile(r"(?:open |show me )?(?:customi[sz]e|edit|change|choose|set up) (?:the |my |your )?models? (?:panel|card|box|list|window)|(?:customi[sz]e|edit) (?:the |my |your )?models|(?:change|choose|pick) (?:which|what) models (?:it|you|the panel|the card|he)(?:'s| is|'re| are)? shows?(?:ing)?")


def wants(t):
    """Is this about the window? t is what he said without the polite words."""
    return bool(WANTS.fullmatch(t.strip(" .!?")))


class Editor(QDialog):
    def __init__(self, hud, font):
        super().__init__(hud)
        self.hud, self.lines = hud, []
        self.setWindowTitle("Models panel")
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setFont(font(15))
        box = QVBoxLayout(self)
        box.setContentsMargins(20, 18, 20, 18); box.setSpacing(8)
        box.addWidget(QLabel("Tick the models you want to see. The arrows change the order."))
        self.list = QVBoxLayout()
        self.list.setSpacing(6)
        box.addLayout(self.list)
        for b in brains.rows():
            self.add(b)
        row = QHBoxLayout()
        row.addWidget(QLabel("Hard questions go to"))
        self.hard = QComboBox()
        self.hard.addItem("the model I chose", "")
        for b in brains.TALKS:
            if b not in brains.HOME:
                self.hard.addItem(brains.BRAINS[b]["name"], b)
        self.hard.setCurrentIndex(max(0, self.hard.findData(brains.DATA["hard"])))
        self.hard.setToolTip("Used when an online model is chosen. With a local model chosen, everything stays on this PC.")
        row.addWidget(self.hard, 1)
        box.addLayout(row)
        self.sums = QCheckBox("Show all requests together")
        self.sums.setChecked(brains.DATA["sums"])
        self.money = QCheckBox("Show what Haiku cost this month")
        self.money.setChecked(brains.DATA["money"])
        box.addWidget(self.sums); box.addWidget(self.money)
        end = QHBoxLayout()
        end.addWidget(self.push("Back to normal", self.normal))
        end.addStretch(1)
        end.addWidget(self.push("Cancel", self.reject))
        keep = self.push("Save", self.keep)
        keep.setDefault(True)
        end.addWidget(keep)
        box.addLayout(end)
        self.arrows()

    def push(self, label, fn):
        b = QPushButton(label, clicked=lambda: fn())
        b.setMinimumHeight(34); b.setAutoDefault(False)
        return b

    def add(self, b):
        line = QWidget()
        line.b = b
        across = QHBoxLayout(line)
        across.setContentsMargins(0, 0, 0, 0)
        line.show_it = QCheckBox()
        line.show_it.setChecked(b not in brains.DATA["hidden"])
        line.show_it.setToolTip("Show it in the panel")
        line.real = self.hud.real_name(b)
        line.name = QLineEdit(brains.DATA["names"].get(b, line.real))
        line.name.setToolTip("You can give it another name. Leave it empty for the real one")
        line.name.setMaxLength(60); line.name.setMinimumWidth(260)
        across.addWidget(line.show_it); across.addWidget(line.name, 1)
        line.most = None
        if brains.limit(b) is not None:
            line.most = QSpinBox()
            line.most.setRange(0, 100000); line.most.setValue(brains.limit(b)); line.most.setSuffix(" a day"); line.most.setMinimumWidth(130)
            line.most.setToolTip("The most requests it may get in a day")
            across.addWidget(line.most)
        else:
            free = QLabel("No limit")
            free.setMinimumWidth(130)
            across.addWidget(free)
        line.up, line.down = self.push("▲", lambda: self.move_line(line, -1)), self.push("▼", lambda: self.move_line(line, 1))
        for a in (line.up, line.down):
            a.setFixedWidth(38); across.addWidget(a)
        self.lines.append(line)
        self.list.addWidget(line)

    def move_line(self, line, by):
        at = self.lines.index(line)
        to = max(0, min(len(self.lines) - 1, at + by))
        self.lines.insert(to, self.lines.pop(at))
        self.list.removeWidget(line)
        self.list.insertWidget(to, line)
        self.arrows()

    def arrows(self):
        for i, line in enumerate(self.lines):
            line.up.setEnabled(i > 0); line.down.setEnabled(i < len(self.lines) - 1)

    def normal(self):
        """The order, names and ticks from the start. The limits stay, and nothing is kept before Save."""
        for to, b in enumerate(brains.BRAINS):
            line = next(x for x in self.lines if x.b == b)
            self.move_line(line, to - self.lines.index(line))
            line.show_it.setChecked(True); line.name.setText(line.real)
        self.hard.setCurrentIndex(self.hard.findData("helium"))
        self.sums.setChecked(True); self.money.setChecked(True)

    def keep(self):
        brains.customize([x.b for x in self.lines], [x.b for x in self.lines if not x.show_it.isChecked()], {x.b: "" if x.name.text().strip() == x.real else x.name.text() for x in self.lines},
                         {x.b: x.most.value() for x in self.lines if x.most}, self.hard.currentData(), self.sums.isChecked(), self.money.isChecked())
        self.hud.models_changed()
        self.accept()
