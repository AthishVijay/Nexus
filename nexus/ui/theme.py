"""NEXUS navy glass design tokens and global stylesheet."""
from __future__ import annotations

C = {
    "bg": "#07111F",
    "bg2": "#0B192B",
    "panel": "#10243A",
    "glass": "#152D47",
    "blue": "#368BFF",
    "electric": "#59A7FF",
    "cyan": "#77D9FF",
    "text": "#EDF5FF",
    "text2": "#91A8C3",
    "muted": "#627B98",
    "border": "#284663",
    "success": "#45D6A0",
    "warning": "#FFBE69",
    "danger": "#FF6F83",
}

PRIORITY_COLORS = {"low": C["muted"], "medium": C["electric"], "high": C["warning"], "urgent": C["danger"]}
CATEGORY_COLORS = {
    "Important": C["warning"], "College": C["cyan"], "Personal": C["success"], "Finance": "#B49BFF",
    "Projects": C["electric"], "Notifications": C["muted"], "Other": C["text2"],
}

FONT_FAMILY = "Adwaita Sans, Inter, Noto Sans, Liberation Sans, sans-serif"
MONO_FAMILY = "JetBrainsMono Nerd Font, Adwaita Mono, monospace"

QSS = f"""
* {{
    font-family: {FONT_FAMILY};
    color: {C['text']};
    outline: none;
}}
QMainWindow, #Root {{ background: {C['bg']}; }}
QToolTip {{
    background: {C['glass']}; color: {C['text']}; border: 1px solid {C['border']};
    border-radius: 6px; padding: 6px 8px;
}}
QLabel {{ background: transparent; }}
QLabel[role="h1"] {{ font-size: 28px; font-weight: 600; letter-spacing: -0.4px; }}
QLabel[role="h2"] {{ font-size: 18px; font-weight: 600; }}
QLabel[role="h3"] {{ font-size: 14px; font-weight: 600; }}
QLabel[role="eyebrow"] {{ font-size: 11px; font-weight: 600; letter-spacing: 1.4px; color: {C['muted']}; }}
QLabel[role="muted"] {{ color: {C['text2']}; }}
QLabel[role="faint"] {{ color: {C['muted']}; font-size: 12px; }}
QLabel[role="stat"] {{ font-size: 30px; font-weight: 600; letter-spacing: -0.5px; }}
QLabel[role="link"] {{ color: {C['electric']}; }}

/* Sidebar */
#Sidebar {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #0B1A2E, stop:1 #081322);
    border-right: 1px solid #1A3350;
}}
#NavButton {{
    text-align: left; padding: 9px 14px; border-radius: 9px; border: 1px solid transparent;
    font-size: 13.5px; color: {C['text2']}; background: transparent;
}}
#NavButton:hover {{ background: rgba(54,139,255,0.08); color: {C['text']}; }}
#NavButton:checked {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 rgba(54,139,255,0.22), stop:1 rgba(54,139,255,0.06));
    border: 1px solid rgba(89,167,255,0.28); color: {C['text']}; font-weight: 600;
}}

/* Buttons */
QPushButton {{
    background: {C['glass']}; border: 1px solid {C['border']}; border-radius: 8px;
    padding: 8px 14px; font-size: 13px; color: {C['text']};
}}
QPushButton:hover {{ background: #1A3757; border-color: #3A6390; }}
QPushButton:pressed {{ background: #12304D; }}
QPushButton:disabled {{ color: {C['muted']}; background: #0F2136; border-color: #1C3550; }}
QPushButton[kind="primary"] {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #4797FF, stop:1 #2F7EEB);
    border: 1px solid #5AA6FF; color: white; font-weight: 600;
}}
QPushButton[kind="primary"]:hover {{ background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #59A7FF, stop:1 #368BFF); }}
QPushButton[kind="primary"]:disabled {{ background: #1E3D63; border-color: #2A4E78; color: #8BA6C6; }}
QPushButton[kind="ghost"] {{ background: transparent; border: 1px solid transparent; color: {C['text2']}; }}
QPushButton[kind="ghost"]:hover {{ background: rgba(54,139,255,0.08); color: {C['text']}; }}
QPushButton[kind="danger"] {{ background: rgba(255,111,131,0.10); border: 1px solid rgba(255,111,131,0.45); color: {C['danger']}; }}
QPushButton[kind="danger"]:hover {{ background: rgba(255,111,131,0.18); }}
QPushButton[kind="chip"] {{
    background: transparent; border: 1px solid {C['border']}; border-radius: 7px; padding: 5px 11px;
    color: {C['text2']}; font-size: 12.5px;
}}
QPushButton[kind="chip"]:hover {{ color: {C['text']}; border-color: #3A6390; }}
QPushButton[kind="chip"]:checked {{ background: rgba(54,139,255,0.16); border-color: {C['blue']}; color: {C['text']}; }}
QToolButton {{ background: transparent; border: none; border-radius: 7px; padding: 5px; }}
QToolButton:hover {{ background: rgba(54,139,255,0.10); }}

/* Inputs */
QLineEdit, QTextEdit, QPlainTextEdit, QComboBox, QDateTimeEdit, QTimeEdit, QSpinBox {{
    background: #0C1D31; border: 1px solid {C['border']}; border-radius: 8px; padding: 8px 10px;
    selection-background-color: {C['blue']}; font-size: 13px;
}}
QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus, QComboBox:focus, QDateTimeEdit:focus, QTimeEdit:focus {{
    border: 1px solid {C['blue']}; background: #0E2138;
}}
QLineEdit[role="search"] {{ padding-left: 12px; }}
QComboBox::drop-down, QDateTimeEdit::drop-down {{ border: none; width: 22px; }}
QComboBox QAbstractItemView {{
    background: {C['panel']}; border: 1px solid {C['border']}; selection-background-color: rgba(54,139,255,0.25);
    padding: 4px; border-radius: 6px;
}}
QCheckBox {{ spacing: 8px; color: {C['text']}; background: transparent; }}
QCheckBox::indicator {{ width: 18px; height: 18px; border-radius: 5px; border: 1px solid #3A6390; background: #0C1D31; }}
QCheckBox::indicator:hover {{ border-color: {C['electric']}; }}
QCheckBox::indicator:checked {{ background: {C['blue']}; border-color: {C['electric']}; image: url(:/nexus/check.svg); }}

/* Lists & scroll */
QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: none; }}
QListWidget {{ background: transparent; border: none; }}
QListWidget::item {{ border-radius: 8px; padding: 0px; margin: 1px 0px; }}
QListWidget::item:selected {{ background: rgba(54,139,255,0.16); }}
QListWidget::item:hover:!selected {{ background: rgba(54,139,255,0.06); }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: #22405F; border-radius: 4px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: #2E5580; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: #22405F; border-radius: 4px; min-width: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ background: none; border: none; height: 0; width: 0; }}

QSplitter::handle {{ background: transparent; }}
QMenu {{ background: {C['panel']}; border: 1px solid {C['border']}; border-radius: 8px; padding: 4px; }}
QMenu::item {{ padding: 7px 18px; border-radius: 5px; }}
QMenu::item:selected {{ background: rgba(54,139,255,0.2); }}
QDialog {{ background: {C['bg2']}; }}
QMessageBox {{ background: {C['bg2']}; }}
QCalendarWidget QWidget {{ alternate-background-color: {C['panel']}; }}
QCalendarWidget QAbstractItemView {{ background: {C['panel']}; selection-background-color: {C['blue']}; }}
QTabBar::tab {{ background: transparent; padding: 8px 14px; color: {C['text2']}; border-bottom: 2px solid transparent; }}
QTabBar::tab:selected {{ color: {C['text']}; border-bottom: 2px solid {C['blue']}; }}
QProgressBar {{ background: #0C1D31; border: none; border-radius: 2px; height: 3px; }}
QProgressBar::chunk {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {C['blue']}, stop:1 {C['cyan']}); border-radius: 2px; }}
"""
