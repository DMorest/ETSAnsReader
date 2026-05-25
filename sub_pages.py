from PyQt5.QtWidgets import QWidget
from PyQt5.uic import loadUi

class SubPage(QWidget):
    def __init__(self, ui_path, parent=None):
        super().__init__()
        loadUi(ui_path, self)