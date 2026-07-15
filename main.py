import sys
import os
import random
import string
import re
import json
import glob
from datetime import datetime
from PyQt5.QtCore import Qt, QTimer, QObject, pyqtSignal, QMutex, QMutexLocker, pyqtSlot, QThread, QSharedMemory, QSettings, QMetaObject, Q_ARG
from PyQt5.QtGui import QPixmap, QKeySequence, QFont, QFontDatabase
from PyQt5.QtWidgets import QApplication, QButtonGroup, QRadioButton, QLabel, QMessageBox, QVBoxLayout, QWidget, QTextEdit
from qfluentwidgets import setTheme, Theme, qconfig, InfoBar, InfoBarPosition, FluentIcon
from pynput import keyboard
import subprocess          
import winreg
import psutil
import win32gui
import win32con
import traceback
import threading
import webbrowser
import ctypes
from pathlib import Path   

from MainWindow import MainWindow
from hotkey import HotkeyListener, normalize_key

### directory definition ###

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
RES_DIR = os.path.join(BASE_DIR, "res")

class QtLogger(QObject):
    new_log = pyqtSignal(str)  

    def __init__(self, log_dir="logs"):
        super().__init__()
        self.log_dir = log_dir
        os.makedirs(self.log_dir, exist_ok=True)
        
        today = datetime.now().strftime("%Y-%m-%d")
        self.log_file_path = os.path.join(self.log_dir, f"ETSAnsReader-{today}.log")
        
        self.log_file = open(self.log_file_path, "a", encoding="utf-8")
        
        self.original_stdout = sys.stdout
        self.original_stderr = sys.stderr
        
        self.mutex = QMutex()
        
        self.new_log.connect(self._append_to_ui, Qt.QueuedConnection)
        
        sys.stdout = self
        sys.stderr = self

    def write(self, text):
        """output log when use print()"""
        if not text or text.strip() == "":
            return
        
        # lock the thread
        lock = QMutexLocker(self.mutex)
        
        timestamp = datetime.now().strftime("[%H:%M:%S] ")

        lines = text.splitlines(True)
        prefixed_lines = []
        for line in lines:
            if line.strip() == "":
                if line.endswith('\n'):
                    prefixed_lines.append(line)
                else:
                    prefixed_lines.append('\n')
            else:
                if line.endswith('\n'):
                    prefixed_lines.append(timestamp + line)
                else:
                    prefixed_lines.append(timestamp + line + '\n')
        prefixed_text = ''.join(prefixed_lines)    

        # 1. wrt file
        self.log_file.write(prefixed_text)
        self.log_file.flush()   
        
        # 2. signal main thread
        self.new_log.emit(prefixed_text)
        
        # 3. write to console log (only for debug, when actual use no console)
        if self.original_stdout:
            console_text = text
            if console_text and not console_text.endswith('\n'):
                console_text += '\n'
            self.original_stdout.write(console_text)
            self.original_stdout.flush()
    
    def flush(self):
        if self.log_file:
            self.log_file.flush()
    
    def _append_to_ui(self, text):
        if hasattr(self, 'text_browser') and self.text_browser:
            self.text_browser.moveCursor(self.text_browser.textCursor().End)
            self.text_browser.insertPlainText(text)
            self.text_browser.ensureCursorVisible()
    
    def set_text_browser(self, browser):
        self.text_browser = browser
    
    def close(self):
        sys.stdout = self.original_stdout
        sys.stderr = self.original_stderr
        if self.log_file:
            self.log_file.close()


