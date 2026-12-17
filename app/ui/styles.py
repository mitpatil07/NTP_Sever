QSS = """
* { font-family: "Segoe UI", "Noto Sans", sans-serif; font-size: 10.5pt; color: #1e293b; }
QMainWindow, QWidget#root { background: #f1f5f9; }
QFrame#card { background: white; border: 1px solid #e2e8f0; border-radius: 14px; }
QLabel { background: transparent; }
QLabel#title { font-size: 20pt; font-weight: 700; color: #0f172a; }
QLabel#subtitle { color: #64748b; }
QLabel#caption { color: #64748b; font-size: 8.5pt; font-weight: 700; letter-spacing: 1px; }
QLabel#bigvalue { font-size: 17pt; font-weight: 700; color: #0f172a; }
QLabel#clock { font-family: Consolas, "DejaVu Sans Mono", monospace; font-size: 25pt; font-weight: 700; color: #1d4ed8; }
QLabel#hint { color: #64748b; }
QLabel#stat { font-size: 14pt; font-weight: 700; }
QLabel#badge { padding: 4px 12px; border-radius: 11px; font-weight: 600; }
QLabel#badge[state="ok"] { background: #dcfce7; color: #166534; }
QLabel#badge[state="bad"] { background: #fee2e2; color: #991b1b; }
QLabel#badge[state="idle"] { background: #e2e8f0; color: #475569; }
QLabel#badge[state="wait"] { background: #fef3c7; color: #92400e; }
QLabel#link { font-size: 15pt; font-weight: 700; padding: 10px 16px; border-radius: 10px; }
QLabel#link[state="ok"] { background: #dcfce7; color: #166534; }
QLabel#link[state="bad"] { background: #fee2e2; color: #991b1b; }
QLabel#link[state="wait"] { background: #fef3c7; color: #92400e; }
QPushButton { background: white; border: 1px solid #cbd5e1; border-radius: 9px; padding: 9px 18px; font-weight: 600; }
QPushButton:hover { background: #f8fafc; border-color: #94a3b8; }
QPushButton:disabled { color: #94a3b8; background: #f1f5f9; }
QPushButton#primary { background: #2563eb; border-color: #2563eb; color: white; padding: 11px 26px; }
QPushButton#primary:hover { background: #1d4ed8; }
QPushButton#primary:disabled { background: #93c5fd; border-color: #93c5fd; color: white; }
QPushButton#danger { background: #dc2626; border-color: #dc2626; color: white; padding: 11px 26px; }
QPushButton#danger:hover { background: #b91c1c; }
QPushButton#seg { padding: 14px 10px; font-size: 11.5pt; border-radius: 12px; }
QPushButton#seg:checked { background: #2563eb; border-color: #2563eb; color: white; }
QPushButton#seg:disabled:!checked { color: #94a3b8; }
QPushButton#warnbtn { background: #f59e0b; border-color: #f59e0b; color: white; padding: 6px 14px; }
QLineEdit, QComboBox, QDoubleSpinBox { background: white; border: 1px solid #cbd5e1; border-radius: 8px; padding: 8px 10px; min-height: 22px; }
QLineEdit:focus, QComboBox:focus, QDoubleSpinBox:focus { border: 1px solid #2563eb; }
QComboBox#ipbox { font-size: 15pt; font-weight: 700; border: none; background: transparent; padding: 0; color: #0f172a; }
QComboBox#ipbox QAbstractItemView { font-size: 11pt; }
QTableWidget { background: white; border: 1px solid #e2e8f0; border-radius: 8px; gridline-color: #f1f5f9; alternate-background-color: #f8fafc; }
QHeaderView::section { background: #f1f5f9; color: #475569; padding: 7px; border: none; font-weight: 700; }
QTextEdit#log { background: #0f172a; border-radius: 10px; border: none; padding: 8px; font-family: Consolas, "DejaVu Sans Mono", monospace; font-size: 9.5pt; }
QCheckBox { spacing: 8px; }
"""
