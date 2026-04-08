"""
GUI Application for Flash Player Game Assistant.
Dark-themed Tkinter interface with tabs for all features.
"""

import os
import sys
import threading
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
from typing import Optional

import keyboard

from config.settings import Settings
from core.auto_actions import AutoClicker, AutoKeyPresser, MacroRecorder
from core.input_simulator import InputSimulator
from core.memory_reader import MemoryReader, ValueType
from core.screen_capture import ScreenCapture
from core.screen_ocr import ScreenOCR, OCRRegion
from core.sol_reader import SOLReader
from core.swf_analyzer import SWFAnalyzer
from core.trace_log import TraceLogMonitor
from core.window_manager import WindowManager
from utils.logger import get_logger

logger = get_logger("GUI")

# ── Dark Theme Colors ────────────────────────────────────────────
BG_DARK = "#1a1a2e"
BG_CARD = "#16213e"
BG_INPUT = "#0f3460"
FG_TEXT = "#e0e0e0"
FG_DIM = "#8899aa"
FG_ACCENT = "#00d2ff"
FG_SUCCESS = "#00e676"
FG_WARNING = "#ffab00"
FG_DANGER = "#ff1744"
BTN_PRIMARY = "#0f3460"
BTN_HOVER = "#1a4f8a"
BTN_DANGER = "#b71c1c"


