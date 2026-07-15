import sys
import os
from PyQt5.QtCore import Qt, QSize
from PyQt5.QtWidgets import QApplication, QLabel, QGraphicsOpacityEffect
from PyQt5.QtGui import QPixmap, QIcon
from qfluentwidgets import FluentWindow, NavigationItemPosition, FluentIcon

from sub_pages import SubPage

### directory definition ###

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
GUI_DIR = os.path.join(BASE_DIR, "gui")
RES_DIR = os.path.join(BASE_DIR, "res")

class MainWindow(FluentWindow):
    def __init__(self):
        super().__init__()

        # Fixed window size
        self.setFixedSize(850, 600)

        # Disable maximize button on the custom title bar
        self.titleBar.maxBtn.hide()
        self.titleBar.setDoubleClickEnabled(False)

        # Background load
        bg_path = os.path.join(RES_DIR, "bofaith-resized.png")
        self.bg_label = QLabel(self.stackedWidget)
        self.bg_label.setScaledContents(True)
        pixmap = QPixmap(bg_path)
        self.bg_label.setPixmap(pixmap)
        self.bg_label.setFixedSize(800, 600)   
        self.bg_label.move(0, 0)              
        self.bg_label.resize(self.stackedWidget.size())
        opacity_effect = QGraphicsOpacityEffect()
        opacity_effect.setOpacity(0.3)  # Opacity cotrol here
        self.bg_label.setGraphicsEffect(opacity_effect)
        self.bg_label.lower()  # send to bottom

        # Load sub-interfaces and set objectName as routeKey
        self.home_interface = SubPage(os.path.join(GUI_DIR, "home.ui"))
        self.home_interface.setObjectName("home_interface")
        self.stackedWidget.addWidget(self.home_interface)

        self.readres_interface = SubPage(os.path.join(GUI_DIR, "readres.ui"))
        self.readres_interface.setObjectName("readres_interface")
        self.stackedWidget.addWidget(self.readres_interface)

        self.ansparse_interface = SubPage(os.path.join(GUI_DIR, "ansparse.ui"))
        self.ansparse_interface.setObjectName("ansparse_interface")
        self.stackedWidget.addWidget(self.ansparse_interface)

        self.log_interface = SubPage(os.path.join(GUI_DIR, "log.ui"))
        self.log_interface.setObjectName("log_interface")
        self.stackedWidget.addWidget(self.log_interface)

        self.settings_interface = SubPage(os.path.join(GUI_DIR, "settings.ui"))
        self.settings_interface.setObjectName("settings_interface")
        self.stackedWidget.addWidget(self.settings_interface)

        self.about_interface = SubPage(os.path.join(GUI_DIR, "about.ui"))
        self.about_interface.setObjectName("about_interface")
        self.stackedWidget.addWidget(self.about_interface)

        self.about_interface.avaB.setImage(os.path.join(RES_DIR, "avatarB.png"))
        self.about_interface.avaB.setRadius(22)          
        self.about_interface.avaB.scaledToWidth(45)     
        self.about_interface.avaG.setImage(os.path.join(RES_DIR, "avatarG.png"))
        self.about_interface.avaG.setRadius(23)          
        self.about_interface.avaG.scaledToWidth(45)     
        self.about_interface.ava.setImage(os.path.join(RES_DIR, "avatar.png"))
        self.about_interface.ava.setRadius(22)          
        self.about_interface.ava.scaledToWidth(45)   

        # Add navigation items
        self.addSubInterface(self.home_interface, FluentIcon.HOME, "主页")
        self.addSubInterface(self.readres_interface, FluentIcon.LIBRARY, "读取试卷")
        self.addSubInterface(self.ansparse_interface, FluentIcon.DEVELOPER_TOOLS, "答案解析")
        self.addSubInterface(self.log_interface, FluentIcon.DOCUMENT, "日志")
        self.addSubInterface(self.settings_interface, FluentIcon.SETTING, "设置", NavigationItemPosition.BOTTOM)
        self.addSubInterface(self.about_interface, FluentIcon.INFO, "关于", NavigationItemPosition.BOTTOM)

        self.setWindowTitle("ETSAnsReader")
        icon_path = os.path.join(BASE_DIR, "famicon.ico")
        if os.path.exists(icon_path):
            self.setWindowIcon(QIcon(icon_path))
        self.switchTo(self.home_interface)

