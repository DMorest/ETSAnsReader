import threading
from pynput import keyboard
from PyQt5.QtCore import QThread, pyqtSignal

def normalize_key(key):
    if key in (keyboard.Key.ctrl_l, keyboard.Key.ctrl_r):
        return keyboard.Key.ctrl
    if key in (keyboard.Key.alt_l, keyboard.Key.alt_r):
        return keyboard.Key.alt
    if key in (keyboard.Key.shift_l, keyboard.Key.shift_r):
        return keyboard.Key.shift
    if key in (keyboard.Key.cmd, keyboard.Key.cmd_r):
        return keyboard.Key.cmd
    return key

class HotkeyListener(QThread):
    hotkey_triggered = pyqtSignal()

    def __init__(self, hotkey_string="Alt+Shift+D"):
        super().__init__()
        self.hotkey_string = hotkey_string
        self._stop_event = threading.Event()
        self.listener = None
        self._current_keys = set()
        self._target_modifiers = set()
        self._target_key = None
        self._target_key_char = None
        self._parse_hotkey(hotkey_string)

    def _parse_hotkey(self, hotkey_str):
        parts = hotkey_str.lower().split('+')
        self._target_modifiers.clear()
        for p in parts[:-1]:
            if p == 'alt':
                self._target_modifiers.add(keyboard.Key.alt)
            elif p == 'ctrl':
                self._target_modifiers.add(keyboard.Key.ctrl)
            elif p == 'shift':
                self._target_modifiers.add(keyboard.Key.shift)
            elif p == 'win':
                self._target_modifiers.add(keyboard.Key.cmd)
        key_part = parts[-1].lower()
        if len(key_part) == 1:
            self._target_key_char = key_part
            self._target_key = key_part
        else:
            special = {
                'space': keyboard.Key.space,
                'tab': keyboard.Key.tab,
                'enter': keyboard.Key.enter,
                'esc': keyboard.Key.esc,
            }
            self._target_key = special.get(key_part, key_part)
            self._target_key_char = None

    def set_hotkey(self, hotkey_string):
        self.hotkey_string = hotkey_string
        self._parse_hotkey(hotkey_string)

    def run(self):
        def on_press(key):
            key = normalize_key(key)
            self._current_keys.add(key)
            matched = False
            if self._target_key_char:
                pressed_char = None
                if hasattr(key, 'vk'):
                    vk = key.vk
                    if 65 <= vk <= 90:
                        pressed_char = chr(vk).lower()
                    elif 97 <= vk <= 122:
                        pressed_char = chr(vk).lower()
                if pressed_char is None and hasattr(key, 'char') and key.char:
                    pressed_char = key.char.lower()
                if pressed_char is None and hasattr(key, 'name') and key.name:
                    pressed_char = key.name.lower()
                if pressed_char is None:
                    pressed_char = str(key).lower()
                matched = (pressed_char == self._target_key_char)
            else:
                matched = (key == self._target_key)
            if matched and self._target_modifiers.issubset(self._current_keys):
                self.hotkey_triggered.emit()
        def on_release(key):
            key = normalize_key(key)
            self._current_keys.discard(key)

        self.listener = keyboard.Listener(on_press=on_press, on_release=on_release)
        self.listener.start()
        self._stop_event.wait()
        self.listener.stop()

    def stop(self):
        self._stop_event.set()
        self.wait()