class FlashAssistantApp:
    """Main GUI application for Flash Player Game Assistant."""

    def __init__(self, settings: Settings):
        self.settings = settings

        # Core modules (initialized lazily)
        self.wm = WindowManager(
            process_name=settings.process_name,
            title_keyword=settings.window_title_keyword,
        )
        self.input_sim = InputSimulator(
            window_manager=self.wm,
            dry_run=settings.dry_run,
            move_duration=settings.mouse_move_duration,
            random_offset=settings.random_offset_pixels,
        )
        self.screen_cap = ScreenCapture(
            window_manager=self.wm,
            screenshot_dir=settings.screenshot_dir,
        )
        self.mem_reader: Optional[MemoryReader] = None
        self.auto_clicker: Optional[AutoClicker] = None
        self.auto_key: Optional[AutoKeyPresser] = None
        self.macro = MacroRecorder(
            input_sim=self.input_sim,
            emergency_key=settings.emergency_stop_key,
        )
        self.sol_reader = SOLReader()
        self.screen_ocr = ScreenOCR(screen_capture=self.screen_cap)
        self.swf_analyzer = SWFAnalyzer()
        self.trace_monitor = TraceLogMonitor()

        # Build window
        self.root = tk.Tk()
        self.root.title("⚡ Flash Game Assistant")
        self.root.geometry("720x580")
        self.root.minsize(680, 520)
        self.root.configure(bg=BG_DARK)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

        # Try to set icon
        try:
            self.root.iconbitmap(default="")
        except Exception:
            pass

        self._build_ui()
        self._setup_emergency_stop()
        self._start_status_poll()

    # ━━━━ UI BUILDING ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

    def _build_ui(self) -> None:
        """Build the complete UI layout."""
        self._apply_theme()

        # ── Title Bar ──
        title_frame = tk.Frame(self.root, bg=BG_DARK)
        title_frame.pack(fill=tk.X, padx=10, pady=(10, 5))

        tk.Label(
            title_frame, text="⚡ Flash Game Assistant",
            font=("Segoe UI", 16, "bold"),
            fg=FG_ACCENT, bg=BG_DARK
        ).pack(side=tk.LEFT)

        self.status_label = tk.Label(
            title_frame, text="● Disconnected",
            font=("Segoe UI", 10),
            fg=FG_DANGER, bg=BG_DARK
        )
        self.status_label.pack(side=tk.RIGHT)

        # Dry-run indicator
        if self.settings.dry_run:
            tk.Label(
                title_frame, text="[DRY-RUN]",
                font=("Segoe UI", 10, "bold"),
                fg=FG_WARNING, bg=BG_DARK
            ).pack(side=tk.RIGHT, padx=10)

        # ── Notebook (Tabs) ──
        self.notebook = ttk.Notebook(self.root)
        self.notebook.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)

        self._build_dashboard_tab()
        self._build_screen_tab()
        self._build_auto_tab()
        self._build_memory_tab()
        self._build_sol_tab()
        self._build_ocr_tab()
        self._build_swf_tab()
        self._build_trace_tab()
        self._build_settings_tab()

        # ── Footer / Emergency Stop ──
        footer = tk.Frame(self.root, bg=BG_DARK)
        footer.pack(fill=tk.X, padx=10, pady=(0, 10))

        stop_btn = tk.Button(
            footer, text="⛔ EMERGENCY STOP (F12)",
            font=("Segoe UI", 11, "bold"),
            bg=FG_DANGER, fg="white",
            activebackground="#d50000",
            relief=tk.FLAT, cursor="hand2",
            command=self._emergency_stop,
        )
        stop_btn.pack(fill=tk.X, ipady=6)

    def _apply_theme(self) -> None:
        """Apply dark theme to ttk widgets."""
        style = ttk.Style()
        style.theme_use("clam")

        style.configure("TNotebook", background=BG_DARK, borderwidth=0)
        style.configure("TNotebook.Tab",
                        background=BG_CARD, foreground=FG_DIM,
                        padding=[14, 6],
                        font=("Segoe UI", 10))
        style.map("TNotebook.Tab",
                  background=[("selected", BG_INPUT)],
                  foreground=[("selected", FG_ACCENT)])

        style.configure("TFrame", background=BG_CARD)
        style.configure("TLabel", background=BG_CARD, foreground=FG_TEXT,
                        font=("Segoe UI", 10))
        style.configure("TButton", background=BTN_PRIMARY,
                        foreground=FG_TEXT, font=("Segoe UI", 10),
                        padding=6)
        style.map("TButton",
                  background=[("active", BTN_HOVER)])

        style.configure("TEntry", fieldbackground=BG_INPUT,
                        foreground=FG_TEXT, insertcolor=FG_TEXT)
        style.configure("TCheckbutton", background=BG_CARD,
                        foreground=FG_TEXT)
        style.configure("TCombobox", fieldbackground=BG_INPUT,
                        foreground=FG_TEXT)

        style.configure("Accent.TButton",
                        background=FG_ACCENT, foreground=BG_DARK,
                        font=("Segoe UI", 10, "bold"))

    # ── Dashboard Tab ────────────────────────────────────────────

    def _build_dashboard_tab(self) -> None:
        tab = ttk.Frame(self.notebook)
        self.notebook.add(tab, text="  Dashboard  ")

        # Window info
        info_frame = self._card(tab, "Flash Player Window")
        info_frame.pack(fill=tk.X, padx=10, pady=5)

        self.win_info_text = tk.Text(
            info_frame, height=5, bg=BG_INPUT, fg=FG_TEXT,
            font=("Consolas", 10), relief=tk.FLAT,
            state=tk.DISABLED, wrap=tk.WORD,
        )
        self.win_info_text.pack(fill=tk.X, padx=5, pady=5)

        btn_frame = tk.Frame(info_frame, bg=BG_CARD)
        btn_frame.pack(fill=tk.X, padx=5, pady=(0, 5))

        tk.Button(
            btn_frame, text="🔍 Find Window",
            bg=BTN_PRIMARY, fg=FG_TEXT, relief=tk.FLAT,
            font=("Segoe UI", 10), cursor="hand2",
            command=self._find_window,
        ).pack(side=tk.LEFT, padx=(0, 5))

        tk.Button(
            btn_frame, text="📌 Bring to Front",
            bg=BTN_PRIMARY, fg=FG_TEXT, relief=tk.FLAT,
            font=("Segoe UI", 10), cursor="hand2",
            command=lambda: self.wm.bring_to_front(),
        ).pack(side=tk.LEFT)

        # Quick actions
        quick_frame = self._card(tab, "Quick Actions")
        quick_frame.pack(fill=tk.X, padx=10, pady=5)

        actions_row = tk.Frame(quick_frame, bg=BG_CARD)
        actions_row.pack(fill=tk.X, padx=5, pady=5)

        tk.Button(
            actions_row, text="📸 Screenshot",
            bg=BTN_PRIMARY, fg=FG_TEXT, relief=tk.FLAT,
            font=("Segoe UI", 10), cursor="hand2",
            command=self._take_screenshot,
        ).pack(side=tk.LEFT, padx=(0, 5))

        tk.Button(
            actions_row, text="📂 Open Screenshots",
            bg=BTN_PRIMARY, fg=FG_TEXT, relief=tk.FLAT,
            font=("Segoe UI", 10), cursor="hand2",
            command=self._open_screenshots_dir,
        ).pack(side=tk.LEFT)

    # ── Screen Tab ───────────────────────────────────────────────

    def _build_screen_tab(self) -> None:
        tab = ttk.Frame(self.notebook)
        self.notebook.add(tab, text="  Screen  ")

        # Template matching
        tmpl_frame = self._card(tab, "Template Matching")
        tmpl_frame.pack(fill=tk.X, padx=10, pady=5)

        row1 = tk.Frame(tmpl_frame, bg=BG_CARD)
        row1.pack(fill=tk.X, padx=5, pady=5)

        tk.Label(row1, text="Template:", bg=BG_CARD, fg=FG_TEXT,
                 font=("Segoe UI", 10)).pack(side=tk.LEFT)

        self.template_path_var = tk.StringVar()
        tk.Entry(
            row1, textvariable=self.template_path_var,
            bg=BG_INPUT, fg=FG_TEXT, relief=tk.FLAT,
            font=("Consolas", 10), insertbackground=FG_TEXT,
        ).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=5)

        tk.Button(
            row1, text="Browse", bg=BTN_PRIMARY, fg=FG_TEXT,
            relief=tk.FLAT, cursor="hand2",
            command=self._browse_template,
        ).pack(side=tk.LEFT)

        row2 = tk.Frame(tmpl_frame, bg=BG_CARD)
        row2.pack(fill=tk.X, padx=5, pady=(0, 5))

        tk.Label(row2, text="Threshold:", bg=BG_CARD, fg=FG_TEXT,
                 font=("Segoe UI", 10)).pack(side=tk.LEFT)

        self.threshold_var = tk.StringVar(value="0.8")
        tk.Entry(
            row2, textvariable=self.threshold_var, width=6,
            bg=BG_INPUT, fg=FG_TEXT, relief=tk.FLAT,
            font=("Consolas", 10), insertbackground=FG_TEXT,
        ).pack(side=tk.LEFT, padx=5)

        tk.Button(
            row2, text="🔍 Find", bg=FG_ACCENT, fg=BG_DARK,
            relief=tk.FLAT, font=("Segoe UI", 10, "bold"),
            cursor="hand2",
            command=self._find_template,
        ).pack(side=tk.LEFT, padx=5)

        # Result area
        self.template_result = tk.Text(
            tmpl_frame, height=3, bg=BG_INPUT, fg=FG_SUCCESS,
            font=("Consolas", 10), relief=tk.FLAT,
            state=tk.DISABLED,
        )
        self.template_result.pack(fill=tk.X, padx=5, pady=(0, 5))

    # ── Auto Actions Tab ─────────────────────────────────────────

    def _build_auto_tab(self) -> None:
        tab = ttk.Frame(self.notebook)
        self.notebook.add(tab, text="  Auto Actions  ")

        # Auto Clicker
        clicker_frame = self._card(tab, "Auto Clicker")
        clicker_frame.pack(fill=tk.X, padx=10, pady=5)

        row = tk.Frame(clicker_frame, bg=BG_CARD)
        row.pack(fill=tk.X, padx=5, pady=5)

        tk.Label(row, text="X:", bg=BG_CARD, fg=FG_TEXT).pack(side=tk.LEFT)
        self.click_x_var = tk.StringVar(value="100")
        tk.Entry(row, textvariable=self.click_x_var, width=6,
                 bg=BG_INPUT, fg=FG_TEXT, relief=tk.FLAT,
                 insertbackground=FG_TEXT).pack(side=tk.LEFT, padx=2)

        tk.Label(row, text="Y:", bg=BG_CARD, fg=FG_TEXT).pack(side=tk.LEFT)
        self.click_y_var = tk.StringVar(value="100")
        tk.Entry(row, textvariable=self.click_y_var, width=6,
                 bg=BG_INPUT, fg=FG_TEXT, relief=tk.FLAT,
                 insertbackground=FG_TEXT).pack(side=tk.LEFT, padx=2)

        tk.Label(row, text="Delay:", bg=BG_CARD, fg=FG_TEXT).pack(side=tk.LEFT, padx=(10, 0))
        self.click_delay_min_var = tk.StringVar(
            value=str(self.settings.click_delay_min))
        tk.Entry(row, textvariable=self.click_delay_min_var, width=5,
                 bg=BG_INPUT, fg=FG_TEXT, relief=tk.FLAT,
                 insertbackground=FG_TEXT).pack(side=tk.LEFT, padx=2)
        tk.Label(row, text="-", bg=BG_CARD, fg=FG_TEXT).pack(side=tk.LEFT)
        self.click_delay_max_var = tk.StringVar(
            value=str(self.settings.click_delay_max))
        tk.Entry(row, textvariable=self.click_delay_max_var, width=5,
                 bg=BG_INPUT, fg=FG_TEXT, relief=tk.FLAT,
                 insertbackground=FG_TEXT).pack(side=tk.LEFT, padx=2)
        tk.Label(row, text="s", bg=BG_CARD, fg=FG_DIM).pack(side=tk.LEFT)

        btn_row = tk.Frame(clicker_frame, bg=BG_CARD)
        btn_row.pack(fill=tk.X, padx=5, pady=(0, 5))

        self.clicker_btn = tk.Button(
            btn_row, text="▶ Start Clicker",
            bg=FG_SUCCESS, fg=BG_DARK, relief=tk.FLAT,
            font=("Segoe UI", 10, "bold"), cursor="hand2",
            command=self._toggle_clicker,
        )
        self.clicker_btn.pack(side=tk.LEFT, padx=(0, 5))

        self.clicker_status = tk.Label(
            btn_row, text="Stopped", bg=BG_CARD, fg=FG_DIM,
            font=("Segoe UI", 10))
        self.clicker_status.pack(side=tk.LEFT)

        # Auto Key Presser
        key_frame = self._card(tab, "Auto Key Presser")
        key_frame.pack(fill=tk.X, padx=10, pady=5)

        row2 = tk.Frame(key_frame, bg=BG_CARD)
        row2.pack(fill=tk.X, padx=5, pady=5)

        tk.Label(row2, text="Keys:", bg=BG_CARD, fg=FG_TEXT).pack(side=tk.LEFT)
        self.keys_var = tk.StringVar(value="space")
        tk.Entry(
            row2, textvariable=self.keys_var,
            bg=BG_INPUT, fg=FG_TEXT, relief=tk.FLAT,
            font=("Consolas", 10), insertbackground=FG_TEXT,
        ).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=5)

        tk.Label(row2, text="(comma separated)", bg=BG_CARD, fg=FG_DIM,
                 font=("Segoe UI", 9)).pack(side=tk.LEFT)

        row3 = tk.Frame(key_frame, bg=BG_CARD)
        row3.pack(fill=tk.X, padx=5, pady=(0, 5))

        tk.Label(row3, text="Delay:", bg=BG_CARD, fg=FG_TEXT).pack(side=tk.LEFT)
        self.key_delay_min_var = tk.StringVar(
            value=str(self.settings.key_delay_min))
        tk.Entry(row3, textvariable=self.key_delay_min_var, width=5,
                 bg=BG_INPUT, fg=FG_TEXT, relief=tk.FLAT,
                 insertbackground=FG_TEXT).pack(side=tk.LEFT, padx=2)
        tk.Label(row3, text="-", bg=BG_CARD, fg=FG_TEXT).pack(side=tk.LEFT)
        self.key_delay_max_var = tk.StringVar(
            value=str(self.settings.key_delay_max))
        tk.Entry(row3, textvariable=self.key_delay_max_var, width=5,
                 bg=BG_INPUT, fg=FG_TEXT, relief=tk.FLAT,
                 insertbackground=FG_TEXT).pack(side=tk.LEFT, padx=2)
        tk.Label(row3, text="s", bg=BG_CARD, fg=FG_DIM).pack(side=tk.LEFT)

        self.key_mode_var = tk.StringVar(value="sequence")
        tk.Radiobutton(
            row3, text="Sequence", variable=self.key_mode_var,
            value="sequence", bg=BG_CARD, fg=FG_TEXT,
            selectcolor=BG_INPUT, activebackground=BG_CARD,
        ).pack(side=tk.LEFT, padx=(10, 0))
        tk.Radiobutton(
            row3, text="Random", variable=self.key_mode_var,
            value="random", bg=BG_CARD, fg=FG_TEXT,
            selectcolor=BG_INPUT, activebackground=BG_CARD,
        ).pack(side=tk.LEFT)

        btn_row2 = tk.Frame(key_frame, bg=BG_CARD)
        btn_row2.pack(fill=tk.X, padx=5, pady=(0, 5))

        self.key_btn = tk.Button(
            btn_row2, text="▶ Start Key Presser",
            bg=FG_SUCCESS, fg=BG_DARK, relief=tk.FLAT,
            font=("Segoe UI", 10, "bold"), cursor="hand2",
            command=self._toggle_key_presser,
        )
        self.key_btn.pack(side=tk.LEFT, padx=(0, 5))

        self.key_status = tk.Label(
            btn_row2, text="Stopped", bg=BG_CARD, fg=FG_DIM,
            font=("Segoe UI", 10))
        self.key_status.pack(side=tk.LEFT)

    # ── Memory Tab ───────────────────────────────────────────────

    def _build_memory_tab(self) -> None:
        tab = ttk.Frame(self.notebook)
        self.notebook.add(tab, text="  Memory  ")

        # Connection
        conn_frame = self._card(tab, "Process Connection")
        conn_frame.pack(fill=tk.X, padx=10, pady=5)

        conn_row = tk.Frame(conn_frame, bg=BG_CARD)
        conn_row.pack(fill=tk.X, padx=5, pady=5)

        self.mem_connect_btn = tk.Button(
            conn_row, text="🔗 Connect to Process",
            bg=FG_ACCENT, fg=BG_DARK, relief=tk.FLAT,
            font=("Segoe UI", 10, "bold"), cursor="hand2",
            command=self._connect_memory,
        )
        self.mem_connect_btn.pack(side=tk.LEFT, padx=(0, 10))

        self.mem_status = tk.Label(
            conn_row, text="Not connected", bg=BG_CARD, fg=FG_DIM,
            font=("Segoe UI", 10))
        self.mem_status.pack(side=tk.LEFT)

        self.mem_base_label = tk.Label(
            conn_row, text="", bg=BG_CARD, fg=FG_ACCENT,
            font=("Consolas", 10, "bold"))
        self.mem_base_label.pack(side=tk.LEFT, padx=15)

        tk.Button(
            conn_row, text="\U0001f4cb Modules",
            bg=BTN_PRIMARY, fg=FG_TEXT, relief=tk.FLAT,
            font=("Segoe UI", 9), cursor="hand2",
            command=self._show_modules,
        ).pack(side=tk.RIGHT)

        # Scanner
        scan_frame = self._card(tab, "Value Scanner (Auto-find addresses)")
        scan_frame.pack(fill=tk.X, padx=10, pady=5)

        scan_row = tk.Frame(scan_frame, bg=BG_CARD)
        scan_row.pack(fill=tk.X, padx=5, pady=5)

        tk.Label(scan_row, text="Value:", bg=BG_CARD, fg=FG_TEXT).pack(
            side=tk.LEFT)
        self.scan_value_var = tk.StringVar(value="100")
        tk.Entry(
            scan_row, textvariable=self.scan_value_var, width=12,
            bg=BG_INPUT, fg=FG_TEXT, relief=tk.FLAT,
            font=("Consolas", 10), insertbackground=FG_TEXT,
        ).pack(side=tk.LEFT, padx=5)

        tk.Label(scan_row, text="Type:", bg=BG_CARD, fg=FG_TEXT).pack(
            side=tk.LEFT)
        self.scan_type_var = tk.StringVar(value="int32")
        type_combo = ttk.Combobox(
            scan_row, textvariable=self.scan_type_var, width=8,
            values=["int32", "uint32", "int16", "float", "double", "byte"],
            state="readonly",
        )
        type_combo.pack(side=tk.LEFT, padx=5)

        scan_btn_row = tk.Frame(scan_frame, bg=BG_CARD)
        scan_btn_row.pack(fill=tk.X, padx=5, pady=(0, 5))

        tk.Button(
            scan_btn_row, text="🔍 First Scan",
            bg=FG_ACCENT, fg=BG_DARK, relief=tk.FLAT,
            font=("Segoe UI", 10, "bold"), cursor="hand2",
            command=self._first_scan,
        ).pack(side=tk.LEFT, padx=(0, 5))

        tk.Button(
            scan_btn_row, text="🔄 Next Scan",
            bg=BTN_PRIMARY, fg=FG_TEXT, relief=tk.FLAT,
            font=("Segoe UI", 10), cursor="hand2",
            command=self._next_scan,
        ).pack(side=tk.LEFT, padx=(0, 5))

        tk.Button(
            scan_btn_row, text="🗑 Reset",
            bg=BTN_DANGER, fg=FG_TEXT, relief=tk.FLAT,
            font=("Segoe UI", 10), cursor="hand2",
            command=self._reset_scan,
        ).pack(side=tk.LEFT)

        self.scan_info_label = tk.Label(
            scan_btn_row, text="No scan yet", bg=BG_CARD, fg=FG_DIM,
            font=("Segoe UI", 10))
        self.scan_info_label.pack(side=tk.LEFT, padx=10)

        # Results list
        self.scan_results_text = tk.Text(
            scan_frame, height=8, bg=BG_INPUT, fg=FG_SUCCESS,
            font=("Consolas", 10), relief=tk.FLAT, state=tk.DISABLED,
        )
        self.scan_results_text.pack(fill=tk.BOTH, expand=True, padx=5,
                                     pady=(0, 5))

        # Snapshot Diff - find addresses changed by an action
        snap_frame = self._card(
            tab, "\U0001f4f8 Snapshot Diff — Find NPC/Event Addresses"
        )
        snap_frame.pack(fill=tk.X, padx=10, pady=5)

        snap_hint = tk.Label(
            snap_frame,
            text=(
                "1) Click 'Snapshot' BEFORE acting  →  "
                "2) Click NPC / perform action  →  "
                "3) Click 'Find Changes'"
            ),
            bg=BG_CARD, fg=FG_DIM, font=("Segoe UI", 9),
        )
        snap_hint.pack(anchor=tk.W, padx=8, pady=(5, 0))

        snap_row = tk.Frame(snap_frame, bg=BG_CARD)
        snap_row.pack(fill=tk.X, padx=5, pady=5)

        tk.Button(
            snap_row, text="\U0001f4f7 Take Snapshot",
            bg=FG_ACCENT, fg=BG_DARK, relief=tk.FLAT,
            font=("Segoe UI", 10, "bold"), cursor="hand2",
            command=self._take_snapshot,
        ).pack(side=tk.LEFT, padx=(0, 5))

        tk.Button(
            snap_row, text="\U0001f50d Find Changes",
            bg=FG_SUCCESS, fg=BG_DARK, relief=tk.FLAT,
            font=("Segoe UI", 10, "bold"), cursor="hand2",
            command=self._diff_snapshot,
        ).pack(side=tk.LEFT, padx=(0, 5))

        tk.Button(
            snap_row, text="Filter Changed",
            bg=BTN_PRIMARY, fg=FG_TEXT, relief=tk.FLAT,
            font=("Segoe UI", 9), cursor="hand2",
            command=self._scan_changed,
        ).pack(side=tk.LEFT, padx=(0, 5))

        tk.Button(
            snap_row, text="Filter Unchanged",
            bg=BTN_PRIMARY, fg=FG_TEXT, relief=tk.FLAT,
            font=("Segoe UI", 9), cursor="hand2",
            command=self._scan_unchanged,
        ).pack(side=tk.LEFT)

        self.snap_info_label = tk.Label(
            snap_row, text="No snapshot yet", bg=BG_CARD, fg=FG_DIM,
            font=("Segoe UI", 10))
        self.snap_info_label.pack(side=tk.LEFT, padx=10)

        # Manual read
        read_frame = self._card(tab, "Read Address")
        read_frame.pack(fill=tk.X, padx=10, pady=5)

        read_row = tk.Frame(read_frame, bg=BG_CARD)
        read_row.pack(fill=tk.X, padx=5, pady=5)

        tk.Label(read_row, text="Address (hex):", bg=BG_CARD,
                 fg=FG_TEXT).pack(side=tk.LEFT)
        self.read_addr_var = tk.StringVar(value="0x00000000")
        tk.Entry(
            read_row, textvariable=self.read_addr_var, width=14,
            bg=BG_INPUT, fg=FG_TEXT, relief=tk.FLAT,
            font=("Consolas", 10), insertbackground=FG_TEXT,
        ).pack(side=tk.LEFT, padx=5)

        tk.Button(
            read_row, text="Read", bg=BTN_PRIMARY, fg=FG_TEXT,
            relief=tk.FLAT, cursor="hand2",
            command=self._read_address,
        ).pack(side=tk.LEFT, padx=(0, 5))

        self.read_result_label = tk.Label(
            read_row, text="", bg=BG_CARD, fg=FG_ACCENT,
            font=("Consolas", 11, "bold"))
        self.read_result_label.pack(side=tk.LEFT, padx=5)

    # ── Settings Tab ─────────────────────────────────────────────

    def _build_settings_tab(self) -> None:
        tab = ttk.Frame(self.notebook)
        self.notebook.add(tab, text="  Settings  ")

        settings_frame = self._card(tab, "General Settings")
        settings_frame.pack(fill=tk.X, padx=10, pady=5)

        # Dry-run toggle
        self.dry_run_var = tk.BooleanVar(value=self.settings.dry_run)
        tk.Checkbutton(
            settings_frame, text="Dry-Run Mode (no real input sent)",
            variable=self.dry_run_var,
            bg=BG_CARD, fg=FG_WARNING, selectcolor=BG_INPUT,
            activebackground=BG_CARD, font=("Segoe UI", 10),
            command=self._toggle_dry_run,
        ).pack(anchor=tk.W, padx=5, pady=5)

        # Process name
        proc_row = tk.Frame(settings_frame, bg=BG_CARD)
        proc_row.pack(fill=tk.X, padx=5, pady=2)
        tk.Label(proc_row, text="Process name:", bg=BG_CARD, fg=FG_TEXT,
                 font=("Segoe UI", 10)).pack(side=tk.LEFT)
        self.proc_name_var = tk.StringVar(value=self.settings.process_name)
        tk.Entry(
            proc_row, textvariable=self.proc_name_var,
            bg=BG_INPUT, fg=FG_TEXT, relief=tk.FLAT,
            font=("Consolas", 10), insertbackground=FG_TEXT,
        ).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=5)

        # Window title keyword
        title_row = tk.Frame(settings_frame, bg=BG_CARD)
        title_row.pack(fill=tk.X, padx=5, pady=2)
        tk.Label(title_row, text="Window keyword:", bg=BG_CARD, fg=FG_TEXT,
                 font=("Segoe UI", 10)).pack(side=tk.LEFT)
        self.title_kw_var = tk.StringVar(
            value=self.settings.window_title_keyword)
        tk.Entry(
            title_row, textvariable=self.title_kw_var,
            bg=BG_INPUT, fg=FG_TEXT, relief=tk.FLAT,
            font=("Consolas", 10), insertbackground=FG_TEXT,
        ).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=5)

        # Random offset
        offset_row = tk.Frame(settings_frame, bg=BG_CARD)
        offset_row.pack(fill=tk.X, padx=5, pady=2)
        tk.Label(offset_row, text="Random offset (px):", bg=BG_CARD,
                 fg=FG_TEXT, font=("Segoe UI", 10)).pack(side=tk.LEFT)
        self.offset_var = tk.StringVar(
            value=str(self.settings.random_offset_pixels))
        tk.Entry(
            offset_row, textvariable=self.offset_var, width=5,
            bg=BG_INPUT, fg=FG_TEXT, relief=tk.FLAT,
            insertbackground=FG_TEXT,
        ).pack(side=tk.LEFT, padx=5)

        # Save button
        btn_row = tk.Frame(settings_frame, bg=BG_CARD)
        btn_row.pack(fill=tk.X, padx=5, pady=(10, 5))

        tk.Button(
            btn_row, text="💾 Save Settings",
            bg=FG_ACCENT, fg=BG_DARK, relief=tk.FLAT,
            font=("Segoe UI", 10, "bold"), cursor="hand2",
            command=self._save_settings,
        ).pack(side=tk.LEFT)

    # ━━━━ HELPERS ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

    def _card(self, parent, title: str) -> tk.Frame:
        """
        Create a styled card frame with a title.
        Returns the outer frame. Content should be added to the inner frame
        which is accessible as outer._inner.

        Callers pack the returned frame, and add children to it directly
        (children are placed into the inner content area).
        """
        outer = tk.Frame(parent, bg=BG_DARK)

        tk.Label(
            outer, text=title, bg=BG_DARK, fg=FG_ACCENT,
            font=("Segoe UI", 11, "bold"), anchor=tk.W,
        ).pack(fill=tk.X, padx=2, pady=(5, 2))

        inner = tk.Frame(outer, bg=BG_CARD, highlightbackground=BG_INPUT,
                         highlightthickness=1)
        inner.pack(fill=tk.BOTH, expand=True)

        # Return inner so callers can add content widgets to it,
        # but override pack/grid to operate on outer
        inner._outer = outer
        original_pack = inner.pack
        original_grid = inner.grid

        def pack_outer(**kwargs):
            outer.pack(**kwargs)

        def grid_outer(**kwargs):
            outer.grid(**kwargs)

        inner.pack = pack_outer
        inner.grid = grid_outer

        return inner

    def _set_text(self, widget: tk.Text, text: str) -> None:
        """Set text in a disabled Text widget."""
        widget.config(state=tk.NORMAL)
        widget.delete("1.0", tk.END)
        widget.insert("1.0", text)
        widget.config(state=tk.DISABLED)

    # ━━━━ ACTIONS ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

    def _find_window(self) -> None:
        """Find and display Flash Player window info."""
        # Update process name and keyword from settings
        self.wm.process_name = self.proc_name_var.get().lower() \
            if hasattr(self, 'proc_name_var') else self.settings.process_name
        self.wm.title_keyword = self.title_kw_var.get() \
            if hasattr(self, 'title_kw_var') else self.settings.window_title_keyword

        window = self.wm.find_window()
        if window:
            info = (
                f"Title:    {window.title}\n"
                f"PID:      {window.pid}\n"
                f"Position: ({window.x}, {window.y})\n"
                f"Size:     {window.width} x {window.height}\n"
                f"Handle:   0x{window.hwnd:08X}"
            )
            self._set_text(self.win_info_text, info)
            self.status_label.config(text="● Connected", fg=FG_SUCCESS)
        else:
            self._set_text(self.win_info_text,
                           "Flash Player window not found.\n"
                           "Make sure flash.exe is running.")
            self.status_label.config(text="● Disconnected", fg=FG_DANGER)

    def _take_screenshot(self) -> None:
        """Take a screenshot of the game window."""
        if not self.wm.is_active:
            self._find_window()
        img = self.screen_cap.capture_window(save=True)
        if img is not None:
            messagebox.showinfo("Screenshot",
                                f"Saved to {self.settings.screenshot_dir}/")
        else:
            messagebox.showwarning("Screenshot",
                                   "Failed. Is Flash Player running?")

    def _open_screenshots_dir(self) -> None:
        """Open the screenshots directory in file explorer."""
        path = os.path.abspath(self.settings.screenshot_dir)
        os.makedirs(path, exist_ok=True)
        os.startfile(path)

    def _browse_template(self) -> None:
        """Browse for a template image file."""
        path = filedialog.askopenfilename(
            filetypes=[("Images", "*.png *.jpg *.bmp"), ("All", "*.*")]
        )
        if path:
            self.template_path_var.set(path)

    def _find_template(self) -> None:
        """Find template in game window."""
        if not self.wm.is_active:
            self._find_window()

        path = self.template_path_var.get()
        if not path:
            messagebox.showwarning("Template", "Select a template image first.")
            return

        try:
            threshold = float(self.threshold_var.get())
        except ValueError:
            threshold = 0.8

        result = self.screen_cap.find_template(path, threshold=threshold)
        if result:
            x, y, conf = result
            self._set_text(
                self.template_result,
                f"✓ Found at ({x}, {y}) [confidence: {conf:.2f}]"
            )
        else:
            self._set_text(self.template_result, "✗ Template not found.")

    def _toggle_clicker(self) -> None:
        """Start or stop the auto clicker."""
        if self.auto_clicker and self.auto_clicker.is_running:
            self.auto_clicker.stop()
            self.clicker_btn.config(text="▶ Start Clicker", bg=FG_SUCCESS)
            self.clicker_status.config(text="Stopped", fg=FG_DIM)
        else:
            try:
                x = int(self.click_x_var.get())
                y = int(self.click_y_var.get())
                d_min = float(self.click_delay_min_var.get())
                d_max = float(self.click_delay_max_var.get())
            except ValueError:
                messagebox.showwarning("Error", "Invalid clicker parameters.")
                return

            self.auto_clicker = AutoClicker(
                input_sim=self.input_sim,
                rel_x=x, rel_y=y,
                delay_min=d_min, delay_max=d_max,
                emergency_key=self.settings.emergency_stop_key,
            )
            self.auto_clicker.start()
            self.clicker_btn.config(text="⏹ Stop Clicker", bg=FG_DANGER)
            self.clicker_status.config(text="Running...", fg=FG_SUCCESS)

    def _toggle_key_presser(self) -> None:
        """Start or stop the auto key presser."""
        if self.auto_key and self.auto_key.is_running:
            self.auto_key.stop()
            self.key_btn.config(text="▶ Start Key Presser", bg=FG_SUCCESS)
            self.key_status.config(text="Stopped", fg=FG_DIM)
        else:
            keys_str = self.keys_var.get().strip()
            if not keys_str:
                messagebox.showwarning("Error", "Enter at least one key.")
                return

            keys = [k.strip() for k in keys_str.split(",")]
            try:
                d_min = float(self.key_delay_min_var.get())
                d_max = float(self.key_delay_max_var.get())
            except ValueError:
                messagebox.showwarning("Error", "Invalid delay parameters.")
                return

            self.auto_key = AutoKeyPresser(
                input_sim=self.input_sim,
                keys=keys,
                delay_min=d_min, delay_max=d_max,
                mode=self.key_mode_var.get(),
                emergency_key=self.settings.emergency_stop_key,
            )
            self.auto_key.start()
            self.key_btn.config(text="⏹ Stop Key Presser", bg=FG_DANGER)
            self.key_status.config(text="Running...", fg=FG_SUCCESS)

    # ── Memory Actions ───────────────────────────────────────────

    def _connect_memory(self) -> None:
        """Connect memory reader to Flash Player process."""
        if not self.wm.is_active:
            self._find_window()

        pid = self.wm.get_pid()
        if not pid:
            messagebox.showwarning(
                "Memory", "Flash Player not found. Click 'Find Window' first.")
            return

        if self.mem_reader:
            self.mem_reader.close()

        self.mem_reader = MemoryReader(
            pid=pid,
            chunk_size=self.settings.memory_scan_chunk_size,
        )
        if self.mem_reader.open():
            self.mem_status.config(
                text=f"Connected [PID={pid}]", fg=FG_SUCCESS)
            self.mem_connect_btn.config(text="🔗 Reconnect")
            # Show base address in hex
            base_hex = self.mem_reader.base_address_hex
            self.mem_base_label.config(text=f"Base: {base_hex}")
        else:
            self.mem_status.config(
                text="Failed (run as Admin?)", fg=FG_DANGER)
            self.mem_base_label.config(text="")
            self.mem_reader = None

    def _show_modules(self) -> None:
        """Show all loaded modules with base addresses in hex."""
        if not self.mem_reader or not self.mem_reader.is_open:
            messagebox.showwarning("Memory", "Connect to process first.")
            return

        # Show ALL modules, highlight flash-related ones
        modules = self.mem_reader.get_modules(flash_only=False)
        if not modules:
            messagebox.showinfo("Modules", "No modules found.")
            return

        flash_keywords = ("flash", ".ocx", "npswf", "pepflash")

        # Build formatted list
        lines = [
            f"{'Module Name':<35} {'Base Address':>12}  {'Size':>10}",
            "─" * 62,
        ]
        for name, addr, size in modules:
            size_str = f"{size / 1024:.0f} KB" if size else "?"
            lower = name.lower()
            marker = " ★" if any(k in lower for k in flash_keywords) else ""
            lines.append(
                f"{name:<35} 0x{addr:08X}  {size_str:>10}{marker}"
            )
        lines.append(f"\nTotal: {len(modules)} modules  (★ = Flash-related)")

        # Show in a popup window
        win = tk.Toplevel(self.root)
        win.title("Loaded Modules")
        win.geometry("680x500")
        win.configure(bg=BG_DARK)

        text = tk.Text(
            win, bg=BG_INPUT, fg=FG_TEXT,
            font=("Consolas", 10), relief=tk.FLAT,
        )
        text.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
        text.insert("1.0", "\n".join(lines))
        text.config(state=tk.DISABLED)

    def _first_scan(self) -> None:
        """Run first memory scan in background thread."""
        if not self.mem_reader or not self.mem_reader.is_open:
            messagebox.showwarning("Memory", "Connect to process first.")
            return

        try:
            value_str = self.scan_value_var.get()
            vtype = ValueType(self.scan_type_var.get())
            if vtype in (ValueType.FLOAT, ValueType.DOUBLE):
                value = float(value_str)
            else:
                value = int(value_str)
        except (ValueError, KeyError):
            messagebox.showwarning("Error", "Invalid scan value or type.")
            return

        self.scan_info_label.config(text="Scanning...", fg=FG_WARNING)
        self.root.update()

        def do_scan():
            count = self.mem_reader.first_scan(value, vtype)
            self.root.after(0, lambda: self._show_scan_results(count))

        threading.Thread(target=do_scan, daemon=True).start()

    def _next_scan(self) -> None:
        """Run next memory scan to narrow down results."""
        if not self.mem_reader or not self.mem_reader.is_open:
            return
        if self.mem_reader.scan_count == 0:
            messagebox.showinfo("Memory", "Run First Scan first.")
            return

        try:
            value_str = self.scan_value_var.get()
            vtype = self.mem_reader._scan_type
            if vtype in (ValueType.FLOAT, ValueType.DOUBLE):
                value = float(value_str)
            else:
                value = int(value_str)
        except ValueError:
            messagebox.showwarning("Error", "Invalid value.")
            return

        self.scan_info_label.config(text="Filtering...", fg=FG_WARNING)
        self.root.update()

        def do_scan():
            count = self.mem_reader.next_scan(value)
            self.root.after(0, lambda: self._show_scan_results(count))

        threading.Thread(target=do_scan, daemon=True).start()

    def _show_scan_results(self, count: int) -> None:
        """Display scan results in the text widget."""
        self.scan_info_label.config(
            text=f"Found: {count} addresses", fg=FG_ACCENT)

        if count == 0:
            self._set_text(self.scan_results_text,
                           "No matching addresses found.")
            return

        results = self.mem_reader.get_scan_results(max_results=50)
        lines = ["  Address       │ Value", "────────────────┼──────────────"]
        for r in results:
            lines.append(f"  {r.hex_address}  │ {r.value}")

        if count > 50:
            lines.append(f"\n  ... and {count - 50} more addresses")

        self._set_text(self.scan_results_text, "\n".join(lines))

    def _reset_scan(self) -> None:
        """Reset memory scan results."""
        if self.mem_reader:
            self.mem_reader.reset_scan()
        self.scan_info_label.config(text="Scan reset", fg=FG_DIM)
        self._set_text(self.scan_results_text, "")

    def _read_address(self) -> None:
        """Read a value from a specific memory address."""
        if not self.mem_reader or not self.mem_reader.is_open:
            messagebox.showwarning("Memory", "Connect to process first.")
            return

        try:
            addr_str = self.read_addr_var.get().strip()
            addr = int(addr_str, 16) if addr_str.startswith("0x") \
                else int(addr_str)
        except ValueError:
            messagebox.showwarning("Error", "Invalid address format.")
            return

        vtype = ValueType(self.scan_type_var.get())

        if vtype == ValueType.FLOAT:
            val = self.mem_reader.read_float(addr)
        elif vtype == ValueType.DOUBLE:
            val = self.mem_reader.read_double(addr)
        elif vtype == ValueType.INT16:
            val = self.mem_reader.read_int16(addr)
        elif vtype == ValueType.BYTE:
            val = self.mem_reader.read_byte(addr)
        else:
            val = self.mem_reader.read_int(addr)

        if val is not None:
            self.read_result_label.config(
                text=f"= {val}", fg=FG_ACCENT)
        else:
            self.read_result_label.config(
                text="= (read failed)", fg=FG_DANGER)

    # ── Snapshot Diff Actions ────────────────────────────────────

    def _take_snapshot(self) -> None:
        """Take memory snapshot before action."""
        if not self.mem_reader or not self.mem_reader.is_open:
            messagebox.showwarning("Memory", "Connect to process first.")
            return

        vtype = ValueType(self.scan_type_var.get())
        self.snap_info_label.config(text="Taking snapshot...", fg=FG_DIM)
        self.root.update()

        def do_snap():
            def progress(done, total):
                self.root.after(0, lambda: self.snap_info_label.config(
                    text=f"Scanning... {done}/{total} regions"))

            count = self.mem_reader.take_snapshot(
                value_type=vtype, progress_callback=progress)

            self.root.after(0, lambda: self.snap_info_label.config(
                text=f"\u2705 Snapshot: {count:,} addresses captured",
                fg=FG_SUCCESS))

        threading.Thread(target=do_snap, daemon=True).start()

    def _diff_snapshot(self) -> None:
        """Find addresses that changed since snapshot."""
        if not self.mem_reader or not self.mem_reader.is_open:
            messagebox.showwarning("Memory", "Connect to process first.")
            return
        if not self.mem_reader._snapshot:
            messagebox.showwarning(
                "Snapshot", "Take a snapshot first, then act in game.")
            return

        self.snap_info_label.config(text="Comparing...", fg=FG_DIM)
        self.root.update()

        def do_diff():
            def progress(done, total):
                self.root.after(0, lambda: self.snap_info_label.config(
                    text=f"Comparing... {done:,}/{total:,}"))

            count = self.mem_reader.diff_snapshot(progress_callback=progress)
            results = self.mem_reader.get_scan_results(max_results=200)

            lines = [f"Found {count:,} changed addresses:\n"]
            for r in results:
                lines.append(
                    f"  0x{r.address:08X}  =  {r.value}  ({r.value_type.value})"
                )
            if count > 200:
                lines.append(f"\n  ... +{count - 200} more")

            def update():
                self.snap_info_label.config(
                    text=f"\U0001f50d {count:,} changed", fg=FG_ACCENT)
                self._set_text(
                    self.scan_results_text, "\n".join(lines))

            self.root.after(0, update)

        threading.Thread(target=do_diff, daemon=True).start()

    def _scan_changed(self) -> None:
        """Filter to only changed addresses (repeat to narrow down)."""
        if not self.mem_reader or not self.mem_reader.is_open:
            return

        count = self.mem_reader.scan_changed()
        results = self.mem_reader.get_scan_results(max_results=200)
        lines = [f"Changed: {count:,} addresses\n"]
        for r in results:
            lines.append(f"  0x{r.address:08X}  =  {r.value}")
        self.snap_info_label.config(
            text=f"Changed: {count:,}", fg=FG_ACCENT)
        self._set_text(self.scan_results_text, "\n".join(lines))

    def _scan_unchanged(self) -> None:
        """Filter to only unchanged addresses."""
        if not self.mem_reader or not self.mem_reader.is_open:
            return

        count = self.mem_reader.scan_unchanged()
        self.snap_info_label.config(
            text=f"Unchanged: {count:,}", fg=FG_ACCENT)
        results = self.mem_reader.get_scan_results(max_results=200)
        lines = [f"Unchanged: {count:,} addresses\n"]
        for r in results:
            lines.append(f"  0x{r.address:08X}  =  {r.value}")
        self._set_text(self.scan_results_text, "\n".join(lines))

    # ── Settings Actions ─────────────────────────────────────────

    def _toggle_dry_run(self) -> None:
        """Toggle dry-run mode."""
        self.settings.dry_run = self.dry_run_var.get()
        self.input_sim.dry_run = self.settings.dry_run
        mode = "ON" if self.settings.dry_run else "OFF"
        logger.info("Dry-run mode: %s", mode)

    def _save_settings(self) -> None:
        """Save current settings to config file."""
        try:
            self.settings.process_name = self.proc_name_var.get()
            self.settings.window_title_keyword = self.title_kw_var.get()
            self.settings.random_offset_pixels = int(self.offset_var.get())
            self.settings.dry_run = self.dry_run_var.get()
        except ValueError:
            pass

        self.settings.save()
        messagebox.showinfo("Settings", "Settings saved!")

    # ━━━━ EMERGENCY STOP ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

    def _setup_emergency_stop(self) -> None:
        """Register global F12 hotkey for emergency stop."""
        try:
            keyboard.add_hotkey(
                self.settings.emergency_stop_key,
                self._emergency_stop,
                suppress=False,
            )
            logger.info(
                "Emergency stop hotkey registered: %s",
                self.settings.emergency_stop_key,
            )
        except Exception as e:
            logger.warning("Failed to register emergency hotkey: %s", e)

    def _emergency_stop(self) -> None:
        """Stop all running auto actions immediately."""
        logger.warning("⛔ EMERGENCY STOP ACTIVATED")
        if self.auto_clicker and self.auto_clicker.is_running:
            self.auto_clicker.stop()
        if self.auto_key and self.auto_key.is_running:
            self.auto_key.stop()
        self.macro.stop()

        # Update UI
        try:
            self.clicker_btn.config(text="▶ Start Clicker", bg=FG_SUCCESS)
            self.clicker_status.config(text="STOPPED (F12)", fg=FG_DANGER)
            self.key_btn.config(text="▶ Start Key Presser", bg=FG_SUCCESS)
            self.key_status.config(text="STOPPED (F12)", fg=FG_DANGER)
        except Exception:
            pass

    # ━━━━ STATUS POLLING ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

    def _start_status_poll(self) -> None:
        """Start periodic status update."""
        self._poll_status()

    def _poll_status(self) -> None:
        """Update status bar periodically."""
        if self.wm.is_active:
            self.wm.refresh_position()
            self.status_label.config(text="● Connected", fg=FG_SUCCESS)
        else:
            self.status_label.config(text="● Disconnected", fg=FG_DANGER)

        # Update auto-action counters
        if self.auto_clicker and self.auto_clicker.is_running:
            self.clicker_status.config(
                text=f"Running [{self.auto_clicker.click_count} clicks]",
                fg=FG_SUCCESS,
            )
        if self.auto_key and self.auto_key.is_running:
            self.key_status.config(
                text=f"Running [{self.auto_key.press_count} presses]",
                fg=FG_SUCCESS,
            )

        # Poll every 2 seconds
        self.root.after(2000, self._poll_status)

    # ━━━━ SOL TAB ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

    def _build_sol_tab(self) -> None:
        tab = ttk.Frame(self.notebook)
        self.notebook.add(tab, text="  SOL Reader  ")

        # Find SOL files
        find_frame = self._card(tab, "Flash SharedObjects (.sol)")
        find_frame.pack(fill=tk.X, padx=10, pady=5)

        btn_row = tk.Frame(find_frame, bg=BG_CARD)
        btn_row.pack(fill=tk.X, padx=5, pady=5)

        tk.Button(
            btn_row, text="🔍 Find .sol files",
            bg=FG_ACCENT, fg=BG_DARK, relief=tk.FLAT,
            font=("Segoe UI", 10, "bold"), cursor="hand2",
            command=self._find_sol_files,
        ).pack(side=tk.LEFT, padx=(0, 5))

        tk.Button(
            btn_row, text="📂 Browse .sol",
            bg=BTN_PRIMARY, fg=FG_TEXT, relief=tk.FLAT,
            font=("Segoe UI", 10), cursor="hand2",
            command=self._browse_sol_file,
        ).pack(side=tk.LEFT)

        self.sol_info_label = tk.Label(
            btn_row, text="", bg=BG_CARD, fg=FG_DIM,
            font=("Segoe UI", 10))
        self.sol_info_label.pack(side=tk.LEFT, padx=10)

        # SOL file list
        list_frame = tk.Frame(find_frame, bg=BG_CARD)
        list_frame.pack(fill=tk.X, padx=5, pady=(0, 5))

        self.sol_listbox = tk.Listbox(
            list_frame, height=5, bg=BG_INPUT, fg=FG_TEXT,
            font=("Consolas", 9), relief=tk.FLAT,
            selectbackground=FG_ACCENT, selectforeground=BG_DARK,
        )
        self.sol_listbox.pack(fill=tk.X)
        self.sol_listbox.bind("<<ListboxSelect>>", self._on_sol_select)

        # Variables display
        vars_frame = self._card(tab, "Game Variables")
        vars_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)

        self.sol_vars_text = tk.Text(
            vars_frame, bg=BG_INPUT, fg=FG_SUCCESS,
            font=("Consolas", 10), relief=tk.FLAT,
            state=tk.DISABLED, wrap=tk.WORD,
        )
        self.sol_vars_text.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)

    def _find_sol_files(self) -> None:
        files = self.sol_reader.find_sol_files()
        self.sol_listbox.delete(0, tk.END)
        self._sol_files = files
        for f in files:
            # Show just the relative path from SharedObjects dir
            display = os.path.basename(os.path.dirname(f)) + "/" + os.path.basename(f)
            self.sol_listbox.insert(tk.END, display)
        self.sol_info_label.config(
            text=f"Found {len(files)} files", fg=FG_ACCENT)

    def _browse_sol_file(self) -> None:
        path = filedialog.askopenfilename(
            filetypes=[("Flash SharedObject", "*.sol"), ("All", "*.*")]
        )
        if path:
            self._parse_and_display_sol(path)

    def _on_sol_select(self, event) -> None:
        sel = self.sol_listbox.curselection()
        if sel and hasattr(self, "_sol_files"):
            idx = sel[0]
            if idx < len(self._sol_files):
                self._parse_and_display_sol(self._sol_files[idx])

    def _parse_and_display_sol(self, filepath: str) -> None:
        sol = self.sol_reader.parse(filepath)
        if sol:
            header = (
                f"Name: {sol.name}\n"
                f"AMF Version: {sol.amf_version}\n"
                f"Variables: {len(sol.variables)}\n"
                f"Modified: {sol.last_modified}\n"
                f"{'─' * 50}\n\n"
            )
            body = SOLReader.format_variables(sol.variables)
            self._set_text(self.sol_vars_text, header + body)
        else:
            self._set_text(self.sol_vars_text, "Failed to parse .sol file.")

    # ━━━━ OCR TAB ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

    def _build_ocr_tab(self) -> None:
        tab = ttk.Frame(self.notebook)
        self.notebook.add(tab, text="  Screen OCR  ")

        # Add region
        add_frame = self._card(tab, "Add OCR Region")
        add_frame.pack(fill=tk.X, padx=10, pady=5)

        row1 = tk.Frame(add_frame, bg=BG_CARD)
        row1.pack(fill=tk.X, padx=5, pady=5)

        tk.Label(row1, text="Name:", bg=BG_CARD, fg=FG_TEXT).pack(side=tk.LEFT)
        self.ocr_name_var = tk.StringVar(value="HP")
        tk.Entry(row1, textvariable=self.ocr_name_var, width=10,
                 bg=BG_INPUT, fg=FG_TEXT, relief=tk.FLAT,
                 insertbackground=FG_TEXT).pack(side=tk.LEFT, padx=2)

        tk.Label(row1, text="X:", bg=BG_CARD, fg=FG_TEXT).pack(side=tk.LEFT)
        self.ocr_x_var = tk.StringVar(value="50")
        tk.Entry(row1, textvariable=self.ocr_x_var, width=5,
                 bg=BG_INPUT, fg=FG_TEXT, relief=tk.FLAT,
                 insertbackground=FG_TEXT).pack(side=tk.LEFT, padx=2)

        tk.Label(row1, text="Y:", bg=BG_CARD, fg=FG_TEXT).pack(side=tk.LEFT)
        self.ocr_y_var = tk.StringVar(value="10")
        tk.Entry(row1, textvariable=self.ocr_y_var, width=5,
                 bg=BG_INPUT, fg=FG_TEXT, relief=tk.FLAT,
                 insertbackground=FG_TEXT).pack(side=tk.LEFT, padx=2)

        tk.Label(row1, text="W:", bg=BG_CARD, fg=FG_TEXT).pack(side=tk.LEFT)
        self.ocr_w_var = tk.StringVar(value="80")
        tk.Entry(row1, textvariable=self.ocr_w_var, width=5,
                 bg=BG_INPUT, fg=FG_TEXT, relief=tk.FLAT,
                 insertbackground=FG_TEXT).pack(side=tk.LEFT, padx=2)

        tk.Label(row1, text="H:", bg=BG_CARD, fg=FG_TEXT).pack(side=tk.LEFT)
        self.ocr_h_var = tk.StringVar(value="25")
        tk.Entry(row1, textvariable=self.ocr_h_var, width=5,
                 bg=BG_INPUT, fg=FG_TEXT, relief=tk.FLAT,
                 insertbackground=FG_TEXT).pack(side=tk.LEFT, padx=2)

        row2 = tk.Frame(add_frame, bg=BG_CARD)
        row2.pack(fill=tk.X, padx=5, pady=(0, 5))

        tk.Label(row2, text="Type:", bg=BG_CARD, fg=FG_TEXT).pack(side=tk.LEFT)
        self.ocr_type_var = tk.StringVar(value="int")
        ttk.Combobox(row2, textvariable=self.ocr_type_var, width=6,
                     values=["int", "float", "text"],
                     state="readonly").pack(side=tk.LEFT, padx=5)

        tk.Label(row2, text="Preprocess:", bg=BG_CARD, fg=FG_TEXT).pack(side=tk.LEFT)
        self.ocr_preprocess_var = tk.StringVar(value="dark")
        ttk.Combobox(row2, textvariable=self.ocr_preprocess_var, width=8,
                     values=["default", "dark", "light", "number"],
                     state="readonly").pack(side=tk.LEFT, padx=5)

        tk.Button(
            row2, text="➕ Add Region",
            bg=FG_SUCCESS, fg=BG_DARK, relief=tk.FLAT,
            font=("Segoe UI", 10, "bold"), cursor="hand2",
            command=self._add_ocr_region,
        ).pack(side=tk.LEFT, padx=10)

        # Read controls
        read_frame = self._card(tab, "Read Values")
        read_frame.pack(fill=tk.X, padx=10, pady=5)

        read_row = tk.Frame(read_frame, bg=BG_CARD)
        read_row.pack(fill=tk.X, padx=5, pady=5)

        tk.Button(
            read_row, text="📖 Read All Regions",
            bg=FG_ACCENT, fg=BG_DARK, relief=tk.FLAT,
            font=("Segoe UI", 10, "bold"), cursor="hand2",
            command=self._read_ocr_all,
        ).pack(side=tk.LEFT, padx=(0, 5))

        tk.Button(
            read_row, text="🗑 Clear Regions",
            bg=BTN_DANGER, fg=FG_TEXT, relief=tk.FLAT,
            font=("Segoe UI", 10), cursor="hand2",
            command=self._clear_ocr_regions,
        ).pack(side=tk.LEFT)

        # Results
        self.ocr_results_text = tk.Text(
            read_frame, height=10, bg=BG_INPUT, fg=FG_SUCCESS,
            font=("Consolas", 10), relief=tk.FLAT, state=tk.DISABLED,
        )
        self.ocr_results_text.pack(fill=tk.BOTH, expand=True, padx=5,
                                    pady=(0, 5))

    def _add_ocr_region(self) -> None:
        try:
            name = self.ocr_name_var.get().strip()
            x = int(self.ocr_x_var.get())
            y = int(self.ocr_y_var.get())
            w = int(self.ocr_w_var.get())
            h = int(self.ocr_h_var.get())
        except ValueError:
            messagebox.showwarning("Error", "Invalid OCR region parameters.")
            return
        if not name:
            messagebox.showwarning("Error", "Region name is required.")
            return

        self.screen_ocr.add_region(
            name=name, x=x, y=y, width=w, height=h,
            value_type=self.ocr_type_var.get(),
            preprocess=self.ocr_preprocess_var.get(),
        )
        messagebox.showinfo("OCR", f"Region '{name}' added.")

    def _read_ocr_all(self) -> None:
        if not self.wm.is_active:
            self._find_window()

        regions = self.screen_ocr.get_regions()
        if not regions:
            messagebox.showinfo("OCR", "No regions defined. Add one first.")
            return

        results = self.screen_ocr.read_all()
        lines = ["  Region        │ Value          │ Confidence"]
        lines.append("────────────────┼────────────────┼───────────")
        for r in results:
            lines.append(
                f"  {r.region_name:<14}│ {str(r.parsed_value):<14} │ {r.confidence:.0f}%"
            )
        if not results:
            lines.append("  No results (Tesseract installed?)")
        self._set_text(self.ocr_results_text, "\n".join(lines))

    def _clear_ocr_regions(self) -> None:
        self.screen_ocr.clear_regions()
        self._set_text(self.ocr_results_text, "All regions cleared.")

    # ━━━━ SWF TAB ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

    def _build_swf_tab(self) -> None:
        tab = ttk.Frame(self.notebook)
        self.notebook.add(tab, text="  SWF Analysis  ")

        # File / URL selection
        file_frame = self._card(tab, "Analyze SWF (File or URL)")
        file_frame.pack(fill=tk.X, padx=10, pady=5)

        row = tk.Frame(file_frame, bg=BG_CARD)
        row.pack(fill=tk.X, padx=5, pady=5)

        tk.Label(row, text="URL / File:", bg=BG_CARD, fg=FG_TEXT,
                 font=("Segoe UI", 10)).pack(side=tk.LEFT)

        self.swf_path_var = tk.StringVar()
        tk.Entry(
            row, textvariable=self.swf_path_var,
            bg=BG_INPUT, fg=FG_TEXT, relief=tk.FLAT,
            font=("Consolas", 10), insertbackground=FG_TEXT,
        ).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=5)

        tk.Button(
            row, text="Browse", bg=BTN_PRIMARY, fg=FG_TEXT,
            relief=tk.FLAT, cursor="hand2",
            command=self._browse_swf,
        ).pack(side=tk.LEFT, padx=(0, 5))

        tk.Button(
            row, text="\U0001f52c Analyze",
            bg=FG_ACCENT, fg=BG_DARK, relief=tk.FLAT,
            font=("Segoe UI", 10, "bold"), cursor="hand2",
            command=self._analyze_swf,
        ).pack(side=tk.LEFT)

        hint = tk.Label(
            file_frame,
            text="Paste game URL (http://...) or browse local .swf file",
            bg=BG_CARD, fg=FG_DIM, font=("Segoe UI", 9),
        )
        hint.pack(anchor=tk.W, padx=8, pady=(0, 5))

        # Cache scanner
        cache_frame = self._card(tab, "Find Cached SWF Files")
        cache_frame.pack(fill=tk.X, padx=10, pady=5)

        cache_btn_row = tk.Frame(cache_frame, bg=BG_CARD)
        cache_btn_row.pack(fill=tk.X, padx=5, pady=5)

        tk.Button(
            cache_btn_row, text="\U0001f50d Scan Cache",
            bg=FG_ACCENT, fg=BG_DARK, relief=tk.FLAT,
            font=("Segoe UI", 10, "bold"), cursor="hand2",
            command=self._scan_swf_cache,
        ).pack(side=tk.LEFT, padx=(0, 5))

        self.swf_cache_label = tk.Label(
            cache_btn_row, text="Scans Flash Player & browser cache",
            bg=BG_CARD, fg=FG_DIM, font=("Segoe UI", 9))
        self.swf_cache_label.pack(side=tk.LEFT, padx=5)

        self.swf_cache_listbox = tk.Listbox(
            cache_frame, height=4, bg=BG_INPUT, fg=FG_TEXT,
            font=("Consolas", 9), relief=tk.FLAT,
            selectbackground=FG_ACCENT, selectforeground=BG_DARK,
        )
        self.swf_cache_listbox.pack(fill=tk.X, padx=5, pady=(0, 5))
        self.swf_cache_listbox.bind(
            "<<ListboxSelect>>", self._on_cache_swf_select
        )

        # Results
        result_frame = self._card(tab, "Analysis Results")
        result_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)

        result_btn_row = tk.Frame(result_frame, bg=BG_CARD)
        result_btn_row.pack(fill=tk.X, padx=5, pady=(5, 0))

        tk.Button(
            result_btn_row, text="\U0001f4be Save Results",
            bg=FG_SUCCESS, fg=BG_DARK, relief=tk.FLAT,
            font=("Segoe UI", 10, "bold"), cursor="hand2",
            command=self._save_swf_results,
        ).pack(side=tk.RIGHT)

        self.swf_results_text = tk.Text(
            result_frame, bg=BG_INPUT, fg=FG_TEXT,
            font=("Consolas", 10), relief=tk.FLAT,
            state=tk.DISABLED, wrap=tk.WORD,
        )
        self.swf_results_text.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)

    def _browse_swf(self) -> None:
        path = filedialog.askopenfilename(
            filetypes=[("SWF Files", "*.swf"), ("All", "*.*")]
        )
        if path:
            self.swf_path_var.set(path)

    def _save_swf_results(self) -> None:
        content = self.swf_results_text.get("1.0", tk.END).strip()
        if not content or content in ("", "Analyzing..."):
            messagebox.showinfo("SWF", "No results to save.")
            return

        path = filedialog.asksaveasfilename(
            defaultextension=".txt",
            filetypes=[
                ("Text File", "*.txt"),
                ("JSON File", "*.json"),
                ("All", "*.*"),
            ],
            initialfile="swf_analysis.txt",
        )
        if not path:
            return

        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write(content)
            messagebox.showinfo("SWF", f"Results saved to:\n{path}")
            logger.info("SWF results saved to %s", path)
        except OSError as e:
            messagebox.showerror("Error", f"Failed to save: {e}")

    def _scan_swf_cache(self) -> None:
        self.swf_cache_label.config(text="Scanning...", fg=FG_DIM)
        self.root.update()

        def do_scan():
            cached = self.swf_analyzer.find_cached_swfs()
            self._swf_cache_files = cached

            def update_ui():
                self.swf_cache_listbox.delete(0, tk.END)
                for item in cached:
                    from datetime import datetime
                    mtime = datetime.fromtimestamp(
                        item["modified"]
                    ).strftime("%Y-%m-%d %H:%M")
                    display = (
                        f"{item['filename']}  "
                        f"({item['size_str']}, {mtime})"
                    )
                    self.swf_cache_listbox.insert(tk.END, display)
                self.swf_cache_label.config(
                    text=f"Found {len(cached)} SWF files",
                    fg=FG_ACCENT,
                )

            self.root.after(0, update_ui)

        threading.Thread(target=do_scan, daemon=True).start()

    def _on_cache_swf_select(self, event) -> None:
        sel = self.swf_cache_listbox.curselection()
        if sel and hasattr(self, "_swf_cache_files"):
            idx = sel[0]
            if idx < len(self._swf_cache_files):
                path = self._swf_cache_files[idx]["path"]
                self.swf_path_var.set(path)

    def _analyze_swf(self) -> None:
        path_or_url = self.swf_path_var.get().strip()
        if not path_or_url:
            messagebox.showwarning("SWF", "Enter a URL or select a file.")
            return

        self._set_text(self.swf_results_text, "Analyzing...")
        self.root.update()

        is_url = path_or_url.startswith(("http://", "https://"))

        def do_analyze():
            if is_url:
                self.root.after(0, lambda: self._set_text(
                    self.swf_results_text, "Downloading SWF from URL..."))
                result = self.swf_analyzer.analyze_url(path_or_url)
            else:
                result = self.swf_analyzer.analyze(path_or_url)

            if result:
                summary = self.swf_analyzer.get_summary(result)
                self.root.after(0, lambda: self._set_text(
                    self.swf_results_text, summary))
            else:
                msg = ("Failed to download or analyze SWF from URL."
                       if is_url else "Failed to analyze SWF file.")
                self.root.after(0, lambda: self._set_text(
                    self.swf_results_text, msg))

        threading.Thread(target=do_analyze, daemon=True).start()


    # ━━━━ TRACE LOG TAB ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

    def _build_trace_tab(self) -> None:
        tab = ttk.Frame(self.notebook)
        self.notebook.add(tab, text="  Trace Log  ")

        # Setup & Controls
        ctrl_frame = self._card(tab, "Flash Trace Log Monitor")
        ctrl_frame.pack(fill=tk.X, padx=10, pady=5)

        row1 = tk.Frame(ctrl_frame, bg=BG_CARD)
        row1.pack(fill=tk.X, padx=5, pady=5)

        tk.Button(
            row1, text="⚙ Setup mm.cfg",
            bg=FG_ACCENT, fg=BG_DARK, relief=tk.FLAT,
            font=("Segoe UI", 10, "bold"), cursor="hand2",
            command=self._setup_trace_cfg,
        ).pack(side=tk.LEFT, padx=(0, 5))

        tk.Button(
            row1, text="▶ Start Monitor",
            bg=FG_SUCCESS, fg=BG_DARK, relief=tk.FLAT,
            font=("Segoe UI", 10, "bold"), cursor="hand2",
            command=self._start_trace_monitor,
        ).pack(side=tk.LEFT, padx=(0, 5))

        tk.Button(
            row1, text="⏹ Stop",
            bg=BTN_DANGER, fg=FG_TEXT, relief=tk.FLAT,
            font=("Segoe UI", 10), cursor="hand2",
            command=self._stop_trace_monitor,
        ).pack(side=tk.LEFT, padx=(0, 5))

        tk.Button(
            row1, text="🗑 Clear",
            bg=BTN_PRIMARY, fg=FG_TEXT, relief=tk.FLAT,
            font=("Segoe UI", 10), cursor="hand2",
            command=self._clear_trace_log,
        ).pack(side=tk.LEFT)

        self.trace_status_label = tk.Label(
            row1, text="⏸ Stopped", bg=BG_CARD, fg=FG_DIM,
            font=("Segoe UI", 10, "bold"))
        self.trace_status_label.pack(side=tk.LEFT, padx=15)

        # Filter row
        row2 = tk.Frame(ctrl_frame, bg=BG_CARD)
        row2.pack(fill=tk.X, padx=5, pady=(0, 5))

        tk.Label(row2, text="Filter:", bg=BG_CARD, fg=FG_TEXT,
                 font=("Segoe UI", 10)).pack(side=tk.LEFT)

        self.trace_filter_var = tk.StringVar()
        tk.Entry(
            row2, textvariable=self.trace_filter_var, width=30,
            bg=BG_INPUT, fg=FG_TEXT, relief=tk.FLAT,
            font=("Consolas", 10), insertbackground=FG_TEXT,
        ).pack(side=tk.LEFT, padx=5)

        tk.Label(row2, text="(comma-separated keywords, empty = all)",
                 bg=BG_CARD, fg=FG_DIM, font=("Segoe UI", 9)).pack(
            side=tk.LEFT, padx=5)

        # mm.cfg info
        info_frame = self._card(tab, "Configuration Status")
        info_frame.pack(fill=tk.X, padx=10, pady=5)

        self.trace_info_text = tk.Text(
            info_frame, height=4, bg=BG_INPUT, fg=FG_DIM,
            font=("Consolas", 9), relief=tk.FLAT, state=tk.DISABLED,
        )
        self.trace_info_text.pack(fill=tk.X, padx=5, pady=5)
        self._refresh_trace_info()

        # Log output
        log_frame = self._card(tab, "Live Trace Output")
        log_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)

        self.trace_log_text = tk.Text(
            log_frame, bg=BG_INPUT, fg=FG_TEXT,
            font=("Consolas", 9), relief=tk.FLAT,
            state=tk.DISABLED, wrap=tk.WORD,
        )
        self.trace_log_text.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)

        # Color tags for categories
        self.trace_log_text.tag_config("error", foreground="#ff6b6b")
        self.trace_log_text.tag_config("warning", foreground="#ffd93d")
        self.trace_log_text.tag_config("event", foreground="#6bcbff")
        self.trace_log_text.tag_config("trace", foreground=FG_SUCCESS)

    def _refresh_trace_info(self) -> None:
        info = self.trace_monitor.check_mm_cfg()
        lines = [
            f"mm.cfg path:     {info['mm_cfg_path']}",
            f"mm.cfg exists:   {'✅ Yes' if info['mm_cfg_exists'] else '❌ No'}",
            f"Trace enabled:   {'✅ Yes' if info['trace_enabled'] else '❌ No (run Setup)'}",
            f"Log file:        {info['log_path']} "
            f"({'exists' if info['log_exists'] else 'not found'}, "
            f"{info['log_size']} bytes)",
        ]
        self._set_text(self.trace_info_text, "\n".join(lines))

    def _setup_trace_cfg(self) -> None:
        success = self.trace_monitor.setup_mm_cfg()
        self._refresh_trace_info()
        if success:
            messagebox.showinfo(
                "Trace Log",
                "mm.cfg configured!\n\n"
                "⚠ Restart Flash Player for changes to take effect.\n"
                "After restart, click 'Start Monitor' to see trace output."
            )
        else:
            messagebox.showerror("Trace Log", "Failed to setup mm.cfg.")

    def _start_trace_monitor(self) -> None:
        # Apply filters
        filter_text = self.trace_filter_var.get().strip()
        if filter_text:
            keywords = [kw.strip() for kw in filter_text.split(",") if kw.strip()]
            self.trace_monitor.set_filters(keywords)
        else:
            self.trace_monitor.set_filters([])

        self.trace_monitor.start(
            callback=self._on_trace_entry,
            poll_interval=0.5,
        )
        self.trace_status_label.config(text="▶ Monitoring", fg=FG_SUCCESS)
        self._refresh_trace_info()

    def _stop_trace_monitor(self) -> None:
        self.trace_monitor.stop()
        self.trace_status_label.config(text="⏸ Stopped", fg=FG_DIM)

    def _clear_trace_log(self) -> None:
        self.trace_monitor.clear()
        self.trace_monitor.clear_log_file()
        self._set_text(self.trace_log_text, "")
        self._refresh_trace_info()

    def _on_trace_entry(self, entry) -> None:
        """Callback for new trace entries — update GUI from main thread."""
        def update():
            self.trace_log_text.config(state=tk.NORMAL)
            line = f"{entry}\n"
            self.trace_log_text.insert(tk.END, line, entry.category)
            self.trace_log_text.see(tk.END)
            self.trace_log_text.config(state=tk.DISABLED)
        self.root.after(0, update)

    # ━━━━ LIFECYCLE ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

    def _on_close(self) -> None:
        """Handle window close."""
        self._emergency_stop()
        self.trace_monitor.stop()
        if self.mem_reader:
            self.mem_reader.close()
        self.screen_cap.close()
        try:
            keyboard.unhook_all()
        except Exception:
            pass
        self.root.destroy()

    def run(self) -> None:
        """Start the main GUI loop."""
        logger.info("Starting Flash Game Assistant GUI...")
        # Auto-detect window on startup
        self.root.after(500, self._find_window)
        self.root.mainloop()