class AppController(QObject):
    def __init__(self):
        super().__init__()
        self.window = MainWindow()
        self.settings = QSettings('ETSAnsReader', 'ETSAnsReader')
        self.is_hidden = False
        token_chars = string.ascii_letters + string.digits
        self.session_token = ''.join(random.choices(token_chars, k=10))
        self.window.about_interface.label_4.setText(f"会话标识码: {self.session_token}")
        self.window.stackedWidget.setCurrentWidget(self.window.home_interface)
        route_key = self.window.home_interface.objectName()
        self.window.navigationInterface.panel.setCurrentItem(route_key)
        self.hotkey_listener = None
        self.paper_button_group = None
        self.init_hotkey_ui()
        self.init_boss_key()
                
        # Logger
        self.logger = QtLogger()
        log_browser = self.window.log_interface.logBrowser
        self.logger.set_text_browser(log_browser)
        print("Main process initialization success!")

        # Tip function     <--completely useless        
        self.tips = []                  # Store tip.txt into string array
        self.load_tips()                # defined below
        self.setup_tip_updater() 

        # ETS launcher at Home
        self.ets_launch_btn = self.window.home_interface.ets_launch_button
        self.ets_launch_btn.clicked.connect(self.on_ets_launch)

        # Readres trigger at Home
        self.readdir_btn = self.window.home_interface.readdir_button
        self.readdir_btn.clicked.connect(self.on_readdir_clicked)

        # Help at Home
        self.help_btn = self.window.home_interface.help_button
        self.help_btn.clicked.connect(self.on_help_clicked)

        # Hyperlinks
        self.bilibili_btn = self.window.home_interface.bilibili_button
        self.bilibili_btn.setUrl("https://space.bilibili.com/442631701")
        self.github_btn = self.window.home_interface.github_button
        self.github_btn.setUrl("https://github.com/DMorest")
        self.bilibili_btn2 = self.window.about_interface.pushButton_2
        self.bilibili_btn2.setUrl("https://space.bilibili.com/442631701")
        self.github_btn2 = self.window.about_interface.pushButton_3
        self.github_btn2.setUrl("https://github.com/DMorest")
        self.donate_btn = self.window.about_interface.pushButton_4
        self.donate_btn.setUrl("https://afdian.com")

        # Readres trigger at Readres
        self.readres_readdir_btn = self.window.readres_interface.readdir_button
        self.readres_readdir_btn.clicked.connect(self.readres)

        # Parse button at Readres
        self.parse_btn = self.window.readres_interface.parse_button
        self.parse_btn.clicked.connect(self.on_parse_clicked)

        # Export at AnsParse
        self.export_btn = self.window.ansparse_interface.export_button
        self.export_btn.clicked.connect(self.on_export_clicked)

        # Preview at AnsParse
        self.preview_btn = self.window.ansparse_interface.prev_button
        self.preview_btn.clicked.connect(self.on_preview_clicked)

        # Report issue at Log
        self.issue_btn = self.window.log_interface.issueButton
        self.issue_btn.clicked.connect(self.on_issue_clicked)

        # Autostart at Settings
        self.auto_start_cb = self.window.settings_interface.autoStartCheckBox
        self.auto_start_cb.stateChanged.connect(self.on_auto_start_changed)
        self.init_auto_start_state()

        # FollowStart at Settings
        self.follow_checkbox = self.window.settings_interface.followStartCheckBox
        self.follow_checkbox.toggled.connect(self.on_follow_toggled)
        self._sync_follow_state()

        # Opacity slider for background
        self.opacity_slider = self.window.settings_interface.horizontalSlider
        self.opacity_slider.setRange(0, 100)
        self.opacity_slider.setValue(30) 
        self.opacity_slider.valueChanged.connect(self.on_opacity_changed)
        self.on_opacity_changed(self.opacity_slider.value())
        saved_opacity = self.settings.value('background_opacity', 30, type=int)
        self.opacity_slider.setValue(saved_opacity)

        # Bg switch at Settings
        self.bg_switch = self.window.settings_interface.label_13
        self.bg_switch.checkedChanged.connect(self.on_background_toggled)
        bg_enabled = self.settings.value('background_enabled', True, type=bool)
        self.bg_switch.blockSignals(True)
        self.bg_switch.setChecked(bg_enabled)
        self.bg_switch.blockSignals(False)
        self.on_background_toggled(bg_enabled)

        # Theme switch ButtonGroup at Settings
        self.window.settings_interface.appearanceBGroup.buttonClicked.connect(self.on_theme_button_clicked)
        self.init_theme()

        # Connect the global themeChanged signal to the background change slot
        qconfig.themeChanged.connect(self.on_theme_changed)
        self.on_theme_changed()

        # Reparse at AnsParse
        self.current_parsing_folder = None
        self.reparse_btn = self.window.ansparse_interface.pushButton
        self.reparse_btn.clicked.connect(self.on_reparse_clicked)

        # UpdCheck at AnsParse
        self.update_btn = self.window.about_interface.pushButton
        self.update_btn.clicked.connect(self.on_update_clicked)

        # Parse Type ComboBox at Readres
        self.parse_type_combo = self.window.readres_interface.comboBox
        self.parse_type_combo.clear()
        self.parse_type_combo.addItems(["上海高中英语听说", "北京高中英语听说", "深圳高中英语听说"])
        self.parse_type_combo.setPlaceholderText("选择解析试卷类型")
        self.parse_type_combo.setCurrentIndex(-1)
        
        print("Signal-Slot connections initialization success!")

    def load_tips(self):
        tip_path = os.path.join(BASE_DIR, "tip.txt")
        if os.path.exists(tip_path):
            with open(tip_path, "r", encoding="utf-8") as f:
                self.tips = [line.strip() for line in f if line.strip()]
        if not self.tips:
            self.tips = ["我的Tips呢?!"]

    def update_tip(self):
        current_widget = self.window.stackedWidget.currentWidget()
        if current_widget is None:
            return

        tip_label = current_widget.findChild(QLabel, "tip")
        if tip_label is None:
            return      # for those ui where tip doesn't exist

        tip_text = random.choice(self.tips)
        tip_label.setText(f"Tip: {tip_text}")

    def setup_tip_updater(self):
        self.tip_timer = QTimer(self.window)              # Timer switch
        self.tip_timer.timeout.connect(self.update_tip)
        self.tip_timer.start(40000)   

        self.window.stackedWidget.currentChanged.connect(self.update_tip)  # Pageswap switch

        self.update_tip()
    
    def try_start_exe(self, exe_path):
        if os.path.exists(exe_path):
            try:
                subprocess.Popen([exe_path])
                return True, None
            except Exception as e:
                return False, str(e)
        return False, "Program do not exist(in default path)"
    
    def find_by_registry(self):
        reg_paths = [
            r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\Ets.exe",
            r"SOFTWARE\Wow6432Node\Microsoft\Windows\CurrentVersion\Uninstall",
            r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"
        ]
    
        for reg_path in reg_paths:
            try:
                key = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, reg_path, 0, winreg.KEY_READ)
                try:
                    install_path, _ = winreg.QueryValueEx(key, "")
                    if install_path and os.path.exists(install_path):
                        return install_path
                except:
                    pass
                try:
                    install_path, _ = winreg.QueryValueEx(key, "InstallLocation")
                    if install_path and os.path.exists(install_path):
                        return install_path
                except:
                    pass
                winreg.CloseKey(key)
            except:
                continue
        return None
    
    def try_shortcut(self):
        desktop = os.path.join(os.path.expanduser("~"), "Desktop")
        lnk_path = os.path.join(desktop, "讯飞E听说.lnk")
        if not os.path.exists(lnk_path):
            return None
        try:
            import win32com.client
            shell = win32com.client.Dispatch("WScript.Shell")
            shortcut = shell.CreateShortCut(lnk_path)
            target = shortcut.TargetPath
            if target and os.path.exists(target):
                return target
        except ImportError:
            pass
        return None
    
    def on_ets_launch(self):
        # 1. try direct launch
        exe_path = r"C:\Program Files (x86)\ETS\Ets.exe"
        success, error = self.try_start_exe(exe_path)
        if success:
            print(f"ETS Success Launch: {exe_path}")
            return

        # 2. try registry launch
        reg_path = self.find_by_registry()
        if reg_path:
            exe_path = os.path.join(reg_path, "Ets.exe")
            success, error = self.try_start_exe(exe_path)
            if success:
                print(f"ETS Success Launch: {exe_path}")
                return

        # 3. try lnk launch
        shortcut_path = self.try_shortcut()
        if shortcut_path:
            success, error = self.try_start_exe(shortcut_path)
            if success:
                print(f"ETS Success Launch: {shortcut_path}")
                return

        # catch failure msgbox
        QMessageBox.critical(self.window, "Error", 
            "尝试启动E听说失败！可能需要管理员权限运行，或程序未正常安装？")

    def on_readdir_clicked(self):
        self.window.stackedWidget.setCurrentWidget(self.window.readres_interface)
        route_key = self.window.readres_interface.objectName()
        self.window.navigationInterface.panel.setCurrentItem(route_key)
        self.readres()

    def readres(self):
        print("Called readres function: Now read resource directory")
        appdata = os.environ.get('APPDATA', '')
        if not appdata:
            print("APPDATA environment variable not found")
            return
        ets_dir = os.path.join(appdata, 'ETS')
        if not os.path.exists(ets_dir):
            print(f"ETS directory not found: {ets_dir}")
            QMessageBox.warning(
                self.window,
                "未读取到试卷目录",
                f"未读取到ETS程序试卷下载目录：\n{ets_dir}\n请尝试重新下载试卷或重装E听说。"
            )
            scroll_area = self.window.readres_interface.scrollArea
            content_widget = scroll_area.widget()
            if content_widget and content_widget.layout():
                layout = content_widget.layout()
                while layout.count():
                    child = layout.takeAt(0)
                    if child.widget():
                        child.widget().deleteLater()
            return

        exclude = {'common', 'pc_xst_dict', 'clear_cache'}
        folders = []
        for item in os.listdir(ets_dir):
            item_path = os.path.join(ets_dir, item)
            if os.path.isdir(item_path) and item not in exclude:
                mtime = os.path.getmtime(item_path)
                dt = datetime.fromtimestamp(mtime)
                time_str = dt.strftime("[%Y-%m-%d %H:%M:%S]")
                folders.append((item, time_str, mtime))

        folders.sort(key=lambda x: x[2], reverse=True)
        if not folders:
            QMessageBox.warning(
                self.window,
                "未读取到已下载试卷",
                "未在ETS下载目录中读取到试卷。\n可能是未下载试卷就进行读取？"
            )
            scroll_area = self.window.readres_interface.scrollArea
            content_widget = scroll_area.widget()
            if content_widget and content_widget.layout():
                layout = content_widget.layout()
                while layout.count():
                    child = layout.takeAt(0)
                    if child.widget():
                        child.widget().deleteLater()
            return

        scroll_area = self.window.readres_interface.scrollArea
        content_widget = scroll_area.widget()
        if content_widget is None:
            content_widget = QWidget()
            scroll_area.setWidget(content_widget)
            scroll_area.setWidgetResizable(True)
        layout = content_widget.layout()
        if layout is None:
            layout = QVBoxLayout(content_widget)
            layout.setAlignment(Qt.AlignTop)
            content_widget.setLayout(layout)

        while layout.count():
            child = layout.takeAt(0)
            if child.widget():
                child.widget().deleteLater()

        if self.paper_button_group:
            self.paper_button_group.deleteLater()
        self.paper_button_group = QButtonGroup(self.window)
        self.paper_button_group.setExclusive(True)

        for folder_name, time_str, _ in folders:
            display_text = f"{time_str} <{folder_name}>"
            radio = QRadioButton(display_text)
            layout.addWidget(radio)
            self.paper_button_group.addButton(radio)
            radio.setProperty("folder_path", os.path.join(ets_dir, folder_name))

        print(f"Loaded {len(folders)} folders into scroll area")

    def on_parse_clicked(self):
        if self.paper_button_group is None:
            InfoBar.warning(
                title='提示',
                content='未选择试卷',
                orient=Qt.Horizontal,
                isClosable=True,
                position=InfoBarPosition.BOTTOM_RIGHT,
                duration=2000,
                parent=self.window
            )
            return
        selected = self.paper_button_group.checkedButton()
        if selected is None:
            InfoBar.warning(
                title='提示',
                content='未选择试卷',
                orient=Qt.Horizontal,
                isClosable=True,
                position=InfoBarPosition.BOTTOM_RIGHT,
                duration=2000,
                parent=self.window
            )
            return
        text = selected.text()
        match = re.search(r'<(.+)>', text)
        if match:
            folder_name = match.group(1)
        else:
            folder_path = selected.property("folder_path")
            if folder_path:
                folder_name = os.path.basename(folder_path)
            else:
                folder_name = "None"
        combo = self.parse_type_combo
        current_type = combo.currentText()
        if combo.currentIndex() == -1:
            InfoBar.warning(
                title='提示',
                content='未选择解析试卷类型',
                orient=Qt.Horizontal,
                isClosable=True,
                position=InfoBarPosition.BOTTOM_RIGHT,
                duration=2000,
                parent=self.window
            )
            return
        if current_type == "上海高中英语听说":
            self.ansparse_shanghai(folder_name)
        elif current_type == "北京高中英语听说":
            self.ansparse_beijing(folder_name)
        elif current_type == "深圳高中英语听说":
            self.ansparse_shenzhen(folder_name)
        else:
            InfoBar.warning(
                title='提示',
                content=f'未知的解析试卷类型：{current_type}',
                orient=Qt.Horizontal,
                isClosable=True,
                position=InfoBarPosition.BOTTOM_RIGHT,
                duration=2000,
                parent=self.window
            )

    def ansparse_shanghai(self, folder_name):
        progress_bar = self.window.ansparse_interface.progressBar
        progress_bar.setValue(0)
        self.window.ansparse_interface.ansBrowser.setFont(QFont("Consolas", 12))
        self.current_parsing_folder = folder_name
        self.window.stackedWidget.setCurrentWidget(self.window.ansparse_interface)
        route_key = self.window.ansparse_interface.objectName()
        self.window.navigationInterface.panel.setCurrentItem(route_key)
        print(f"Detected AnsParse! Resource ID: {folder_name}")
        QTimer.singleShot(500, lambda: self._do_ansparse(folder_name, progress_bar))

    def ansparse_beijing(self, folder_name):
        progress_bar = self.window.ansparse_interface.progressBar
        progress_bar.setValue(0)
        QMessageBox.information(
            self.window,
            "提示",
            "北京高中英语听说解析功能尚未实现，敬请期待。"
        )

    def ansparse_shenzhen(self, folder_name):
        progress_bar = self.window.ansparse_interface.progressBar
        progress_bar.setValue(0)
        QMessageBox.information(
            self.window,
            "提示",
            "深圳高中英语听说解析功能尚未实现，敬请期待。"
        )

    def _do_ansparse(self, folder_name, progress_bar):
        def set_progress(val):
            progress_bar.setValue(val)
            QApplication.processEvents()
        set_progress(0)
        appdata = os.environ.get('APPDATA', '')
        if not appdata:
            print("AnsParse failed: Can't get AppData")
            QMessageBox.critical(self.window, "试卷无法解析", "无法获取APPDATA路径！\n请尝试以管理员权限重新运行本程序。")
            set_progress(0)
            return
        folder_path = os.path.join(appdata, 'ETS', folder_name)
        if not os.path.exists(folder_path):
            print("AnsParse failed: Can't find designated resource folder")
            QMessageBox.critical(self.window, "试卷无法解析", f"试卷文件夹不存在：{folder_path}")
            set_progress(0)
            return
        set_progress(5)
        template_dirs = glob.glob(os.path.join(folder_path, "template_*"))
        if not template_dirs:
            print(f"AnsParse failed: Can't find {folder_path}\\template_*")
            QMessageBox.critical(self.window, "试卷无法解析", f"试卷解析失败！\n找不到{folder_path}\\template_*文件夹，\n可能是下载资源损坏。")
            set_progress(0)
            return
        template_dir = template_dirs[0]
        res_json = os.path.join(template_dir, "res.json")
        if not os.path.exists(res_json):
            print(f"AnsParse failed: Can't find {res_json}")
            QMessageBox.critical(self.window, "试卷无法解析", f"试卷解析失败！\n找不到{res_json}文件，\n可能是下载资源损坏。")
            set_progress(0)
            return
        try:
            with open(res_json, 'r', encoding='utf-8') as f:
                data = json.load(f)
            def find_shanghai(obj):
                if isinstance(obj, dict):
                    if obj.get('engine_area') == 'shanghai':
                        return True
                    for v in obj.values():
                        if find_shanghai(v):
                            return True
                elif isinstance(obj, list):
                    for item in obj:
                        if find_shanghai(item):
                            return True
                return False
            if not find_shanghai(data):
                print(f"AnsParse failed: Not Shanghai test (1:Can't match any shanghai key in {res_json})")
                QMessageBox.critical(self.window, "试卷无法解析", f"试卷解析失败！\n该试卷并非上海地区高中英语听说测试卷，暂不支持解析。\n(Error Code: 1)")
                set_progress(0)
                return
        except Exception as e:
            print(f"AnsParse failed: Exception during json parse: {e}")
            QMessageBox.critical(self.window, "试卷无法解析", f"试卷解析失败！\n解析json失败：{e}")
            set_progress(0)
            return
        set_progress(15)
        content_dirs = glob.glob(os.path.join(folder_path, "content_*"))
        if len(content_dirs) != 12:
            print(f"AnsParse failed: Not Shanghai test (2:Didn't match 12 content_* folders as excepted)")
            QMessageBox.critical(self.window, "试卷无法解析", "试卷解析失败！\n该试卷并非上海地区高中英语听说测试卷，暂不支持解析。\n(Error Code: 2)")
            set_progress(0)
            return
        print("AnsParse matched Shanghai test!")
        set_progress(20)

        template_path = os.path.join(BASE_DIR, "wildcard_text", "shanghai.txt")
        try:
            with open(template_path, "r", encoding="utf-8") as f:
                template = f.read()
        except Exception as e:
            print(f"AnsParse failed: Can't find wildcard template: {e}")
            QMessageBox.critical(self.window, "试卷无法解析", f"无法读取模板文件：{e}")
            set_progress(0)
            return
        set_progress(25)
        
        content_dirs.sort(key=lambda x: int(x.split('_')[-1]))
        def read_content_json(dir_path):
            json_path = os.path.join(dir_path, "content.json")
            if not os.path.exists(json_path):
                json_path = os.path.join(dir_path, "content2.json")
            if not os.path.exists(json_path):
                print(f"Missing json in {dir_path}")
                return None
            with open(json_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict) and 'info' in data:
                return data['info']
            else:
                print(f"No 'info' key in {json_path}")
                return data
        
        answers = []
        section_c = []
        section_d = []
        section_e = []
        section_f = []

        # reading content #1 #2: Pt1 SecA      <--- always remember index starts at 0
        for idx in [0, 1]:
            data = read_content_json(content_dirs[idx])
            if not data:
                print(f"AnsParse failed: Can't find content.json in {os.path.basename(content_dirs[idx])}")
                QMessageBox.critical(self.window, "读取答案失败", f"{os.path.basename(content_dirs[idx])}文件夹下找不到答案文件！")
                set_progress(0)
                return
            xtlist = data.get('xtlist', [])
            for item in xtlist:
                ans = item.get('answer', '').strip()
                if ans:
                    answers.append(ans)
        set_progress(35)
        
        # reading content #3~5: Pt1 SecB
        for idx in [2, 3, 4]:
            data = read_content_json(content_dirs[idx])
            if not data:
                print(f"AnsParse failed: Can't find content.json in {os.path.basename(content_dirs[idx])}")
                QMessageBox.critical(self.window, "读取答案失败", f"{os.path.basename(content_dirs[idx])}文件夹下找不到答案文件！")
                set_progress(0)
                return
            xtlist = data.get('xtlist', [])
            for item in xtlist:
                ans = item.get('answer', '').strip()
                if ans:
                    answers.append(ans)
        set_progress(45)

        # reading content #9: Pt2 SecC
        idx = 8
        data = read_content_json(content_dirs[idx])
        if not data:
            print(f"AnsParse failed: Can't find content.json in {os.path.basename(content_dirs[idx])}")
            QMessageBox.critical(self.window, "读取答案失败", f"{os.path.basename(content_dirs[idx])}文件夹下找不到答案文件！")
            set_progress(0)
            return
        question = data.get('question', [])
        for q in question[:2]:
            std_arr = q.get('std', [])
            for v in std_arr[:2]:
                section_c.append(v.get('value', '').strip())
        set_progress(55)

        # reading content #10: Pt2 SecD
        idx = 9
        data = read_content_json(content_dirs[idx])
        if not data:
            print(f"AnsParse failed: Can't find content.json in {os.path.basename(content_dirs[idx])}")
            QMessageBox.critical(self.window, "读取答案失败", f"{os.path.basename(content_dirs[idx])}文件夹下找不到答案文件！")
            set_progress(0)
            return
        std_arr = data.get('std', [])
        for v in std_arr[:2]:
            section_d.append(v.get('value', '').strip())
        set_progress(65)
        
        # reading content #11: Pt2 SecE
        idx = 10
        data = read_content_json(content_dirs[idx])
        if not data:
            print(f"AnsParse failed: Can't find content.json in {os.path.basename(content_dirs[idx])}")
            QMessageBox.critical(self.window, "读取答案失败", f"{os.path.basename(content_dirs[idx])}文件夹下找不到答案文件！")
            set_progress(0)
            return
        question = data.get('question', [])
        for q in question[:4]:
            std_arr = q.get('std', [])
            if std_arr:
                section_e.append(std_arr[0].get('value', '').strip())
        set_progress(75)

        # reading content #12: Pt2 SecF
        # Last Call!!!! 行くぞ!!!!
        # Now Playing: いちげきのテーマ
        idx = 11
        data = read_content_json(content_dirs[idx])
        if not data:
            print(f"AnsParse failed: Can't find content.json in {os.path.basename(content_dirs[idx])}")
            QMessageBox.critical(self.window, "读取答案失败", f"{os.path.basename(content_dirs[idx])}文件夹下找不到答案文件！")
            set_progress(0)
            return
        question = data.get('question', [])
        for q in question[:2]:
            std_arr = q.get('std', [])
            for v in std_arr[:2]:
                section_f.append(v.get('value', '').strip())
        set_progress(85)
        
        print("AnsParse data read complete! Now parsing...")
        # Data read complete, now parsing

        # Part1
        result = template
        idx = 0
        new_chars = []
        for ch in result:
            if ch == '?' and idx < len(answers):
                new_chars.append(answers[idx])
                idx +=1
            else:
                new_chars.append(ch)
        result = ''.join(new_chars)
        set_progress(90)

        # Part2 SecC
        star_idx = 0
        new_chars = []
        for ch in result:
            if ch == '*' and star_idx < len(section_c):
                new_chars.append(section_c[star_idx])
                star_idx += 1
            else:
                new_chars.append(ch)
        result = ''.join(new_chars)

        # Part2 SecD
        star_idx = 0
        new_chars = []
        for ch in result:
            if ch == '*' and star_idx < len(section_d):
                new_chars.append(section_d[star_idx])
                star_idx += 1
            else:
                new_chars.append(ch)
        result = ''.join(new_chars)

        #Part2 SecE
        star_idx = 0
        new_chars = []
        for ch in result:
            if ch == '*' and star_idx < len(section_e):
                new_chars.append(section_e[star_idx])
                star_idx += 1
            else:
                new_chars.append(ch)
        result = ''.join(new_chars)

        #Part2 SecF
        star_idx = 0
        new_chars = []
        for ch in result:
            if ch == '*' and star_idx < len(section_f):
                new_chars.append(section_f[star_idx])
                star_idx += 1
            else:
                new_chars.append(ch)
        result = ''.join(new_chars)
        set_progress(100)

        self.window.ansparse_interface.ansBrowser.setPlainText(result)
        QMessageBox.information(self.window, "答案解析成功", f"已成功解析<{folder_name}>答案！")
        print("AnsParse complete!")

    def on_reparse_clicked(self):
        if self.current_parsing_folder is None:
            InfoBar.warning(
                title='提示',
                content='尚未解析任何试卷，请先选择并解析一份试卷。',
                orient=Qt.Horizontal,
                isClosable=True,
                position=InfoBarPosition.BOTTOM_RIGHT,
                duration=3000,
                parent=self.window
            )
            return
        combo = self.parse_type_combo
        current_type = combo.currentText()
        if combo.currentIndex() == -1:
            InfoBar.warning(
                title='提示',
                content='未选择解析试卷类型',
                orient=Qt.Horizontal,
                isClosable=True,
                position=InfoBarPosition.BOTTOM_RIGHT,
                duration=2000,
                parent=self.window
            )
            return
        if current_type == "上海高中英语听说":
            self.ansparse_shanghai(self.current_parsing_folder)
        elif current_type == "北京高中英语听说":
            self.ansparse_beijing(self.current_parsing_folder)
        elif current_type == "深圳高中英语听说":
            self.ansparse_shenzhen(self.current_parsing_folder)
        else:
            InfoBar.warning(
                title='提示',
                content=f'未知的解析试卷类型：{current_type}',
                orient=Qt.Horizontal,
                isClosable=True,
                position=InfoBarPosition.BOTTOM_RIGHT,
                duration=2000,
                parent=self.window
            )

    def on_export_clicked(self):
        if self.current_parsing_folder is None:
            QMessageBox.information(
                self.window,
                "无法导出",
                "暂未解析任何试卷"
            )
            return

        desktop = os.path.join(os.path.expanduser("~"), "Desktop")
        file_name = f"{self.current_parsing_folder}.txt"
        file_path = os.path.join(desktop, file_name)

        text = self.window.ansparse_interface.ansBrowser.toPlainText()
        if not text.strip():
            QMessageBox.information(
                self.window,
                "无法导出",
                "当前解析结果为空，无法导出"
            )
            return

        # 如果文件已存在，询问是否覆盖
        if os.path.exists(file_path):
            reply = QMessageBox.question(
                self.window,
                "已有导出文件",
                f"桌面已有同名文件 {file_name}，是否覆盖？",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No
            )
            if reply != QMessageBox.Yes:
                return

        try:
            with open(file_path, "w", encoding="utf-8") as f:
                f.write(text)
            print(f"Exported current parsed answer to: {file_name}")
            QMessageBox.information(
                self.window,
                "导出成功",
                f"答案已导出至桌面：{file_name}"
            )
        except Exception as e:
            print(f"Export parsed answer failed! Exception: {e}")
            QMessageBox.critical(
                self.window,
                "导出失败",
                f"无法写入文件：{e}"
            )

    def on_preview_clicked(self):
        text = self.window.ansparse_interface.ansBrowser.toPlainText()
        if not text.strip():
            InfoBar.warning(
                title='提示',
                content='无已解析答案',
                orient=Qt.Horizontal,
                isClosable=True,
                position=InfoBarPosition.BOTTOM_RIGHT,
                duration=2000,
                parent=self.window
            )
            return
        self.preview = QWidget()
        self.preview.setAttribute(Qt.WA_DeleteOnClose)
        self.preview.destroyed.connect(lambda: setattr(self, 'preview', None))
        self.preview.setWindowTitle("答案预览")
        self.preview.setFixedSize(400, 400)
        self.preview.setWindowFlags(self.preview.windowFlags() & ~Qt.WindowMaximizeButtonHint)
        screen_geometry = QApplication.primaryScreen().geometry()
        x = screen_geometry.width() - self.preview.width()
        y = 0
        self.preview.move(x, y)
        text_edit = QTextEdit(self.preview)
        text_edit.setPlainText(text)
        text_edit.setFont(QFont("Consolas", 12))
        text_edit.setReadOnly(True)
        text_edit.setGeometry(0, 0, self.preview.width(), self.preview.height())

        self.preview.show()

    def on_help_clicked(self):
        help_file = os.path.join(os.path.dirname(__file__), "help.txt")
        if not os.path.exists(help_file):
            QMessageBox.warning(self.window, "错误", f"帮助文件不存在：{help_file}\n请检查程序完整性！")
            return
        try:
            with open(help_file, "r", encoding="utf-8") as f:
                content = f.read()
        except Exception as e:
            print(f"Read help file failed: {e}")
            QMessageBox.critical(self.window, "错误", f"读取帮助文件失败：{e}")
            return
        self.help_window = QWidget()
        self.help_window.setAttribute(Qt.WA_DeleteOnClose)
        self.help_window.destroyed.connect(lambda: setattr(self, 'help_window', None))
        self.help_window.setWindowTitle("帮助")
        self.help_window.setFixedSize(550, 700)
        self.help_window.setWindowFlags(self.help_window.windowFlags() & ~Qt.WindowMaximizeButtonHint)
        layout = QVBoxLayout(self.help_window)
        text_edit = QTextEdit()
        text_edit.setPlainText(content)
        text_edit.setReadOnly(True)
        font_path = os.path.join(BASE_DIR, "fonts", "out.ttf")
        font_id = QFontDatabase.addApplicationFont(font_path)
        font_families = QFontDatabase.applicationFontFamilies(font_id) if font_id != -1 else []
        if font_families:
            custom_font = QFont(font_families[0], 12)
            print(f"Loaded custom font: {font_families[0]}")
        else:
            custom_font = QFont("Consolas", 12) 
            print("Failed to load custom font, using fallback")
        text_edit.setFont(custom_font)
        text_edit.setStyleSheet(f"font-family: '{custom_font.family()}'; font-size: 12pt;")
        layout.addWidget(text_edit)
        screen_geometry = QApplication.primaryScreen().geometry()
        x = (screen_geometry.width() - self.help_window.width()) // 2
        y = (screen_geometry.height() - self.help_window.height()) // 2
        self.help_window.move(x, y)
        self.help_window.show()

    def on_theme_button_clicked(self, button, silent=False):
        if button is self.window.settings_interface.radioButton:
            setTheme(Theme.LIGHT)  # Switch to light theme
            if not silent:
                InfoBar.success(
                title='切换成功',
                content='主题已切换至亮色模式',
                orient=Qt.Horizontal,
                isClosable=True,
                position=InfoBarPosition.BOTTOM_RIGHT,
                duration=2000,
                parent=self.window
                )
        elif button is self.window.settings_interface.radioButton_2:
            setTheme(Theme.DARK)   # Switch to dark theme
            if not silent:
                InfoBar.success(
                title='切换成功',
                content='主题已切换至深色模式',
                orient=Qt.Horizontal,
                isClosable=True,
                position=InfoBarPosition.BOTTOM_RIGHT,
                duration=2000,
                parent=self.window
                )
        elif button is self.window.settings_interface.radioButton_3:
            setTheme(Theme.AUTO)   # Follow system theme
            if not silent:
                InfoBar.success(
                title='切换成功',
                content='主题已切换至跟随系统模式',
                orient=Qt.Horizontal,
                isClosable=True,
                position=InfoBarPosition.BOTTOM_RIGHT,
                duration=2000,
                parent=self.window
                )
    
    def init_theme(self):
        # Determine the currently selected radio button and set the theme accordingly
        current_button = self.window.settings_interface.appearanceBGroup.checkedButton()
        if current_button is None:
            # If none is selected, default to AUTO
            setTheme(Theme.AUTO)
        else:
            self.on_theme_button_clicked(current_button, silent=True)

    def on_theme_changed(self):
        if not self.bg_switch.isChecked():
            return
        theme = qconfig.theme
        # Choose different background images based on the theme
        if theme == Theme.LIGHT:
            bg_path = os.path.join(RES_DIR, "bofaith-resized.png")
        else:  # Theme.DARK or Theme.AUTO
            bg_path = os.path.join(RES_DIR, "grievouslady-resized.png")

        # Update the background image
        if os.path.exists(bg_path):
            pixmap = QPixmap(bg_path)
            self.window.bg_label.setPixmap(pixmap)
            self.window.bg_label.show()
        else:
            print(f"Background image not found: {bg_path}")

    def on_background_toggled(self, checked):
        self.settings.setValue('background_enabled', checked)
        if checked:
            self.on_theme_changed()
            self.opacity_slider.setEnabled(True)
        else:
            self.window.bg_label.clear()
            self.window.bg_label.hide()
            self.opacity_slider.setEnabled(False)
        self.opacity_slider.update() 

    def get_app_path(self):
        exe_path = sys.argv[0]
        return exe_path
    
    def _set_auto_start(self, enable):
        key_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
        app_name = "ETSAnsReader"   
        try:
            key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_SET_VALUE)
            if enable:
                exe_path = self.get_app_path()
                winreg.SetValueEx(key, app_name, 0, winreg.REG_SZ, exe_path)
                print(f"Added auto-start: {exe_path}")
            else:
                try:
                    winreg.DeleteValue(key, app_name)
                    print("Removed auto-start")
                except FileNotFoundError:
                    pass
            winreg.CloseKey(key)
        except Exception as e:
            print(f"Failed to modify auto-start: {e}")

    def init_auto_start_state(self):
        key_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
        app_name = "ETSAnsReader"
        enabled = False
        try:
            key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_READ)
            value, _ = winreg.QueryValueEx(key, app_name)
            if value == self.get_app_path():
                enabled = True
            winreg.CloseKey(key)
        except FileNotFoundError:
            pass
        except Exception as e:
            print(f"Failed to read auto-start state: {e}")
        self.auto_start_cb.blockSignals(True)
        self.auto_start_cb.setChecked(enabled)
        self.auto_start_cb.blockSignals(False)

    def on_auto_start_changed(self, state):
        enable = (state == Qt.Checked)
        self._set_auto_start(enable)

    def _get_scripts_dir(self):
        base = os.path.dirname(sys.argv[0]) if getattr(sys, 'frozen', False) else BASE_DIR
        return os.path.join(base, "scripts")
    
    def _is_task_installed(self, task_name="ETSAnsReader_Watcher"):
        try:
            result = subprocess.run(
                ["schtasks", "/query", "/tn", task_name],
                capture_output=True, text=True, encoding="gbk"
            )
            return result.returncode == 0
        except:
            return False
        
    def _run_powershell_as_admin(self, script_path, wait=False):
        script_abs = os.path.abspath(script_path)
        cmd = f'powershell.exe -ExecutionPolicy Bypass -File "{script_abs}"'
        ctypes.windll.shell32.ShellExecuteW(None, "runas", "powershell.exe", 
            f'-ExecutionPolicy Bypass -File "{script_abs}"', None, 1 if wait else 0)
        
    def on_follow_toggled(self, checked):
        if checked:
            scripts_dir = self._get_scripts_dir()
            install_script = os.path.join(scripts_dir, "Install-Watcher.ps1")
            if not os.path.exists(install_script):
                QMessageBox.warning(self.window, "错误", "找不到安装脚本 Install-Watcher.ps1\n请确保程序完整！")
                self.follow_checkbox.blockSignals(True)
                self.follow_checkbox.setChecked(False)
                self.follow_checkbox.blockSignals(False)
                return
            self._run_powershell_as_admin(install_script, wait=True)
            QTimer.singleShot(1000, lambda: self._sync_follow_state())
        else:
            scripts_dir = self._get_scripts_dir()
            uninstall_script = os.path.join(scripts_dir, "Uninstall-Watcher.ps1")
            if os.path.exists(uninstall_script):
                self._run_powershell_as_admin(uninstall_script, wait=True)
            else:
                subprocess.run(["schtasks", "/delete", "/tn", "ETSAnsReader_Watcher", "/f"], shell=True)
            self._sync_follow_state()

    def _sync_follow_state(self):
        installed = self._is_task_installed()
        self.follow_checkbox.blockSignals(True)
        self.follow_checkbox.setChecked(installed)
        self.follow_checkbox.blockSignals(False)
        if installed:
            print("Daemon registered")
        else:
            print("Daemon unregistered")

    def init_hotkey_ui(self):
        self.hotkey_line = self.window.settings_interface.hotkeyLine
        self.hotkey_line.setReadOnly(True)
        self.hotkey_edit_btn = self.window.settings_interface.hotkeyEdit
        self.hotkey_edit_btn.clicked.connect(self.on_record_hotkey)
        self.reset_btn = self.window.settings_interface.resetButton 
        self.reset_btn.clicked.connect(self.on_reset_hotkey)

        saved = self.settings.value('custom_hotkey', 'Alt+Shift+D')
        if isinstance(saved, str):
            self.current_hotkey = saved
        else:
            self.current_hotkey = saved.toString() if saved else 'Alt+Shift+D'
        self.hotkey_line.setText(self.current_hotkey)

    def init_boss_key(self):
        if self.hotkey_listener and self.hotkey_listener.isRunning():
            self.hotkey_listener.stop()
            self.hotkey_listener.wait()
        self.hotkey_listener = HotkeyListener(self.current_hotkey)
        self.hotkey_listener.hotkey_triggered.connect(self.toggle_window)
        self.hotkey_listener.start()
        print(f"Hotkey listener started for {self.current_hotkey}")

    def on_record_hotkey(self):
        self.hotkey_edit_btn.setEnabled(False)
        self.hotkey_edit_btn.setText("按下快捷键...")
        self.record_thread = threading.Thread(target=self._record_hotkey, daemon=True)
        self.record_thread.start()

    def _record_hotkey(self):
        new_hotkey = self._capture_hotkey()
        if new_hotkey:
            QMetaObject.invokeMethod(self, "_update_hotkey", Qt.QueuedConnection, Q_ARG(str, new_hotkey))
        else:
            QMetaObject.invokeMethod(self, "_reset_record_btn", Qt.QueuedConnection)

    def _capture_hotkey(self):
        pressed_modifiers = set()
        target_key = None
        result = None
        stop_event = threading.Event()

        def on_press(key):
            nonlocal target_key, result, stop_event
            key = normalize_key(key)
            if key in (keyboard.Key.ctrl, keyboard.Key.alt, keyboard.Key.shift, keyboard.Key.cmd):
                pressed_modifiers.add(key)
                return True
            else:
                target_key = key
                mod_list = []
                if keyboard.Key.ctrl in pressed_modifiers:
                    mod_list.append('Ctrl')
                if keyboard.Key.alt in pressed_modifiers:
                    mod_list.append('Alt')
                if keyboard.Key.shift in pressed_modifiers:
                    mod_list.append('Shift')
                if keyboard.Key.cmd in pressed_modifiers:
                    mod_list.append('Win')
                
                key_str = None
                if hasattr(target_key, 'vk'):
                    vk = target_key.vk
                    if 65 <= vk <= 90:
                        key_str = chr(vk)
                    elif 97 <= vk <= 122:
                        key_str = chr(vk - 32)
                if key_str is None and hasattr(target_key, 'name') and target_key.name:
                    name = target_key.name
                    if len(name) == 1:
                        key_str = name.upper()
                    else:
                        special = {'space': 'Space', 'tab': 'Tab', 'enter': 'Enter', 'esc': 'Escape'}
                        key_str = special.get(name, name.capitalize())
                if key_str is None:
                    key_str = str(target_key).replace('Key.', '').capitalize()
                result = '+'.join(mod_list + [key_str])
                stop_event.set()
                return False
            return True

        listener = keyboard.Listener(on_press=on_press)
        listener.start()
        stop_event.wait()
        listener.stop()
        return result

    def _update_hotkey(self, new_hotkey):
        if not new_hotkey:
            self._reset_record_btn()
            return
        modifiers = ['Alt', 'Ctrl', 'Shift', 'Win']
        if not any(mod in new_hotkey for mod in modifiers):
            InfoBar.warning(
                title='无效快捷键',
                content='快捷键必须包含至少一个修饰键（Ctrl、Alt、Shift、Win）',
                orient=Qt.Horizontal,
                isClosable=True,
                position=InfoBarPosition.BOTTOM_RIGHT,
                duration=3000,
                parent=self.window
            )
            self._reset_record_btn()
            return
        self.current_hotkey = new_hotkey
        self.hotkey_line.setText(new_hotkey)
        self.settings.setValue('custom_hotkey', new_hotkey)
        self.init_boss_key()
        self.hotkey_edit_btn.setEnabled(True)
        self.hotkey_edit_btn.setText("修改")
        print(f"Hotkey updated to {new_hotkey}")

    def _reset_record_btn(self):
        self.hotkey_edit_btn.setEnabled(True)
        self.hotkey_edit_btn.setText("修改")
        print("Recording cancelled or failed")

    def on_reset_hotkey(self):
        default_key = "Alt+Shift+D"
        self.current_hotkey = default_key
        self.hotkey_line.setText(default_key)
        self.settings.setValue('custom_hotkey', default_key)
        self.init_boss_key()
        InfoBar.info(
            title='快捷键重置',
            content=f'老板键已重置为 {default_key}',
            orient=Qt.Horizontal,
            isClosable=True,
            position=InfoBarPosition.BOTTOM_RIGHT,
            duration=2000,
            parent=self.window
        )

    def toggle_window(self):
        if self.window.isVisible():
            self.window.hide()
            dialogs_to_hide = []
            for w in QApplication.allWidgets():
                if w is self.window:
                    continue
                if w.isWindow() and (w.isModal() or w.parent() == self.window):
                    if w.isVisible():
                        dialogs_to_hide.append(w)
                        w.hide()
            self._hidden_dialogs = dialogs_to_hide
            if hasattr(self, 'preview') and self.preview and self.preview.isVisible():
                dialogs_to_hide.append(self.preview)
                self.preview.hide()
            if hasattr(self, 'help_window') and self.help_window and self.help_window.isVisible():
                dialogs_to_hide.append(self.help_window)
                self.help_window.hide()
                print("Preview hidden by bosskey")
            self._hidden_dialogs = dialogs_to_hide
            print("Window hidden by bosskey")
        else:
            self.window.show()
            self.window.raise_()
            self.window.activateWindow()
            if hasattr(self, '_hidden_dialogs'):
                    for dlg in self._hidden_dialogs:
                        dlg.show()
                    self._hidden_dialogs.clear()
                    print("Preview restored by bosskey")
            print("Window restored by bosskey")
        self.is_hidden = not self.window.isVisible()

    def cleanup(self):
        if self.hotkey_listener:
            self.hotkey_listener.stop()

    def on_opacity_changed(self, value):
        opacity = value / 100.0
        effect = self.window.bg_label.graphicsEffect()
        self.settings.setValue('background_opacity', value)
        if effect is not None:
            effect.setOpacity(opacity)
            self.window.settings_interface.opacity.setText(f"{opacity:.2f}")
        else:
            from PyQt5.QtWidgets import QGraphicsOpacityEffect
            effect = QGraphicsOpacityEffect()
            effect.setOpacity(opacity)
            self.window.bg_label.setGraphicsEffect(effect)

    def on_issue_clicked(self):
        webbrowser.open("https://github.com/DMorest/ETSAnsReader/issues/new")

    def on_update_clicked(self):
        webbrowser.open("https://github.com/DMorest/ETSAnsReader/releases")

    def run(self):
        self.window.show()
        print(f"Generate window form success! SessionToken: {self.session_token}")
        app = QApplication.instance()
        app.aboutToQuit.connect(self.cleanup)
        return self.window
    
    @pyqtSlot(str)
    def _update_hotkey(self, new_hotkey):
        if not new_hotkey:
            self._reset_record_btn()
            return
        modifiers = ['Alt', 'Ctrl', 'Shift', 'Win']
        if not any(mod in new_hotkey for mod in modifiers):
            InfoBar.warning(
                title='无效快捷键',
                content='快捷键必须包含至少一个修饰键（Ctrl、Alt、Shift、Win）',
                orient=Qt.Horizontal,
                isClosable=True,
                position=InfoBarPosition.BOTTOM_RIGHT,
                duration=3000,
                parent=self.window
            )
            self._reset_record_btn()
            return
        self.current_hotkey = new_hotkey
        self.hotkey_line.setText(new_hotkey)
        self.settings.setValue('custom_hotkey', new_hotkey)
        self.init_boss_key()
        self.hotkey_edit_btn.setEnabled(True)
        self.hotkey_edit_btn.setText("修改")
        print(f"Hotkey updated to {new_hotkey}")

    @pyqtSlot()
    def _reset_record_btn(self):
        self.hotkey_edit_btn.setEnabled(True)
        self.hotkey_edit_btn.setText("修改")
        print("Recording cancelled or failed")
    

