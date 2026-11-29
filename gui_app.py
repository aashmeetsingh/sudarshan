"""
Sudarshana — GUI Application
Modern, high-tech interface for real-time face recognition & target matching.
Allows uploading reference photos, capturing target faces from camera feed,
adjusting thresholds live, monitoring real-time biometric similarity, and viewing match history.
"""

import os
import cv2
import sys
import time
import logging
import threading
from PIL import Image, ImageTk
from tkinter import BooleanVar, Checkbutton, filedialog, messagebox

# Gracefully support CustomTkinter with standard Tkinter fallback
try:
    import customtkinter as ctk
    HAS_CUSTOMTKINTER = True
except ImportError:
    import tkinter as ctk
    HAS_CUSTOMTKINTER = False

from engine import FaceEngine, EngineState, FaceTarget
from config import (
    APP_NAME, APP_SUBTITLE, WINDOW_TITLE,
    WINDOW_MIN_WIDTH, WINDOW_MIN_HEIGHT,
    DEFAULT_CAMERA_SOURCE, DEFAULT_MATCH_THRESHOLD,
    COLOR_BG_DARK, COLOR_BG_CARD, COLOR_BG_CARD_LIGHT,
    COLOR_BORDER, COLOR_ACCENT, COLOR_ACCENT_HOVER,
    COLOR_SUCCESS, COLOR_SUCCESS_HOVER,
    COLOR_WARNING, COLOR_DANGER, COLOR_DANGER_HOVER,
    COLOR_TEXT_PRIMARY, COLOR_TEXT_SECONDARY,
    SNAPSHOTS_DIR,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s │ %(levelname)-7s │ %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("sudarshana-gui")


class SudarshanaApp(ctk.CTk if HAS_CUSTOMTKINTER else ctk.Tk):
    """Main Desktop UI for Sudarshana Face Recognition."""

    def __init__(self):
        super().__init__()

        # Window configuration
        self.title(WINDOW_TITLE)
        self.minsize(WINDOW_MIN_WIDTH, WINDOW_MIN_HEIGHT)
        self.geometry("1220x780")

        if HAS_CUSTOMTKINTER:
            self.configure(fg_color=COLOR_BG_DARK)
            ctk.set_appearance_mode("dark")
        else:
            self.configure(bg=COLOR_BG_DARK)

        # Engine & Runtime State
        self._engine: FaceEngine | None = None
        self._photo_image = None
        self._target_thumb_image = None
        self._camera_source = DEFAULT_CAMERA_SOURCE
        self._video_completion_pending = False
<<<<<<< Updated upstream
=======
        self._encrypted_video_temp = None
        self._multi_engines = {}
        self._multi_window = None
        self._multi_labels = {}
        self._multi_images = {}
        self._server_url = "http://127.0.0.1:8765"
>>>>>>> Stashed changes
        self._analyze_every_frame = BooleanVar(self, value=False)
        self._threshold = DEFAULT_MATCH_THRESHOLD
        self._selected_target_idx = 0
        self._targets_cache: list[FaceTarget] = []
        self._last_similarity = 0.0
        self._last_history_sig: tuple[int, float] | None = None

        # Build interface
        self._build_ui()
        self._set_stream_running(False)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

        # Refresh existing targets & history placeholder in UI
        self._refresh_targets_display()
        self._sync_history([])

        # Start periodic video refresh loop
        self._update_frame()

    # ══════════════════════════════════════════════════════════════
    #  UI Construction
    # ══════════════════════════════════════════════════════════════
    def _build_ui(self):
        # ── Top Bar ───────────────────────────────────────────────
        top_bar = self._create_frame(self, fg_color=COLOR_BG_CARD, height=58)
        top_bar.pack(fill="x", padx=0, pady=0)
        top_bar.pack_propagate(False)

        title_lbl = self._create_label(
            top_bar, text=f"👁️  {APP_NAME.upper()}",
            font=("Segoe UI", 19, "bold"),
            text_color=COLOR_ACCENT,
        )
        title_lbl.pack(side="left", padx=20)

        subtitle_lbl = self._create_label(
            top_bar, text=APP_SUBTITLE,
            font=("Segoe UI", 12),
            text_color=COLOR_TEXT_SECONDARY,
        )
        subtitle_lbl.pack(side="left", padx=(0, 20))

        self._fps_label = self._create_label(
            top_bar, text="FPS: --",
            font=("Consolas", 12),
            text_color=COLOR_TEXT_SECONDARY,
        )
        self._fps_label.pack(side="right", padx=20)

        self._status_badge = self._create_label(
            top_bar, text="● OFFLINE",
            font=("Segoe UI", 11, "bold"),
            text_color="#ff4444",
        )
        self._status_badge.pack(side="right", padx=10)

        # ── Main Two-Column Layout ────────────────────────────────
        content = self._create_frame(self, fg_color="transparent")
        content.pack(fill="both", expand=True, padx=16, pady=12)
        content.grid_columnconfigure(0, weight=3)  # Camera column
        content.grid_columnconfigure(1, weight=2)  # Controls sidebar
        content.grid_rowconfigure(0, weight=1)

        self._build_camera_panel(content)
        self._build_sidebar(content)

    def _build_camera_panel(self, parent):
        camera_card = self._create_frame(
            parent, fg_color=COLOR_BG_CARD, corner_radius=12,
            border_width=1, border_color=COLOR_BORDER,
        )
        camera_card.grid(row=0, column=0, sticky="nsew", padx=(0, 8))

        # Card Header
        header = self._create_frame(camera_card, fg_color="transparent", height=42)
        header.pack(fill="x", padx=16, pady=(10, 0))
        header.pack_propagate(False)

        self._create_label(
            header, text="📹  Live Optical Feed",
            font=("Segoe UI", 14, "bold"),
            text_color=COLOR_TEXT_PRIMARY,
        ).pack(side="left")

        self._detect_pill = self._create_label(
            header, text="  NO FACE  ",
            font=("Segoe UI", 10, "bold"),
            text_color=COLOR_TEXT_SECONDARY,
            fg_color="#1c2436",
            corner_radius=6,
        )
        self._detect_pill.pack(side="right")

        self._snap_frame_btn = self._create_button(
            header, text="📷 Snapshot", height=26, width=96,
            command=self._on_manual_snapshot,
            fg_color="#1e273a", hover_color="#2b3852",
            font=("Segoe UI", 10),
        )
        self._snap_frame_btn.pack(side="right", padx=(0, 8))

        # Video Canvas
        self._video_label = self._create_label(
            camera_card, text="Camera Offline\nClick 'Start Stream' to activate",
            fg_color="#070a10", corner_radius=8,
            font=("Segoe UI", 14), text_color=COLOR_TEXT_SECONDARY,
        )
        self._video_label.pack(fill="both", expand=True, padx=14, pady=12)

    def _build_sidebar(self, parent):
        sidebar = self._create_frame(parent, fg_color="transparent")
        sidebar.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
        sidebar.grid_columnconfigure(0, weight=1)
        sidebar.grid_rowconfigure(3, weight=1)  # History expands

        # ── Card 1: Target Registration ───────────────────────────
        target_card = self._create_frame(
            sidebar, fg_color=COLOR_BG_CARD, corner_radius=12,
            border_width=1, border_color=COLOR_BORDER,
        )
        target_card.grid(row=0, column=0, sticky="ew", pady=(0, 8))

        self._create_label(
            target_card, text="🎯  Target Face Profile",
            font=("Segoe UI", 13, "bold"),
            text_color=COLOR_TEXT_PRIMARY,
        ).pack(anchor="w", padx=16, pady=(12, 6))

        profile_row = self._create_frame(target_card, fg_color="transparent")
        profile_row.pack(fill="x", padx=16, pady=(0, 8))

        # Thumbnail preview (fixed 76x76 container prevents layout jumps)
        thumb_box = self._create_frame(
            profile_row, fg_color="#0c101a", width=76, height=76,
            corner_radius=8, border_width=1, border_color=COLOR_BORDER,
        )
        thumb_box.pack(side="left", padx=(0, 12))
        thumb_box.pack_propagate(False)

        self._target_thumb_lbl = self._create_label(
            thumb_box, text="No Target\nImage",
            fg_color="#0c101a",
            corner_radius=8, font=("Segoe UI", 9),
            text_color=COLOR_TEXT_SECONDARY,
        )
        self._target_thumb_lbl.pack(fill="both", expand=True)

        # Inputs column
        inputs_col = self._create_frame(profile_row, fg_color="transparent")
        inputs_col.pack(side="left", fill="both", expand=True)

        self._target_name_entry = self._create_entry(
            inputs_col, placeholder_text="Person Name (e.g. Alice)",
            height=32,
        )
        self._target_name_entry.pack(fill="x", pady=(0, 6))

        btn_row = self._create_frame(inputs_col, fg_color="transparent")
        btn_row.pack(fill="x")

        self._upload_btn = self._create_button(
            btn_row, text="📁 Upload Photo", height=30,
            command=self._on_upload_target,
            fg_color=COLOR_ACCENT, hover_color=COLOR_ACCENT_HOVER,
            text_color="#000000", font=("Segoe UI", 11, "bold"),
        )
        self._upload_btn.pack(side="left", fill="x", expand=True, padx=(0, 4))

        self._snap_target_btn = self._create_button(
            btn_row, text="📸 Snap from Feed", height=30,
            command=self._on_capture_from_camera,
            fg_color="#232f48", hover_color="#314264",
            font=("Segoe UI", 11),
        )
        self._snap_target_btn.pack(side="left", fill="x", expand=True, padx=(4, 0))

        # Target list navigation & management row
        targets_info_row = self._create_frame(target_card, fg_color="transparent")
        targets_info_row.pack(fill="x", padx=16, pady=(0, 12))

        self._prev_target_btn = self._create_button(
            targets_info_row, text="◀", height=24, width=26,
            command=lambda: self._cycle_target(-1),
            fg_color="#1e273a", hover_color="#2b3852",
            font=("Segoe UI", 10, "bold"),
        )
        self._prev_target_btn.pack(side="left", padx=(0, 4))

        self._next_target_btn = self._create_button(
            targets_info_row, text="▶", height=24, width=26,
            command=lambda: self._cycle_target(1),
            fg_color="#1e273a", hover_color="#2b3852",
            font=("Segoe UI", 10, "bold"),
        )
        self._next_target_btn.pack(side="left", padx=(0, 8))

        self._targets_count_lbl = self._create_label(
            targets_info_row, text="Enrolled Targets: 0",
            font=("Segoe UI", 11), text_color=COLOR_TEXT_SECONDARY,
        )
        self._targets_count_lbl.pack(side="left", fill="x", expand=True, anchor="w")

        self._clear_targets_btn = self._create_button(
            targets_info_row, text="✕ Clear All", height=24, width=78,
            command=self._on_clear_targets,
            fg_color="#361a24", hover_color="#522334",
            font=("Segoe UI", 10),
        )
        self._clear_targets_btn.pack(side="right")

        self._remove_target_btn = self._create_button(
            targets_info_row, text="🗑", height=24, width=30,
            command=self._on_remove_selected_target,
            fg_color="#2d1b26", hover_color="#4a2335",
            font=("Segoe UI", 10),
        )
        self._remove_target_btn.pack(side="right", padx=(0, 4))

        # ── Card 2: Match Status ──────────────────────────────────
        self._match_card = self._create_frame(
            sidebar, fg_color=COLOR_BG_CARD, corner_radius=12,
            border_width=1, border_color=COLOR_BORDER,
        )
        self._match_card.grid(row=1, column=0, sticky="ew", pady=(0, 8))

        self._create_label(
            self._match_card, text="Biometric Match Result",
            font=("Segoe UI", 12), text_color=COLOR_TEXT_SECONDARY,
        ).pack(pady=(12, 2))

        self._match_name_lbl = self._create_label(
            self._match_card, text="NO MATCH",
            font=("Segoe UI", 22, "bold"),
            text_color=COLOR_TEXT_SECONDARY,
        )
        self._match_name_lbl.pack(pady=(0, 2))

        self._match_sub_lbl = self._create_label(
            self._match_card, text="Awaiting camera stream",
            font=("Segoe UI", 10, "bold"),
            text_color=COLOR_TEXT_SECONDARY,
        )
        self._match_sub_lbl.pack(pady=(0, 6))

        # Similarity progress bar
        self._sim_bar = self._create_progressbar(
            self._match_card, height=10,
            progress_color=COLOR_ACCENT, fg_color="#182236",
        )
        self._sim_bar.pack(fill="x", padx=24, pady=(0, 4))
        self._set_progress(self._sim_bar, 0.0)

        self._sim_percent_lbl = self._create_label(
            self._match_card, text=f"Similarity: 0.0%  (Threshold: {int(self._threshold*100)}%)",
            font=("Consolas", 11), text_color=COLOR_TEXT_SECONDARY,
        )
        self._sim_percent_lbl.pack(pady=(0, 12))

        # ── Card 3: System Controls ───────────────────────────────
        ctrl_card = self._create_frame(
            sidebar, fg_color=COLOR_BG_CARD, corner_radius=12,
            border_width=1, border_color=COLOR_BORDER,
        )
        ctrl_card.grid(row=2, column=0, sticky="ew", pady=(0, 8))

        # Camera selection row
        cam_row = self._create_frame(ctrl_card, fg_color="transparent")
        cam_row.pack(fill="x", padx=16, pady=(12, 6))

        self._create_label(cam_row, text="Source:", font=("Segoe UI", 11), text_color=COLOR_TEXT_SECONDARY).pack(side="left", padx=(0, 6))

        self._cam_entry = self._create_entry(cam_row, height=28)
        self._cam_entry.pack(side="left", fill="x", expand=True)
        self._cam_entry.insert(0, str(DEFAULT_CAMERA_SOURCE))
        self._cam_entry.bind("<Return>", lambda _e: self._on_start_stream() if not (self._engine and self._engine.state.is_running) else None)

        self._browse_cam_btn = self._create_button(
            cam_row, text="Open Video", height=28, width=80,
            command=self._on_browse_video_source,
            fg_color="#1e273a", hover_color="#2b3852",
            font=("Segoe UI", 10),
        )
        self._browse_cam_btn.pack(side="left", padx=(6, 0))

        if HAS_CUSTOMTKINTER:
            self._analysis_checkbox = ctk.CTkCheckBox(
                ctrl_card, text="Analyze every video frame", variable=self._analyze_every_frame,
            )
        else:
            self._analysis_checkbox = Checkbutton(
                ctrl_card, text="Analyze every video frame", variable=self._analyze_every_frame,
            )
        self._analysis_checkbox.pack(anchor="w", padx=16, pady=(0, 8))

        # Threshold slider
        thresh_row = self._create_frame(ctrl_card, fg_color="transparent")
        thresh_row.pack(fill="x", padx=16, pady=(0, 8))

        self._thresh_lbl = self._create_label(
            thresh_row, text=f"Sensitivity: {int(DEFAULT_MATCH_THRESHOLD*100)}%",
            font=("Segoe UI", 11), text_color=COLOR_TEXT_SECONDARY,
        )
        self._thresh_lbl.pack(side="left", padx=(0, 8))

        self._thresh_slider = self._create_slider(
            thresh_row, from_=0.40, to=0.95, number_of_steps=55,
            command=self._on_threshold_change,
        )
        self._thresh_slider.pack(side="right", fill="x", expand=True)
        self._set_slider(self._thresh_slider, DEFAULT_MATCH_THRESHOLD)

        # Start / Stop buttons row
        stream_btn_row = self._create_frame(ctrl_card, fg_color="transparent")
        stream_btn_row.pack(fill="x", padx=16, pady=(0, 12))

        self._start_btn = self._create_button(
            stream_btn_row, text="▶  Start Stream", height=36,
            fg_color=COLOR_SUCCESS, hover_color=COLOR_SUCCESS_HOVER,
            text_color="#000000", font=("Segoe UI", 12, "bold"),
            command=self._on_start_stream,
        )
        self._start_btn.pack(side="left", fill="x", expand=True, padx=(0, 4))

        self._stop_btn = self._create_button(
            stream_btn_row, text="⏹  Stop Stream", height=36,
            fg_color=COLOR_DANGER, hover_color=COLOR_DANGER_HOVER,
            font=("Segoe UI", 12, "bold"),
            command=self._on_stop_stream,
        )
        self._stop_btn.pack(side="left", fill="x", expand=True, padx=(4, 0))

        # ── Card 4: Detection History ─────────────────────────────
        history_card = self._create_frame(
            sidebar, fg_color=COLOR_BG_CARD, corner_radius=12,
            border_width=1, border_color=COLOR_BORDER,
        )
        history_card.grid(row=3, column=0, sticky="nsew", pady=(0, 0))

        hist_header = self._create_frame(history_card, fg_color="transparent")
        hist_header.pack(fill="x", padx=16, pady=(10, 4))

        self._create_label(
            hist_header, text="📜  Match Event History",
            font=("Segoe UI", 12, "bold"), text_color=COLOR_TEXT_PRIMARY,
        ).pack(side="left")

        self._create_button(
            hist_header, text="📁 Snapshots", height=22, width=82,
            command=self._on_open_snapshots,
            fg_color="#1e273a", hover_color="#2b3852",
            font=("Segoe UI", 10),
        ).pack(side="right")

        self._clear_hist_btn = self._create_button(
            hist_header, text="Clear", height=22, width=48,
            command=self._on_clear_history,
            fg_color="#1e273a", hover_color="#2b3852",
            font=("Segoe UI", 10),
        )
        self._clear_hist_btn.pack(side="right", padx=(0, 4))

        hist_body = self._create_frame(history_card, fg_color="transparent")
        hist_body.pack(fill="both", expand=True, padx=14, pady=(0, 12))

        self._history_text = self._create_textbox(hist_body)
        if HAS_CUSTOMTKINTER:
            self._history_text.pack(fill="both", expand=True)
        else:
            hist_scroll = ctk.Scrollbar(
                hist_body, orient="vertical", command=self._history_text.yview,
                bg=COLOR_BG_CARD, troughcolor="#0a0e17",
            )
            self._history_text.configure(yscrollcommand=hist_scroll.set)
            hist_scroll.pack(side="right", fill="y")
            self._history_text.pack(side="left", fill="both", expand=True)

    # ══════════════════════════════════════════════════════════════
    #  Button & Action Handlers
    # ══════════════════════════════════════════════════════════════
    def _get_engine(self) -> FaceEngine:
        """Lazily initialize and reuse a single FaceEngine instance."""
        if self._engine is None:
            self._engine = FaceEngine(
                camera_source=self._camera_source,
                match_threshold=self._threshold,
            )
        return self._engine

    def _on_start_stream(self):
        source_str = self._get_entry_text(self._cam_entry) or str(DEFAULT_CAMERA_SOURCE)
        try:
            source = int(source_str)
        except ValueError:
            source = source_str
        self._camera_source = source
        analyze_every_frame = self._analyze_every_frame.get()

        self._config(self._status_badge, text="● STARTING…", text_color=COLOR_WARNING)
        self._config(self._start_btn, state="disabled")
        self.update_idletasks()

        def _boot():
            try:
                engine = self._get_engine()
                engine.match_threshold = self._threshold
                engine.analyze_every_frame = analyze_every_frame
                engine.start(camera_source=source)
                self.after(0, self._on_source_started)
            except Exception as exc:
                err_msg = str(exc)
                logger.error("Failed to start engine: %s", err_msg)
                self.after(0, lambda msg=err_msg: self._set_stream_running(False, error=msg))

        threading.Thread(target=_boot, daemon=True).start()

    def _on_source_started(self):
        self._video_completion_pending = True
        if self._engine.state.is_running:
            self._set_stream_running(True)

    def _on_stop_stream(self):
        self._video_completion_pending = False
        if self._engine:
            self._engine.stop()
        self._set_stream_running(False)

    def _on_browse_video_source(self):
        path = filedialog.askopenfilename(
            title="Select Video File Source",
            filetypes=[
                ("Video files", "*.mp4 *.avi *.mkv *.mov *.wmv"),
                ("All files", "*.*"),
            ],
        )
        if path:
<<<<<<< Updated upstream
            self._clear_entry(self._cam_entry)
            self._cam_entry.insert(0, path)
=======
            try:
                from tkinter import simpledialog
                server = simpledialog.askstring("Upload video", "Server URL (use the Cloudflare https:// URL on another laptop):", initialvalue=self._server_url, parent=self)
                if not server: return
                server = server.strip().rstrip("/")
                if "://" not in server: server = "http://" + server
                self._server_url = server
                with urlopen(server + "/vault-key", timeout=10) as response:
                    import base64
                    server_key = base64.b64decode(json.loads(response.read().decode("utf-8"))["key"])
                import tempfile
                temp_encrypted = os.path.join(tempfile.gettempdir(), f"upload_{int(time.time()*1000)}.sdrenc")
                encrypted = encrypt_video(path, key=server_key, output_path=temp_encrypted)
                with open(encrypted, "rb") as source_file:
                    request = Request(server + "/upload-video", data=source_file.read(), headers={"Content-Type": "application/octet-stream"}, method="POST")
                with urlopen(request, timeout=60) as response:
                    uploaded = json.loads(response.read().decode("utf-8"))
                try: os.remove(encrypted)
                except OSError: pass
                self._clear_entry(self._cam_entry)
                self._cam_entry.insert(0, uploaded["path"])
                messagebox.showinfo("Video uploaded securely", "The AES-128 encrypted video was sent to the local recognition server. Click Start Stream to recognize it.")
            except Exception as exc:
                messagebox.showerror("Video upload failed", str(exc))

    def _on_server_cameras(self):
        """Fetch active laptop cameras from the LAN relay and select one as source."""
        # The Python GUI runs on the server host, so its local relay address is
        # the reliable default (the browser's tunnel URL is for camera clients).
        from tkinter import simpledialog
        server = simpledialog.askstring("Camera server", "Server URL:", initialvalue=self._server_url, parent=self)
        if not server: return
        server = server.strip().rstrip("/"); self._server_url = server
        if "://" not in server: server = "http://" + server
        try:
            with urlopen(server + "/cameras", timeout=4) as response:
                cameras = json.loads(response.read().decode("utf-8"))
            if not cameras:
                messagebox.showinfo("Camera server", f"The server at {server} is reachable, but no cameras are registered. Open {server} in a browser, start a camera, then click Server Cams again.")
                return
            choices = [f"{item.get('name','Camera')}  [{item['id']}]" for item in cameras]
            from tkinter import Toplevel, Listbox, Button, END, SINGLE
            dialog = Toplevel(self); dialog.title("Choose server camera"); dialog.transient(self); dialog.grab_set()
            listing = Listbox(dialog, selectmode=SINGLE, width=56, height=min(12, len(choices)))
            listing.pack(fill="both", expand=True, padx=12, pady=12)
            for label in choices: listing.insert(END, label)
            listing.selection_set(0)
            result = {"index": None}
            def select_camera():
                selected = listing.curselection()
                if selected: result["index"] = selected[0]
                dialog.destroy()
            Button(dialog, text="Use selected camera", command=select_camera).pack(pady=(0, 12))
            dialog.wait_window()
            if result["index"] is None: return
            match = cameras[result["index"]]
            self._clear_entry(self._cam_entry)
            self._cam_entry.insert(0, f"{server}/stream/{match['id']}")
            self._config(self._status_badge, text=f"● CAMERA SELECTED: {match.get('name','Camera')[:18]}", text_color=COLOR_ACCENT)
        except Exception as exc:
            messagebox.showerror("Camera server unavailable", f"Could not load cameras from {server}.\n\nStart lan_server.py (or run run_gui.bat) and start a camera from the server page first.\n\nDetails: {exc}")

    def _start_all_server_cameras(self):
        """Run one recognition engine per connected server camera."""
        from tkinter import simpledialog
        server = simpledialog.askstring("Camera server", "Server URL:", initialvalue=self._server_url, parent=self)
        if not server: return
        server = server.strip().rstrip("/"); self._server_url = server
        if "://" not in server: server = "http://" + server
        try:
            with urlopen(server + "/cameras", timeout=4) as response:
                cameras = json.loads(response.read().decode("utf-8"))
            if not cameras:
                messagebox.showinfo("Camera server", "No cameras are connected. Start the camera on the server page first.")
                return
            from tkinter import Toplevel
            if self._multi_window is None or not self._multi_window.winfo_exists():
                self._multi_window = Toplevel(self)
                self._multi_window.title("Sudarshana — Multi-camera Recognition")
                self._multi_window.geometry("1100x760")
                self._multi_window.protocol("WM_DELETE_WINDOW", self._stop_all_server_cameras)
                self._multi_grid = self._create_frame(self._multi_window, fg_color="transparent")
                self._multi_grid.pack(fill="both", expand=True)
            for camera in cameras:
                self._add_multi_camera(camera, server)
            self._refresh_multi_camera_views()
        except Exception as exc:
            messagebox.showerror("Multi-camera recognition", f"Could not start camera feeds from {server}:\n{exc}")

    def _add_multi_camera(self, camera, server=None):
        from tkinter import N, S, E, W
        server = server or self._server_url
        cid = camera["id"]
        if cid in self._multi_engines: return
        card = self._create_frame(self._multi_grid, fg_color=COLOR_BG_CARD, corner_radius=8)
        row, col = divmod(len(self._multi_engines), 2)
        card.grid(row=row, column=col, sticky="nsew", padx=8, pady=8)
        self._multi_grid.grid_columnconfigure(0, weight=1); self._multi_grid.grid_columnconfigure(1, weight=1)
        self._multi_grid.grid_rowconfigure(row, weight=1)
        title = self._create_label(card, text=f"{camera.get('name','Camera')} — connecting", font=("Segoe UI", 12, "bold"), text_color=COLOR_TEXT_PRIMARY)
        title.pack(anchor="w", padx=10, pady=(8, 2))
        view = self._create_label(card, text="Connecting camera stream…", fg_color="#070a10", text_color=COLOR_TEXT_SECONDARY)
        view.pack(fill="both", expand=True, padx=8, pady=8)
        engine = FaceEngine(camera_source=f"{server}/stream/{cid}", match_threshold=self._threshold)
        engine.analyze_every_frame = False
        engine.save_match_snapshots = False
        self._multi_engines[cid] = (camera, engine)
        self._multi_labels[cid] = (view, title)
        threading.Thread(target=self._start_remote_engine, args=(cid, engine), daemon=True).start()

    def _start_remote_engine(self, cid, engine):
        try:
            engine.start()
        except Exception as exc:
            self.after(0, lambda: self._set_multi_camera_error(cid, exc))

    def _set_multi_camera_error(self, cid, exc):
        if cid in self._multi_labels:
            view, title = self._multi_labels[cid]
            self._config(title, text=f"{title.cget('text').split(' — ')[0]} — ERROR: {exc}")
            self._config(view, text="Could not read server stream")

    def _refresh_multi_camera_views(self):
        if not self._multi_window or not self._multi_window.winfo_exists(): return
        for cid, (camera, engine) in list(self._multi_engines.items()):
            view, title = self._multi_labels[cid]
            frame = engine.grab_frame()
            result = engine.state.best_match
            summary = f"{camera.get('name','Camera')}  |  {engine.state.current_faces_count} face(s)"
            if result and result.is_match: summary += f"  |  {result.target_name} {result.similarity:.0%}"
            elif engine.state.status_message: summary += f"  |  {engine.state.status_message}"
            self._config(title, text=summary)
            if frame is not None:
                rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                image = Image.fromarray(rgb)
                image.thumbnail((900, 420))
                photo = ImageTk.PhotoImage(image)
                self._multi_images[cid] = photo
                self._config(view, image=photo, text="")
        # Discover cameras added after the multi-feed window was opened.
        if time.monotonic() - getattr(self, "_multi_last_discovery", 0) >= 2 and not getattr(self, "_multi_discovery_busy", False):
            self._multi_discovery_busy = True
            self._multi_last_discovery = time.monotonic()
            def discover():
                try:
                    with urlopen(self._server_url + "/cameras", timeout=2) as response:
                        current = json.loads(response.read().decode("utf-8"))
                    self.after(0, lambda: [self._add_multi_camera(cam) for cam in current if cam["id"] not in self._multi_engines])
                except Exception:
                    pass
                finally:
                    self._multi_discovery_busy = False
            threading.Thread(target=discover, daemon=True).start()
        self.after(100, self._refresh_multi_camera_views)

    def _stop_all_server_cameras(self):
        for _, engine in self._multi_engines.values(): engine.stop()
        self._multi_engines.clear(); self._multi_labels.clear(); self._multi_images.clear()
        if self._multi_window and self._multi_window.winfo_exists(): self._multi_window.destroy()
        self._multi_window = None
>>>>>>> Stashed changes

    def _on_manual_snapshot(self):
        if not self._engine or not self._engine.state.is_running:
            return
        frame = self._engine.grab_clean_frame()
        if frame is None:
            return
        best = self._engine.state.best_match
        name = best.target_name if (best and best.is_match) else "Manual"
        sim = best.similarity if best else 0.0
        saved = self._engine.save_snapshot(frame, name, sim)
        if saved:
            self._config(self._status_badge, text="● SNAPSHOT SAVED", text_color=COLOR_ACCENT)
            self.after(
                1800,
                lambda: self._config(self._status_badge, text="● ONLINE", text_color=COLOR_SUCCESS)
                if (self._engine and self._engine.state.is_running) else None,
            )

    def _on_upload_target(self):
        filetypes = [
            ("Image files", "*.jpg *.jpeg *.png *.bmp *.webp"),
            ("All files", "*.*"),
        ]
        path = filedialog.askopenfilename(title="Select Target Person Image", filetypes=filetypes)
        if not path:
            return

        name = self._get_entry_text(self._target_name_entry)
        if not name:
            name = os.path.splitext(os.path.basename(path))[0].replace("_", " ").title()

        self._config(self._upload_btn, state="disabled")

        def _enroll():
            try:
                engine = self._get_engine()
                target = engine.add_target(name, path)
                self.after(0, lambda t=target: self._on_target_enrolled(t))
            except Exception as exc:
                err_msg = str(exc)
                logger.error("Error enrolling image: %s", err_msg)
                self.after(0, lambda msg=err_msg: (
                    self._config(self._upload_btn, state="normal"),
                    messagebox.showerror("Enrollment Error", msg),
                ))

        threading.Thread(target=_enroll, daemon=True).start()

    def _on_capture_from_camera(self):
        if not self._engine or not self._engine.state.is_running:
            messagebox.showwarning("Camera Required", "Please start the camera stream first to snap a face.")
            return

        name = self._get_entry_text(self._target_name_entry)
        if not name:
            name = f"Subject-{int(time.time()) % 10000}"

        target = self._engine.enroll_from_current_frame(name)
        if target:
            self._on_target_enrolled(target)
            messagebox.showinfo("Enrolled", f"Successfully captured and enrolled: {target.name}")
        else:
            messagebox.showwarning("No Face Detected", "No clear face found in camera feed. Please face the camera and try again.")

    def _on_target_enrolled(self, target: FaceTarget):
        self._config(self._upload_btn, state="normal")
        self._clear_entry(self._target_name_entry)
        targets = self._get_engine().database.targets
        for idx, t in enumerate(targets):
            if t.id == target.id:
                self._selected_target_idx = idx
                break
        self._refresh_targets_display()

    def _cycle_target(self, delta: int):
        if not self._targets_cache:
            return
        self._selected_target_idx = (self._selected_target_idx + delta) % len(self._targets_cache)
        self._refresh_targets_display()

    def _on_remove_selected_target(self):
        if not self._targets_cache:
            return
        idx = max(0, min(self._selected_target_idx, len(self._targets_cache) - 1))
        target = self._targets_cache[idx]
        if messagebox.askyesno("Remove Target", f"Remove enrolled target '{target.name}'?"):
            self._get_engine().remove_target(target.id)
            self._selected_target_idx = max(0, idx - 1)
            self._refresh_targets_display()

    def _on_clear_targets(self):
        if not self._targets_cache:
            return
        if messagebox.askyesno("Confirm", "Remove all registered target faces?"):
            self._get_engine().clear_targets()
            self._selected_target_idx = 0
            self._refresh_targets_display()

    def _on_threshold_change(self, val):
        self._threshold = float(val)
        self._config(self._thresh_lbl, text=f"Sensitivity: {int(self._threshold*100)}%")
        self._config(
            self._sim_percent_lbl,
            text=f"Similarity: {self._last_similarity:.1%}  (Threshold: {int(self._threshold*100)}%)",
        )
        if self._engine:
            self._engine.match_threshold = self._threshold
            self._engine.state.match_threshold = self._threshold

    def _on_clear_history(self):
        if self._engine:
            self._engine.state.history.clear()
        self._last_history_sig = None
        self._sync_history([])

    def _on_open_snapshots(self):
        os.makedirs(SNAPSHOTS_DIR, exist_ok=True)
        if sys.platform == "win32":
            os.startfile(SNAPSHOTS_DIR)
        elif sys.platform == "darwin":
            os.system(f"open '{SNAPSHOTS_DIR}'")
        else:
            os.system(f"xdg-open '{SNAPSHOTS_DIR}'")

    # ══════════════════════════════════════════════════════════════
    #  Periodic Refresh Loop (~30 FPS)
    # ══════════════════════════════════════════════════════════════
    def _update_frame(self):
        try:
            if not self.winfo_exists():
                return
        except Exception:
            return

        if self._engine and self._engine.state.is_running:
            frame = self._engine.grab_frame()
            if frame is not None:
                self._display_frame(frame)
            self._sync_state(self._engine.state)
        elif self._engine and self._video_completion_pending:
            status = self._engine.state.status_message
            if status == "Video processing failed":
                self._video_completion_pending = False
                self._set_stream_running(False, error=status)
            elif status == "Video complete":
                self._video_completion_pending = False
                self._set_stream_running(False)
                frame = self._engine.grab_frame()
                if frame is not None:
                    self._display_frame(frame)
                self._sync_state(self._engine.state)
                self._config(self._status_badge, text="VIDEO COMPLETE", text_color=COLOR_SUCCESS)

        try:
            self.after(33, self._update_frame)
        except Exception:
            pass

    def _display_frame(self, frame: cv2.Mat):
        try:
            if not self.winfo_exists():
                return
            lbl_w = self._video_label.winfo_width()
            lbl_h = self._video_label.winfo_height()
            if lbl_w < 20 or lbl_h < 20:
                return

            h, w = frame.shape[:2]
            scale = min(lbl_w / w, lbl_h / h)
            new_w, new_h = max(1, int(w * scale)), max(1, int(h * scale))

            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            img = Image.fromarray(rgb).resize((new_w, new_h), Image.BILINEAR)
            self._photo_image = ImageTk.PhotoImage(img)
            self._config(self._video_label, image=self._photo_image, text="")
        except Exception as exc:
            logger.debug("Frame render error: %s", exc)

    def _sync_state(self, state: EngineState):
        # FPS
        self._config(self._fps_label, text=f"FPS: {state.fps:.1f}")

        # Detection pill
        faces_n = state.current_faces_count
        if faces_n == 0:
            self._config(self._detect_pill, text="  NO FACE  ", text_color=COLOR_TEXT_SECONDARY, fg_color="#1c2436")
        elif faces_n == 1:
            self._config(self._detect_pill, text="  1 FACE IN VIEW  ", text_color=COLOR_ACCENT, fg_color="#132a3d")
        else:
            self._config(self._detect_pill, text=f"  {faces_n} FACES IN VIEW  ", text_color=COLOR_ACCENT, fg_color="#132a3d")

        # Best Match display
        best = state.best_match
        if best and best.similarity > 0.05:
            sim = best.similarity
            self._last_similarity = sim
            self._set_progress(self._sim_bar, sim)
            self._config(self._sim_percent_lbl, text=f"Similarity: {sim:.1%}  (Threshold: {int(self._threshold*100)}%)")

            if best.is_match:
                if best.is_confirmed:
                    self._config(self._match_name_lbl, text=f"MATCH: {best.target_name.upper()}", text_color=COLOR_SUCCESS)
                    self._config(self._match_sub_lbl, text="● IDENTITY CONFIRMED", text_color=COLOR_SUCCESS)
                    self._config(self._match_card, border_color=COLOR_SUCCESS)
                else:
                    self._config(self._match_name_lbl, text=f"LOCKING: {best.target_name.upper()}", text_color=COLOR_ACCENT)
                    self._config(self._match_sub_lbl, text="◌ STABILIZING LOCK…", text_color=COLOR_ACCENT)
                    self._config(self._match_card, border_color=COLOR_ACCENT)
                self._set_progress_color(self._sim_bar, COLOR_SUCCESS)
            elif sim >= 0.50:
                self._config(self._match_name_lbl, text=f"SCANNING: {sim:.0%}", text_color=COLOR_WARNING)
                self._config(self._match_sub_lbl, text="◌ BELOW MATCH THRESHOLD", text_color=COLOR_WARNING)
                self._config(self._match_card, border_color=COLOR_BORDER)
                self._set_progress_color(self._sim_bar, COLOR_WARNING)
            else:
                self._config(self._match_name_lbl, text="UNKNOWN PERSON", text_color=COLOR_DANGER)
                self._config(self._match_sub_lbl, text="✕ NO DATABASE MATCH", text_color=COLOR_DANGER)
                self._config(self._match_card, border_color=COLOR_BORDER)
                self._set_progress_color(self._sim_bar, COLOR_DANGER)
        else:
            self._last_similarity = 0.0
            if faces_n > 0:
                self._config(self._match_name_lbl, text="UNKNOWN PERSON" if self._targets_cache else "NO TARGETS", text_color=COLOR_TEXT_SECONDARY)
                self._config(self._match_sub_lbl, text="Register a target to match" if not self._targets_cache else "✕ NO DATABASE MATCH", text_color=COLOR_TEXT_SECONDARY)
            else:
                self._config(self._match_name_lbl, text="NO FACE IN VIEW", text_color=COLOR_TEXT_SECONDARY)
                self._config(self._match_sub_lbl, text="Scanning optical feed…", text_color=COLOR_TEXT_SECONDARY)
            self._config(self._match_card, border_color=COLOR_BORDER)
            self._set_progress(self._sim_bar, 0.0)
            self._config(self._sim_percent_lbl, text=f"Similarity: 0.0%  (Threshold: {int(self._threshold*100)}%)")
            self._set_progress_color(self._sim_bar, COLOR_ACCENT)

        # History log sync (only redraws when changed)
        self._sync_history(state.history)

    def _sync_history(self, history):
        sig = (len(history), history[-1].timestamp if history else 0.0)
        if sig == self._last_history_sig:
            return
        self._last_history_sig = sig

        try:
            self._history_text.configure(state="normal")
            self._history_text.delete("1.0", "end")
            if not history:
                self._history_text.insert("end", "No match events recorded yet.\nStart stream to begin monitoring.")
            else:
                for item in reversed(history[-25:]):
                    t_str = time.strftime("%H:%M:%S", time.localtime(item.timestamp))
                    snap_tag = " 📷" if item.snapshot_path else ""
                    line = f"[{t_str}] Locked: {item.target_name} ({item.similarity:.0%}){snap_tag}\n"
                    self._history_text.insert("end", line)
            self._history_text.configure(state="disabled")
        except Exception:
            pass

    def _refresh_targets_display(self):
        targets = self._get_engine().database.targets
        self._targets_cache = targets
        count = len(targets)

        if count > 0:
            self._selected_target_idx = max(0, min(self._selected_target_idx, count - 1))
            selected = targets[self._selected_target_idx]
            self._config(
                self._targets_count_lbl,
                text=f"{selected.name}  ({self._selected_target_idx + 1}/{count})",
                text_color=COLOR_TEXT_PRIMARY,
            )
            thumb_bgr = selected.thumbnail
            thumb_rgb = cv2.cvtColor(thumb_bgr, cv2.COLOR_BGR2RGB)
            img = Image.fromarray(thumb_rgb).resize((74, 74), Image.BILINEAR)
            self._target_thumb_image = ImageTk.PhotoImage(img)
            self._config(self._target_thumb_lbl, image=self._target_thumb_image, text="")

            nav_state = "normal" if count > 1 else "disabled"
            self._config(self._prev_target_btn, state=nav_state)
            self._config(self._next_target_btn, state=nav_state)
            self._config(self._remove_target_btn, state="normal")
            self._config(self._clear_targets_btn, state="normal")
        else:
            self._selected_target_idx = 0
            self._target_thumb_image = None
            self._config(self._targets_count_lbl, text="Enrolled Targets: 0", text_color=COLOR_TEXT_SECONDARY)
            self._config(self._target_thumb_lbl, image="", text="No Target\nImage")
            self._config(self._prev_target_btn, state="disabled")
            self._config(self._next_target_btn, state="disabled")
            self._config(self._remove_target_btn, state="disabled")
            self._config(self._clear_targets_btn, state="disabled")

    def _set_stream_running(self, running: bool, error: str | None = None):
        if running:
            self._config(self._status_badge, text="● ONLINE", text_color=COLOR_SUCCESS)
            self._config(self._start_btn, state="disabled")
            self._config(self._stop_btn, state="normal")
            self._config(self._cam_entry, state="disabled")
            self._config(self._browse_cam_btn, state="disabled")
            self._config(self._analysis_checkbox, state="disabled")
            self._config(self._snap_frame_btn, state="normal")
        else:
            msg = f"● ERROR: {error[:25]}" if error else "● OFFLINE"
            color = "#ff4444" if error else COLOR_TEXT_SECONDARY
            self._last_similarity = 0.0
            self._photo_image = None
            self._config(self._status_badge, text=msg, text_color=color)
            self._config(self._fps_label, text="FPS: --")
            self._config(self._detect_pill, text="  NO FACE  ", text_color=COLOR_TEXT_SECONDARY, fg_color="#1c2436")
            self._config(self._match_name_lbl, text="NO MATCH", text_color=COLOR_TEXT_SECONDARY)
            self._config(self._match_sub_lbl, text="Awaiting camera stream", text_color=COLOR_TEXT_SECONDARY)
            self._config(self._match_card, border_color=COLOR_BORDER)
            self._set_progress(self._sim_bar, 0.0)
            self._set_progress_color(self._sim_bar, COLOR_ACCENT)
            self._config(self._sim_percent_lbl, text=f"Similarity: 0.0%  (Threshold: {int(self._threshold*100)}%)")
            self._config(self._start_btn, state="normal")
            self._config(self._stop_btn, state="disabled")
            self._config(self._cam_entry, state="normal")
            self._config(self._browse_cam_btn, state="normal")
            self._config(self._analysis_checkbox, state="normal")
            self._config(self._snap_frame_btn, state="disabled")
            self._config(self._video_label, image="", text="Camera Offline\nClick 'Start Stream' to activate")

    def _on_close(self):
        if self._engine:
            self._engine.stop()
        self.destroy()

    # ══════════════════════════════════════════════════════════════
    #  GUI Widget Abstraction Wrappers (CustomTkinter / Tkinter)
    # ══════════════════════════════════════════════════════════════
    def _parent_bg(self, widget) -> str:
        try:
            bg = widget.cget("bg")
            if bg:
                return bg
        except Exception:
            pass
        return COLOR_BG_DARK

    def _config(self, widget, **kwargs):
        """Cross-compatible widget configure for CustomTkinter and standard Tkinter."""
        if widget is None:
            return
        if HAS_CUSTOMTKINTER:
            widget.configure(**kwargs)
        else:
            mapped = {}
            for k, v in kwargs.items():
                if k == "text_color":
                    mapped["fg"] = v
                elif k == "fg_color":
                    mapped["bg"] = self._parent_bg(widget.master) if v == "transparent" else v
                elif k == "border_color":
                    mapped["highlightbackground"] = v
                elif k in ("progress_color", "corner_radius", "border_width", "hover_color"):
                    continue
                else:
                    mapped[k] = v
            try:
                widget.configure(**mapped)
            except Exception:
                pass

    def _create_frame(self, parent, **kwargs):
        if HAS_CUSTOMTKINTER:
            return ctk.CTkFrame(parent, **kwargs)
        kw = {"bd": 0}
        bg = kwargs.get("fg_color")
        kw["bg"] = self._parent_bg(parent) if (not bg or bg == "transparent") else bg
        if "height" in kwargs:
            kw["height"] = kwargs["height"]
        if "width" in kwargs:
            kw["width"] = kwargs["width"]
        if kwargs.get("border_width"):
            kw["highlightthickness"] = kwargs["border_width"]
            kw["highlightbackground"] = kwargs.get("border_color", COLOR_BORDER)
        return ctk.Frame(parent, **kw)

    def _create_label(self, parent, text="", font=None, text_color=None, fg_color=None, corner_radius=0, **kwargs):
        if HAS_CUSTOMTKINTER:
            kws = {"text": text}
            if font: kws["font"] = ctk.CTkFont(*font) if isinstance(font, tuple) else font
            if text_color: kws["text_color"] = text_color
            if fg_color: kws["fg_color"] = fg_color
            if corner_radius: kws["corner_radius"] = corner_radius
            kws.update(kwargs)
            return ctk.CTkLabel(parent, **kws)
        kw = {"text": text}
        if font: kw["font"] = font
        kw["fg"] = text_color if text_color else COLOR_TEXT_PRIMARY
        kw["bg"] = self._parent_bg(parent) if (not fg_color or fg_color == "transparent") else fg_color
        for k in ("wraplength", "justify", "anchor"):
            if k in kwargs: kw[k] = kwargs[k]
        return ctk.Label(parent, **kw)

    def _create_button(self, parent, text="", command=None, fg_color=None, hover_color=None, text_color=None, font=None, **kwargs):
        if HAS_CUSTOMTKINTER:
            kws = {"text": text, "command": command}
            if fg_color: kws["fg_color"] = fg_color
            if hover_color: kws["hover_color"] = hover_color
            if text_color: kws["text_color"] = text_color
            if font: kws["font"] = ctk.CTkFont(*font) if isinstance(font, tuple) else font
            kws.update(kwargs)
            return ctk.CTkButton(parent, **kws)
        base_bg = fg_color if (fg_color and fg_color != "transparent") else COLOR_BG_CARD_LIGHT
        base_fg = text_color if text_color else COLOR_TEXT_PRIMARY
        hover_bg = hover_color if hover_color else base_bg
        kw = {
            "text": text,
            "command": command,
            "bg": base_bg,
            "fg": base_fg,
            "activebackground": hover_bg,
            "activeforeground": base_fg,
            "disabledforeground": "#667788",
            "relief": "flat",
            "bd": 0,
            "cursor": "hand2",
            "padx": 8,
            "pady": 4,
        }
        if font: kw["font"] = font
        if "state" in kwargs: kw["state"] = kwargs["state"]
        btn = ctk.Button(parent, **kw)
        btn.bind("<Enter>", lambda _e, b=btn, hb=hover_bg: b.configure(bg=hb) if str(b["state"]) != "disabled" else None)
        btn.bind("<Leave>", lambda _e, b=btn, bb=base_bg: b.configure(bg=bb))
        return btn

    def _create_entry(self, parent, placeholder_text="", **kwargs):
        if HAS_CUSTOMTKINTER:
            return ctk.CTkEntry(parent, placeholder_text=placeholder_text, fg_color=COLOR_BG_CARD_LIGHT, border_color=COLOR_BORDER, **kwargs)
        e = ctk.Entry(
            parent,
            bg=COLOR_BG_CARD_LIGHT,
            fg=COLOR_TEXT_PRIMARY,
            insertbackground=COLOR_TEXT_PRIMARY,
            disabledbackground="#111622",
            disabledforeground=COLOR_TEXT_SECONDARY,
            relief="flat",
            bd=4,
            highlightthickness=1,
            highlightbackground=COLOR_BORDER,
            highlightcolor=COLOR_ACCENT,
        )
        e._placeholder_text = placeholder_text
        e._placeholder_active = False
        if placeholder_text:
            e.insert(0, placeholder_text)
            e.configure(fg=COLOR_TEXT_SECONDARY)
            e._placeholder_active = True

            def _on_focus_in(_ev, entry=e):
                if getattr(entry, "_placeholder_active", False):
                    entry.delete(0, "end")
                    entry.configure(fg=COLOR_TEXT_PRIMARY)
                    entry._placeholder_active = False

            def _on_focus_out(_ev, entry=e):
                if not entry.get():
                    entry.insert(0, entry._placeholder_text)
                    entry.configure(fg=COLOR_TEXT_SECONDARY)
                    entry._placeholder_active = True

            e.bind("<FocusIn>", _on_focus_in)
            e.bind("<FocusOut>", _on_focus_out)
        return e

    def _get_entry_text(self, entry) -> str:
        if not HAS_CUSTOMTKINTER and getattr(entry, "_placeholder_active", False):
            return ""
        return entry.get().strip()

    def _clear_entry(self, entry):
        entry.delete(0, "end")
        if not HAS_CUSTOMTKINTER:
            placeholder = getattr(entry, "_placeholder_text", "")
            if placeholder and self.focus_get() != entry:
                entry.insert(0, placeholder)
                entry.configure(fg=COLOR_TEXT_SECONDARY)
                entry._placeholder_active = True
            else:
                entry.configure(fg=COLOR_TEXT_PRIMARY)
                entry._placeholder_active = False

    def _create_progressbar(self, parent, **kwargs):
        if HAS_CUSTOMTKINTER:
            return ctk.CTkProgressBar(parent, **kwargs)
        canvas = ctk.Canvas(
            parent,
            height=kwargs.get("height", 10),
            bg=kwargs.get("fg_color", "#182236"),
            highlightthickness=0,
            bd=0,
        )
        canvas._pb_val = 0.0
        canvas._pb_color = kwargs.get("progress_color", COLOR_ACCENT)
        canvas.bind("<Configure>", lambda _e, c=canvas: self._redraw_tk_progressbar(c))
        return canvas

    def _redraw_tk_progressbar(self, pb):
        try:
            pb.delete("bar")
            w = pb.winfo_width()
            h = pb.winfo_height()
            if w > 1 and h > 1:
                fill_w = int(w * max(0.0, min(1.0, getattr(pb, "_pb_val", 0.0))))
                if fill_w > 0:
                    pb.create_rectangle(0, 0, fill_w, h, fill=getattr(pb, "_pb_color", COLOR_ACCENT), width=0, tags="bar")
        except Exception:
            pass

    def _set_progress(self, pb, val: float):
        if HAS_CUSTOMTKINTER:
            pb.set(val)
        else:
            pb._pb_val = max(0.0, min(1.0, float(val)))
            self._redraw_tk_progressbar(pb)

    def _set_progress_color(self, pb, color: str):
        if HAS_CUSTOMTKINTER:
            try:
                pb.configure(progress_color=color)
            except Exception:
                pass
        else:
            pb._pb_color = color
            self._redraw_tk_progressbar(pb)

    def _create_slider(self, parent, from_, to, number_of_steps=100, command=None, **kwargs):
        if HAS_CUSTOMTKINTER:
            return ctk.CTkSlider(parent, from_=from_, to=to, number_of_steps=number_of_steps, command=command, progress_color=COLOR_ACCENT, **kwargs)
        res = (to - from_) / max(1, number_of_steps)
        return ctk.Scale(
            parent,
            from_=from_,
            to=to,
            resolution=res,
            orient="horizontal",
            command=command,
            bg=self._parent_bg(parent),
            fg=COLOR_TEXT_PRIMARY,
            troughcolor="#182236",
            activebackground=COLOR_ACCENT,
            highlightthickness=0,
            bd=0,
            sliderrelief="flat",
            showvalue=False,
            width=12,
        )

    def _set_slider(self, slider, val: float):
        try:
            slider.set(val)
        except Exception:
            pass

    def _create_textbox(self, parent, **kwargs):
        if HAS_CUSTOMTKINTER:
            return ctk.CTkTextbox(parent, fg_color="#0a0e17", text_color=COLOR_TEXT_PRIMARY, font=ctk.CTkFont(family="Consolas", size=11), wrap="word", state="disabled", **kwargs)
        tb = ctk.Text(
            parent,
            bg="#0a0e17",
            fg=COLOR_TEXT_PRIMARY,
            font=("Consolas", 10),
            wrap="word",
            state="disabled",
            relief="flat",
            bd=0,
            padx=8,
            pady=6,
            highlightthickness=1,
            highlightbackground=COLOR_BORDER,
            selectbackground=COLOR_ACCENT,
            selectforeground="#000000",
        )
        return tb


def main():
    app = SudarshanaApp()
    app.mainloop()


if __name__ == "__main__":
    main()