### Program entry point ###
if __name__ == '__main__':
    os.environ["QT_AUTO_SCREEN_SCALE_FACTOR"] = "1"  
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
    app = QApplication(sys.argv)
    fonts_dir = os.path.join(os.path.dirname(__file__), "fonts")
    font_path = os.path.join(fonts_dir, "out.ttf")
    if os.path.exists(font_path):
        font_id = QFontDatabase.addApplicationFont(font_path)
        if font_id != -1:
            font_families = QFontDatabase.applicationFontFamilies(font_id)
            if font_families:
                app_font = QFont(font_families[0])
                # app.setFont(app_font)
                print("Custom font loaded successfully")
        else:
            print("Failed to load custom font")
    else:
        print(f"Font file not found: {font_path}")
    def global_exception_handler(exc_type, exc_value, exc_tb):
        traceback.print_exception(exc_type, exc_value, exc_tb)
    sys.excepthook = global_exception_handler
    shared_mem = QSharedMemory("ETSAnsReader_SingleInstance")
    if shared_mem.attach():
        QMessageBox.warning(None, "多开警告", "已经检测到已有 ETSAnsReader 在运行，请先关闭当前程序。")
        sys.exit(0)
    else:
        shared_mem.create(1)
    controller = AppController()   
    controller.run()
    app.aboutToQuit.connect(lambda: print("Exit success! Return 0"))               
    sys.exit(app.exec_())