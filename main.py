import base64
import json
import math
import os
import re
import struct
import subprocess
import sys
import tempfile
import threading
import tkinter as tk
from tkinter import filedialog, messagebox
import customtkinter as ctk
import numpy as np
import sounddevice as sd

# Configuration
APP_NAME = "Trimmea v1.1"
DEFAULT_SAMPLE_RATE = 44100
PLAYBACK_CHANNELS = 2
BLOCK_SIZE = 2048

# Maximum measured True Peak for additional linear gain (-1 dBTP).
VOLUME_CEILING_DBTP = -1.0
if getattr(sys, "frozen", False):
    RESOURCE_DIR = sys._MEIPASS
    APP_DIR = os.path.dirname(sys.executable)
else:
    RESOURCE_DIR = os.path.dirname(os.path.abspath(__file__))
    APP_DIR = RESOURCE_DIR
FFMPEG = os.path.join(APP_DIR, "ffmpeg.exe")
FFPROBE = os.path.join(APP_DIR, "ffprobe.exe")
ICON = os.path.join(RESOURCE_DIR, "assets", "logo.ico")
SUPPORTED_EXTENSIONS = {".mp3", ".wav", ".m4a", ".ogg", ".opus", ".flac", ".aiff"}

class AudioEditor:

    def __init__(self, root):
        self.root = root
        self.root.title(APP_NAME)
        self.root.geometry("650x570")
        self.root.minsize(400, 570)
        self.root.maxsize(650, 570)
        if os.path.isfile(ICON):
            self.root.iconbitmap(ICON)
        self.audio = None
        self.source_path = None
        self.source_probe = None
        self.source_audio_info = None
        self.source_format_info = None
        self.cover_stream_index = None
        self.sample_rate = DEFAULT_SAMPLE_RATE
        self.channels = 2
        self.duration = 0.0
        self.position = 0.0
        self.playing = False
        self.position_entry_focused = False
        self.file_dialog_active = False
        self._go_focusout_after_id = None
        self._focus_before_escape_index = None
        self.playback_frame = 0
        self.stream = None
        self.lock = threading.Lock()
        self.create_interface()
        self.install_keyboard_shortcuts()
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.root.after(50, self.update_playback)

    # Interface

    def create_interface(self):
        main = ctk.CTkFrame(self.root, fg_color="transparent")
        main.pack(fill="both", expand=True, padx=20, pady=15)
        self.open_button = ctk.CTkButton(
            main, text="Open Audio", height=38, command=self.open_audio
        )
        self.open_button.pack(fill="x", pady=(0, 12))
        self.filename = ctk.CTkLabel(
            main, text="No audio loaded", font=ctk.CTkFont(size=14)
        )
        self.filename.pack(pady=5)

        # Timeline
        ctk.CTkLabel(main, text="Timeline").pack(anchor="w", pady=(15, 0))
        self.timeline = ctk.CTkSlider(main, from_=0, to=1, command=self.seek)
        self.timeline.set(0)
        self.timeline.pack(fill="x", pady=8)
        position_frame = ctk.CTkFrame(main, fg_color="transparent")
        position_frame.pack(fill="x")
        self.time_label = ctk.CTkLabel(position_frame, text="00:00:00 / 00:00:00")
        self.time_label.pack(side="left")
        self.position_entry = ctk.CTkEntry(
            position_frame, width=100, placeholder_text="00:00:00"
        )
        self.position_entry.pack(side="right", padx=5)
        self.position_entry.insert(0, "00:00:00")
        self.position_entry.bind("<FocusIn>", self.on_position_focus_in)
        self.position_entry.bind("<FocusOut>", self.on_position_focus_out)
        self.position_entry.bind("<Return>", self.on_position_return)
        self.go_button = ctk.CTkButton(
            position_frame, text="Go", width=55, command=self.go_to_position
        )
        self.go_button.pack(side="right")

        # Playback controls
        controls = ctk.CTkFrame(main, fg_color="transparent")
        controls.pack(pady=15)
        ctk.CTkButton(controls, text="Play", width=90, command=self.play).pack(
            side="left", padx=5
        )
        ctk.CTkButton(controls, text="Pause", width=90, command=self.pause).pack(
            side="left", padx=5
        )
        ctk.CTkButton(controls, text="Stop", width=90, command=self.stop).pack(
            side="left", padx=5
        )

        # Editing settings
        settings = ctk.CTkFrame(main)
        settings.pack(fill="x", pady=5)
        self.trim_start = self.add_setting(settings, "Trim start", "00:00:00")
        self.trim_end = self.add_setting(settings, "Trim end", "00:00:00")
        self.fade_in = self.add_setting(settings, "Fade In", "00:00:00")
        self.fade_out = self.add_setting(settings, "Fade Out", "00:00:00")
        self.volume = self.add_volume_setting(settings, "Volume (%)", "100")

        # Export
        self.export_button = ctk.CTkButton(
            main, text="Export Audio", height=38, command=self.export_audio
        )
        self.export_button.pack(fill="x", pady=(15, 5))

        # Footer
        footer = ctk.CTkFrame(main, fg_color="transparent")
        footer.pack(fill="x", pady=(8, 0))
        self.dependency_status = ctk.CTkLabel(
            footer,
            text="",
            font=ctk.CTkFont(size=11),
            text_color="#C62828",
            anchor="w",
        )
        self.dependency_status.pack(side="left", anchor="w")
        ctk.CTkLabel(
            footer,
            text="Desarrollado por Guillermo Yacob",
            font=ctk.CTkFont(size=11),
            text_color="gray",
        ).pack(side="right", anchor="e")

        # Keyboard navigation order
        self.tab_order = [
            self.open_button,
            self.position_entry,
            self.trim_start,
            self.trim_end,
            self.fade_in,
            self.fade_out,
            self.volume,
            self.calculate_volume_button,
            self.export_button,
        ]

        # Keyboard-accessible buttons
        self.keyboard_button_styles = {}
        self.prepare_keyboard_button(self.open_button)
        self.prepare_keyboard_button(self.calculate_volume_button)
        self.prepare_keyboard_button(self.export_button)
        self.keyboard_input_styles = {}
        for widget in self.tab_order:
            if isinstance(widget, ctk.CTkEntry):
                self.prepare_keyboard_input(widget)
        self.update_dependency_status()

    def center_window(self):
        """Center the main window when the available screen space permits it."""
        self.root.update_idletasks()
        width = self.root.winfo_width()
        height = self.root.winfo_height()
        screen_width = self.root.winfo_screenwidth()
        screen_height = self.root.winfo_screenheight()
        x = max(0, (screen_width - width) // 2)
        y = max(0, (screen_height - height) // 2)
        self.root.geometry(f"{width}x{height}+{x}+{y}")

    # Keyboard shortcuts

    def install_keyboard_shortcuts(self):
        """Install high-priority shortcuts plus a global fallback."""
        self.shortcut_tag = "TrimmeaKeyboardShortcuts"
        self.root.bind_class(self.shortcut_tag, "<KeyPress-space>", self.on_spacebar)
        self.root.bind_class(self.shortcut_tag, "<KeyPress-Down>", self.on_arrow_down)
        self.root.bind_class(self.shortcut_tag, "<KeyPress-Left>", self.on_arrow_left)
        self.root.bind_class(self.shortcut_tag, "<KeyPress-Right>", self.on_arrow_right)
        self.root.bind_class(self.shortcut_tag, "<KeyPress-Escape>", self.on_escape)
        self.root.bind_class(self.shortcut_tag, "<KeyPress-Tab>", self.on_tab_key)
        self.root.bind_class(
            self.shortcut_tag, "<KeyPress-ISO_Left_Tab>", self.on_shift_tab_key
        )
        self.root.bind_class(self.shortcut_tag, "<Shift-Tab>", self.on_shift_tab_key)

        # Global playback shortcuts.
        self.root.bind_all("<KeyPress-space>", self.on_spacebar, add="+")
        self.root.bind_all("<KeyPress-Down>", self.on_arrow_down, add="+")
        self.root.bind_all("<KeyPress-Left>", self.on_arrow_left, add="+")
        self.root.bind_all("<KeyPress-Right>", self.on_arrow_right, add="+")
        self.root.bind_all("<KeyPress-Escape>", self.on_escape, add="+")

        def add_tag(widget):
            try:
                tags = widget.bindtags()
                if self.shortcut_tag not in tags:
                    widget.bindtags((self.shortcut_tag,) + tags)
            except tk.TclError:
                pass
            for child in widget.winfo_children():
                add_tag(child)
        add_tag(self.root)

    # Keyboard navigation

    def prepare_keyboard_button(self, button):
        self.keyboard_button_styles[button] = (
            button.cget("border_width"),
            button.cget("border_color"),
        )
        button.bind(
            "<FocusIn>", lambda event, target=button: self.show_button_focus(target)
        )
        button.bind(
            "<FocusOut>", lambda event, target=button: self.restore_button_focus(target)
        )
        button.bind(
            "<Return>",
            lambda event, target=button: self.activate_keyboard_button(target),
        )
        button.bind(
            "<KP_Enter>",
            lambda event, target=button: self.activate_keyboard_button(target),
        )

    # Keyboard input focus indicator

    def prepare_keyboard_input(self, entry):
        self.keyboard_input_styles[entry] = (
            entry.cget("border_width"),
            entry.cget("border_color"),
        )
        entry.bind(
            "<FocusIn>",
            lambda event, target=entry: self.show_input_focus(target),
            add="+",
        )
        entry.bind(
            "<FocusOut>",
            lambda event, target=entry: self.restore_input_focus(target),
            add="+",
        )

    def show_input_focus(self, entry):
        entry.configure(
            border_width=3,
            border_color="#5B86B5",
        )

    def restore_input_focus(self, entry):
        width, color = self.keyboard_input_styles[entry]
        entry.configure(
            border_width=width,
            border_color=color,
        )

    def show_button_focus(self, button):
        button.configure(
            border_width=3,
            border_color="#B6D9FF",
        )

    def restore_button_focus(self, button):
        width, color = self.keyboard_button_styles[button]
        button.configure(
            border_width=width,
            border_color=color,
        )

    def activate_keyboard_button(self, button):
        if self.file_dialog_active:
            return "break"
        button.invoke()
        return "break"

    def widget_is_inside(self, widget, parent):
        while widget is not None:
            if widget == parent:
                return True
            widget = getattr(widget, "master", None)
        return False

    def current_tab_focus_index(self):
        focused = self.root.focus_get()
        for index, widget in enumerate(self.tab_order):
            if self.widget_is_inside(focused, widget):
                return index
        return None

    def move_tab_focus(self, direction):
        if self.file_dialog_active:
            return None

        focused = self.root.focus_get()
        if focused is not None:
            try:
                if focused.winfo_toplevel() != self.root:
                    return None
            except tk.TclError:
                return None

        current_index = self.current_tab_focus_index()

        # After Escape, the first Tab restores the exact control that had
        # focus, rather than advancing to the following control.
        if current_index is None and self._focus_before_escape_index is not None:
            next_index = self._focus_before_escape_index
        elif current_index is None:
            next_index = 0 if direction > 0 else len(self.tab_order) - 1
        else:
            next_index = (current_index + direction) % len(self.tab_order)

        self._focus_before_escape_index = None
        target = self.tab_order[next_index]
        target.focus_set()

        # When Tab selects an input, select its entire current value so the
        # user can immediately replace it by typing.
        if isinstance(target, ctk.CTkEntry):
            self.root.after_idle(self.select_input_text, target)

        return "break"

    @staticmethod
    def select_input_text(entry):
        try:
            entry.select_range(0, "end")
            entry.icursor("end")
        except (AttributeError, tk.TclError):
            pass

    def on_tab_key(self, event=None):
        direction = -1 if event and (event.state & 0x0001) else 1
        return self.move_tab_focus(direction)

    def on_shift_tab_key(self, event=None):
        return self.move_tab_focus(-1)

    def text_input_has_focus(self):
        """Return True when focus is inside a text/numeric input widget."""
        widget = self.root.focus_get()
        while widget is not None:
            widget_class = str(widget.winfo_class()).lower()
            if any(
                name in widget_class
                for name in ("entry", "text", "spinbox", "combobox")
            ):
                return True

            # CustomTkinter entries are wrapper widgets. Walking up the widget

            # hierarchy also catches focus on their internal Tk entry control.
            if isinstance(widget, ctk.CTkEntry):
                return True
            widget = getattr(widget, "master", None)
        return False

    def shortcuts_blocked(self):
        return self.file_dialog_active or self.text_input_has_focus()

    def on_spacebar(self, _event=None):
        if self.shortcuts_blocked():
            return None
        if self.audio is not None:
            if self.playing:
                self.pause()
            else:
                self.play()
        return "break"

    def on_arrow_down(self, _event=None):
        if self.shortcuts_blocked():
            return None
        if self.audio is not None:
            self.go_to_position()
        return "break"

    def on_arrow_left(self, _event=None):
        if self.shortcuts_blocked():
            return None
        self.seek_relative(-10)
        return "break"

    def on_arrow_right(self, _event=None):
        if self.shortcuts_blocked():
            return None
        self.seek_relative(10)
        return "break"

    def on_escape(self, _event=None):
        if self.file_dialog_active or not self.text_input_has_focus():
            return None
        self._focus_before_escape_index = self.current_tab_focus_index()
        self.root.focus_set()
        return "break"

    def add_setting(self, parent, label, default, is_time=True):
        frame = ctk.CTkFrame(parent, fg_color="transparent")
        frame.pack(fill="x", padx=12, pady=5)
        ctk.CTkLabel(frame, text=label, width=130, anchor="w").pack(side="left")
        entry = ctk.CTkEntry(frame, width=130, height=30)
        if is_time:
            entry.bind(
                "<FocusOut>",
                lambda event, field=entry: self.normalize_time_entry(field),
            )
            entry.bind(
                "<Return>",
                lambda event, field=entry: self.normalize_time_entry(field),
            )
        entry.insert(0, default)
        entry.pack(side="right")
        return entry

    def add_volume_setting(self, parent, label, default):
        """Create the volume row with its maximum-safe-volume calculator."""
        frame = ctk.CTkFrame(parent, fg_color="transparent")
        frame.pack(fill="x", padx=12, pady=5)
        ctk.CTkLabel(frame, text=label, width=130, anchor="w").pack(side="left")

        self.calculate_volume_button = ctk.CTkButton(
            frame,
            text="Calculate max",
            width=112,
            height=30,
            command=self.calculate_max_volume,
        )
        self.calculate_volume_button.pack(side="right")

        entry = ctk.CTkEntry(frame, width=130, height=30)
        entry.insert(0, default)
        entry.pack(side="right", padx=(0, 8))
        return entry

    # Time handling
    @staticmethod

    def format_time(seconds):
        seconds = max(0, int(seconds))
        hours = seconds // 3600
        minutes = (seconds % 3600) // 60
        seconds = seconds % 60
        return f"{hours:02d}:{minutes:02d}:{seconds:02d}"
    @staticmethod

    def parse_time(value):
        value = value.strip().replace(".", ":")
        if not value:
            raise ValueError("The field is empty.")
        parts = value.split(":")
        if not 1 <= len(parts) <= 3:
            raise ValueError("Invalid time format.")

        # Leading empty components are accepted (for example, :30).
        while parts and parts[0] == "":
            parts.pop(0)

        # A trailing separator means the final component is zero (for example,

        # 1: becomes 00:01:00).
        if len(parts) > 1 and parts[-1] == "":
            parts[-1] = "0"
        if not parts or any(part == "" for part in parts):
            raise ValueError("Invalid time format.")
        if not all(part.isdigit() for part in parts):
            raise ValueError("Invalid time format.")
        parts = [int(part) for part in parts]

        # Interpret a single number as total seconds. With two or three

        # components, calculate total seconds and let formatting normalize

        # oversized minute/second values (for example, 1:90 -> 00:02:30).
        if len(parts) == 1:
            return parts[0]
        if len(parts) == 2:
            return parts[0] * 60 + parts[1]
        return parts[0] * 3600 + parts[1] * 60 + parts[2]

    def normalize_time_entry(self, entry):
        value = entry.get().strip()
        if not value:
            seconds = 0
        else:
            try:
                seconds = self.parse_time(value)
            except ValueError:
                return
        entry.delete(0, "end")
        entry.insert(0, self.format_time(seconds))

    def get_time_value(self, entry, field_name):
        try:
            return self.parse_time(entry.get())
        except ValueError as error:
            raise ValueError(f"{field_name}: {error}") from error

    def on_position_focus_in(self, _event=None):
        self.position_entry_focused = True

    def on_position_focus_out(self, _event=None):

        # Defer the commit until focus has actually moved. This lets the Go

        # button handle its own click without showing the same error twice.
        self.position_entry_focused = False
        if self._go_focusout_after_id is not None:
            try:
                self.root.after_cancel(self._go_focusout_after_id)
            except tk.TclError:
                pass
        self._go_focusout_after_id = self.root.after_idle(
            self.commit_go_after_focus_out
        )

    def widget_is_inside(self, widget, parent):
        while widget is not None:
            if widget == parent:
                return True
            widget = getattr(widget, "master", None)
        return False

    def commit_go_after_focus_out(self):
        self._go_focusout_after_id = None

        # Clicking Go invokes the button command directly. Do not also run the

        # FocusOut commit for that same click.
        focused_widget = self.root.focus_get()
        if self.widget_is_inside(focused_widget, self.go_button):
            return
        if self.audio is not None:
            self.go_to_position()
        else:
            self.normalize_time_entry(self.position_entry)

    def on_position_return(self, _event=None):
        self.go_to_position()
        return "break"

    # Media information
    @staticmethod

    def safe_int(value, default=0):
        try:
            return int(value)
        except (TypeError, ValueError):
            return default

    def probe_media(self, path):
        if not os.path.isfile(FFPROBE):
            raise FileNotFoundError(
                "ffprobe.exe was not found. Place it next to Trimmea.exe."
            )
        result = subprocess.run(
            [
                FFPROBE,
                "-v",
                "error",
                "-show_format",
                "-show_streams",
                "-show_entries",
                (
                    "format=duration,size,bit_rate:format_tags:"
                    "stream=index,codec_type,codec_name,profile,sample_rate,"
                    "channels,channel_layout,width,height,bits_per_sample,"
                    "bits_per_raw_sample,sample_fmt,bit_rate:"
                    "stream_disposition=attached_pic:stream_tags"
                ),
                "-of",
                "json",
                path,
            ],
            capture_output=True,
            text=True,
            creationflags=subprocess.CREATE_NO_WINDOW,
            check=True,
        )
        data = json.loads(result.stdout)
        streams = data.get("streams", [])
        audio_info = next(
            (stream for stream in streams if stream.get("codec_type") == "audio"),
            None,
        )
        if audio_info is None:
            raise ValueError("No audio stream was found in this file.")
        cover_index = None
        for stream in streams:
            if stream.get("disposition", {}).get("attached_pic") == 1:
                candidate_index = self.safe_int(stream.get("index"), -1)
                if candidate_index >= 0:
                    cover_index = candidate_index
                    break
        return data, audio_info, data.get("format", {}), cover_index
    @staticmethod

    def missing_executables():
        missing = []
        if not os.path.isfile(FFMPEG):
            missing.append("ffmpeg.exe")
        if not os.path.isfile(FFPROBE):
            missing.append("ffprobe.exe")
        return missing

    def update_dependency_status(self):
        missing = self.missing_executables()
        if missing:
            self.dependency_status.configure(text="Missing: " + ", ".join(missing))
        else:
            self.dependency_status.configure(text="")
        return missing

    def show_missing_executables(self, missing):
        if len(missing) == 2:
            message = (
                "ffmpeg.exe and ffprobe.exe were not found.\n\n"
                "Place both files next to Trimmea.exe."
            )
        elif len(missing) == 1:
            message = f"{missing[0]} was not found.\n\nPlace it next to Trimmea.exe."
        else:
            return
        messagebox.showerror("Missing executables", message)

    def open_audio(self):
        missing = self.update_dependency_status()
        if missing:
            self.show_missing_executables(missing)
            return
        self.file_dialog_active = True
        try:
            path = filedialog.askopenfilename(
                parent=self.root,
                filetypes=[
                    (
                        "Audio files",
                        "*.mp3 *.wav *.m4a *.ogg *.opus *.flac *.aiff *.aif",
                    ),
                    ("All files", "*.*"),
                ],
            )
        finally:
            self.file_dialog_active = False
        if not path:
            return
        self.stop()
        try:
            probe, audio_info, format_info, cover_index = self.probe_media(path)
            source_rate = self.safe_int(audio_info.get("sample_rate"))
            if source_rate <= 0:
                source_rate = DEFAULT_SAMPLE_RATE
            source_channels = self.safe_int(audio_info.get("channels"), 2)
            if source_channels <= 0:
                source_channels = 2

            # The editor handles mono and stereo directly. Multichannel sources

            # are downmixed to stereo because the playback interface is stereo.
            output_channels = 1 if source_channels == 1 else 2
            result = subprocess.run(
                [
                    FFMPEG,
                    "-v",
                    "error",
                    "-i",
                    path,
                    "-map",
                    "0:a:0",
                    "-vn",
                    "-f",
                    "f32le",
                    "-acodec",
                    "pcm_f32le",
                    "-ar",
                    str(source_rate),
                    "-ac",
                    str(output_channels),
                    "pipe:1",
                ],
                capture_output=True,
                creationflags=subprocess.CREATE_NO_WINDOW,
                check=True,
            )
            if not result.stdout:
                raise ValueError("The audio file is empty.")
            audio = np.frombuffer(result.stdout, dtype=np.float32)
            if audio.size % output_channels:
                raise ValueError("The decoded audio has an invalid channel layout.")
            audio = audio.reshape(-1, output_channels).copy()
            self.audio = audio
            self.source_path = path
            self.source_probe = probe
            self.source_audio_info = audio_info
            self.source_format_info = format_info
            self.cover_stream_index = cover_index
            self.sample_rate = source_rate
            self.channels = output_channels
            self.duration = len(self.audio) / self.sample_rate
            self.position = 0.0
            self.playback_frame = 0
            self.filename.configure(text=os.path.basename(path))
            self.timeline.configure(from_=0, to=max(self.duration, 1))
            self.trim_start.delete(0, "end")
            self.trim_start.insert(0, "00:00:00")
            self.trim_end.delete(0, "end")
            self.trim_end.insert(0, self.format_time(self.duration))
            self.position_entry.delete(0, "end")
            self.position_entry.insert(0, "00:00:00")
            self.update_timeline()
        except Exception as error:
            self.audio = None
            self.source_path = None
            self.source_probe = None
            self.source_audio_info = None
            self.source_format_info = None
            self.cover_stream_index = None
            self.duration = 0.0
            self.position = 0.0
            self.filename.configure(text="No audio loaded")
            messagebox.showerror("Error", str(error))

    # Audio playback

    def audio_callback(self, outdata, frames, time_info, status):
        with self.lock:
            start = self.playback_frame
            end = min(start + frames, len(self.audio))
            available = end - start
            outdata.fill(0)
            if available > 0:
                chunk = self.audio[start:end]
                if self.channels == 1:
                    outdata[:available, 0] = chunk[:, 0]
                    outdata[:available, 1] = chunk[:, 0]
                else:
                    outdata[:available, :2] = chunk[:, :2]
            self.playback_frame = end
            if end >= len(self.audio):
                raise sd.CallbackStop()

    def play(self):
        if self.audio is None or self.playing:
            return
        if self.playback_frame >= len(self.audio):
            self.playback_frame = 0
        try:
            self.stream = sd.OutputStream(
                samplerate=self.sample_rate,
                channels=PLAYBACK_CHANNELS,
                dtype="float32",
                blocksize=BLOCK_SIZE,
                latency="high",
                callback=self.audio_callback,
            )
            self.stream.start()
            self.playing = True
        except Exception as error:
            self.stream = None
            messagebox.showerror("Playback error", str(error))

    def pause(self):
        if not self.playing:
            return
        self.playing = False
        self.close_stream()
        self.position = self.playback_frame / self.sample_rate
        self.update_timeline()

    def stop(self):
        self.playing = False
        self.close_stream()
        self.playback_frame = 0
        self.position = 0.0
        self.update_timeline()

    def close_stream(self):
        if self.stream is not None:
            try:
                self.stream.stop()
                self.stream.close()
            except Exception:
                pass
            self.stream = None

    # Timeline

    def seek(self, value):
        if self.audio is None:
            return
        self.position = float(value)
        if self.playing:
            self.close_stream()
            self.playback_frame = int(self.position * self.sample_rate)
            self.playing = False
            self.play()
        else:
            self.playback_frame = int(self.position * self.sample_rate)
        self.update_time_label()

    def seek_relative(self, offset):
        if self.audio is None:
            return
        target = min(max(self.position + offset, 0.0), self.duration)
        self.timeline.set(target)
        self.seek(target)

    def go_to_position(self):
        if self._go_focusout_after_id is not None:
            try:
                self.root.after_cancel(self._go_focusout_after_id)
            except tk.TclError:
                pass
            self._go_focusout_after_id = None
        if self.audio is None:
            return
        try:
            self.normalize_time_entry(self.position_entry)
            position = self.get_time_value(self.position_entry, "Position")
            if position > self.duration:
                raise ValueError("Position: exceeds audio duration.")
            self.position_entry.delete(0, "end")
            self.position_entry.insert(0, self.format_time(position))
            self.timeline.set(position)
            self.seek(position)
        except ValueError as error:
            messagebox.showerror("Invalid time", str(error))

    def update_playback(self):
        if self.playing and self.audio is not None:
            with self.lock:
                self.position = self.playback_frame / self.sample_rate
            if self.playback_frame >= len(self.audio):
                self.playing = False
                self.close_stream()
                self.position = self.duration
            self.update_timeline()
        self.root.after(50, self.update_playback)

    def update_timeline(self):
        if self.audio is not None:
            self.timeline.set(self.position)
        self.update_time_label()

    def update_time_label(self):
        self.time_label.configure(
            text=(
                f"{self.format_time(self.position)} / {self.format_time(self.duration)}"
            )
        )

        # The Go field is an independent target value. It changes only when

        # the user edits/commits it or when a new audio file is loaded.

    # Linear volume protection
    def measure_true_peak_dbtp(self, audio):
        """Measure the audio's oversampled True Peak with FFmpeg's ebur128 filter.

        This is a measurement only: it does not alter, normalize, limit, or
        compress the audio. The ebur128 true-peak mode oversamples the signal
        and requires FFmpeg to be built with libswresample.
        """
        if audio.size == 0:
            return float("-inf")

        command = [
            FFMPEG,
            "-hide_banner",
            "-nostats",
            "-loglevel",
            "info",
            "-f",
            "f32le",
            "-ar",
            str(self.sample_rate),
            "-ac",
            str(self.channels),
            "-i",
            "pipe:0",
            "-map",
            "0:a:0",
            "-af",
            "ebur128=peak=true:framelog=quiet",
            "-f",
            "null",
            "-",
        ]

        result = subprocess.run(
            command,
            input=audio.astype(np.float32, copy=False).tobytes(),
            capture_output=True,
            creationflags=subprocess.CREATE_NO_WINDOW,
            check=False,
        )

        log = result.stderr.decode("utf-8", errors="replace")

        if result.returncode != 0:
            details = log.strip()
            raise RuntimeError(
                "FFmpeg could not measure True Peak. Make sure ffmpeg.exe "
                "includes the ebur128 filter and libswresample.\n\n"
                + (details if details else "Unknown FFmpeg measurement error.")
            )

        match = re.search(
            r"True peak:\s*Peak:\s*"
            r"([-+]?(?:\d+(?:\.\d*)?|\.\d+|inf|nan))\s*dBFS",
            log,
            re.IGNORECASE,
        )

        if not match:
            raise RuntimeError(
                "FFmpeg completed the True Peak analysis but did not return "
                "a readable True Peak value. Export was stopped to avoid "
                "applying an unverified volume increase.\n\n"
                + (log.strip() or "No FFmpeg diagnostic output was returned.")
            )

        true_peak_db = float(match.group(1))

        if math.isnan(true_peak_db) or true_peak_db == float("inf"):
            raise RuntimeError("FFmpeg returned an invalid True Peak measurement.")

        return true_peak_db

    def apply_linear_gain(self, audio, requested_gain, true_peak_before_dbtp):
        """Apply one uniform gain, restricting only additional amplification.

        The ceiling is applied to the measured True Peak. Existing material
        already above the ceiling is not attenuated at 100%; it simply cannot
        receive additional gain. No limiter, compressor, or clipping is used.
        """
        if audio.size == 0:
            return requested_gain, float("-inf"), float("-inf")

        applied_gain = requested_gain

        if requested_gain > 1.0:
            if true_peak_before_dbtp is None:
                raise ValueError("True Peak must be measured before amplifying audio.")

            if math.isfinite(true_peak_before_dbtp):
                maximum_safe_gain = 10 ** (
                    (VOLUME_CEILING_DBTP - true_peak_before_dbtp) / 20.0
                )

                # Preserve an already-hot original at 100%, rather than reducing it.
                maximum_safe_gain = max(1.0, maximum_safe_gain)
                applied_gain = min(requested_gain, maximum_safe_gain)
            elif true_peak_before_dbtp == float("-inf"):
                if np.any(audio):
                    raise ValueError(
                        "FFmpeg could not produce a finite True Peak measurement "
                        "for non-silent audio. The volume increase was cancelled."
                    )
                # Digital silence has no level to increase. Avoid applying an
                # arbitrary gain when there is no measurable audio content.
                applied_gain = 1.0
            else:
                raise ValueError(
                    "A valid True Peak measurement is required before amplification."
                )

        audio *= applied_gain

        if (
            true_peak_before_dbtp is not None
            and math.isfinite(true_peak_before_dbtp)
            and applied_gain > 0.0
        ):
            true_peak_after_dbtp = true_peak_before_dbtp + (
                20.0 * math.log10(applied_gain)
            )
        else:
            true_peak_after_dbtp = float("-inf")

        return applied_gain, true_peak_before_dbtp, true_peak_after_dbtp

    def get_trimmed_faded_audio(self):
        """Return a copy of the selected trim with the selected fades applied."""
        start = self.get_time_value(self.trim_start, "Trim start")
        end = self.get_time_value(self.trim_end, "Trim end")
        fade_in = self.get_time_value(self.fade_in, "Fade In")
        fade_out = self.get_time_value(self.fade_out, "Fade Out")

        if not (0 <= start < end <= self.duration):
            raise ValueError(
                "Trim: start must be before end, "
                "and both must be within audio duration."
            )

        audio = self.audio[
            int(start * self.sample_rate) : int(end * self.sample_rate)
        ].copy()
        length = len(audio)
        fade_in_frames = int(fade_in * self.sample_rate)
        fade_out_frames = int(fade_out * self.sample_rate)

        if fade_in_frames > length:
            raise ValueError("Fade In: exceeds the trimmed audio length.")
        if fade_out_frames > length:
            raise ValueError("Fade Out: exceeds the trimmed audio length.")
        if fade_in_frames + fade_out_frames > length:
            raise ValueError(
                "Fade In / Fade Out: their combined "
                "duration exceeds the trimmed audio length."
            )

        if fade_in_frames > 0:
            audio[:fade_in_frames] *= np.linspace(
                0, 1, fade_in_frames, dtype=np.float32
            )[:, None]
        if fade_out_frames > 0:
            audio[-fade_out_frames:] *= np.linspace(
                1, 0, fade_out_frames, dtype=np.float32
            )[:, None]

        return audio

    def calculate_max_volume(self):
        """Measure the selected trim/fades and fill in the maximum safe gain."""
        if self.audio is None:
            messagebox.showwarning("Warning", "Load an audio file first.")
            return

        if not os.path.isfile(FFMPEG):
            self.show_missing_executables(["ffmpeg.exe"])
            return

        try:
            audio = self.get_trimmed_faded_audio()
            if audio.size == 0:
                raise ValueError("The selected audio section is empty.")

            true_peak = self.measure_true_peak_dbtp(audio)
            if true_peak == float("-inf"):
                if np.any(audio):
                    raise RuntimeError(
                        "FFmpeg could not produce a finite True Peak measurement "
                        "for non-silent audio. The Volume field was left unchanged."
                    )
                messagebox.showwarning(
                    "Maximum volume",
                    "The selected audio is silent, so a finite maximum volume "
                    "cannot be calculated. The Volume field was left unchanged.",
                )
                return

            # Do not reduce an already-hot source just to meet the ceiling.
            # The maximum *additional* gain in that case is 100%.
            if true_peak >= VOLUME_CEILING_DBTP:
                maximum_gain = 1.0
            else:
                maximum_gain = 10 ** (
                    (VOLUME_CEILING_DBTP - true_peak) / 20.0
                )

            # Round down to two decimal places so the displayed value cannot
            # exceed the calculated ceiling due to display rounding.
            maximum_percent = math.floor(maximum_gain * 10000) / 100
            maximum_percent_text = f"{maximum_percent:.2f}".rstrip("0").rstrip(".")

            self.volume.delete(0, "end")
            self.volume.insert(0, maximum_percent_text)

            messagebox.showinfo(
                "Maximum volume",
                f"Maximum available volume: {maximum_percent_text}%\n"
                f"Measured True Peak: {true_peak:.2f} dBTP\n"
                f"Safety ceiling: {VOLUME_CEILING_DBTP:.1f} dBTP\n\n"
                "The value is based on the current Trim, Fade In and Fade Out settings.",
            )
        except Exception as error:
            messagebox.showerror("Volume calculation error", str(error))

    # Export quality helpers

    def source_codec(self):
        if not self.source_audio_info:
            return ""
        return str(self.source_audio_info.get("codec_name", "")).lower()

    def source_is_lossless(self):
        codec = self.source_codec()
        known_lossless = {
            "flac",
            "alac",
            "wavpack",
            "ape",
            "tta",
            "tak",
            "shorten",
        }
        return codec in known_lossless or codec.startswith("pcm_")

    def source_bitrate_kbps(self):
        if not self.source_audio_info or self.source_is_lossless():
            return None
        bitrate = self.safe_int(self.source_audio_info.get("bit_rate"))
        if bitrate <= 0 and self.source_path and self.duration > 0:
            try:
                bitrate = int(os.path.getsize(self.source_path) * 8 / self.duration)
            except OSError:
                bitrate = 0
        if bitrate <= 0:
            return None
        return bitrate / 1000.0
    @staticmethod

    def select_bitrate(source_kbps, ladder, default_kbps):
        if source_kbps is None or source_kbps <= 0:
            return default_kbps

        # Round up to a standard step. A small tolerance avoids jumping to

        # the next step because of minor container/measurement differences.
        for value in ladder:
            if source_kbps <= value * 1.02:
                return value
        return ladder[-1]

    def export_bitrate(self, extension):
        source_kbps = self.source_bitrate_kbps()
        lossless_source = self.source_is_lossless()
        ladders = {
            ".mp3": [32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320],
            ".m4a": [48, 64, 80, 96, 112, 128, 144, 160, 192, 224, 256, 320],
            ".ogg": [45, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320, 500],
            ".opus": [32, 48, 64, 96, 128, 160, 192, 256, 320],
        }
        if lossless_source:
            defaults = {".mp3": 320, ".m4a": 256, ".ogg": 256, ".opus": 192}
        else:
            defaults = {".mp3": 192, ".m4a": 192, ".ogg": 192, ".opus": 160}
        return self.select_bitrate(
            source_kbps,
            ladders[extension],
            defaults[extension],
        )
    @staticmethod

    def supported_rate_at_or_above(source_rate, rates):
        for rate in rates:
            if source_rate <= rate:
                return rate
        return rates[-1]

    def export_sample_rate(self, extension):
        source_rate = self.sample_rate
        if extension == ".mp3":
            rates = [8000, 11025, 12000, 16000, 22050, 24000, 32000, 44100, 48000]
            return self.supported_rate_at_or_above(source_rate, rates)
        if extension == ".opus":
            rates = [8000, 12000, 16000, 24000, 48000]
            return self.supported_rate_at_or_above(source_rate, rates)
        if extension == ".m4a":
            rates = [
                8000,
                11025,
                12000,
                16000,
                22050,
                24000,
                32000,
                44100,
                48000,
                64000,
                88200,
                96000,
            ]
            return self.supported_rate_at_or_above(source_rate, rates)
        if extension == ".ogg":
            return min(max(source_rate, 8000), 192000)
        return source_rate

    def source_bit_depth(self):
        if not self.source_audio_info:
            return 24

        # A lossy source does not contain 24-bit source detail. Use standard

        # 16-bit PCM for PCM/FLAC exports instead of expanding it to 24 bits.
        if not self.source_is_lossless():
            return 16
        bits = self.safe_int(self.source_audio_info.get("bits_per_raw_sample"))
        if bits <= 0:
            bits = self.safe_int(self.source_audio_info.get("bits_per_sample"))
        if bits in (8, 16, 20, 24, 32):
            return 24 if bits == 20 else bits
        sample_format = str(self.source_audio_info.get("sample_fmt", "")).lower()
        if sample_format in ("u8",):
            return 8
        if sample_format in ("s16", "s16p"):
            return 16
        if sample_format in ("s32", "s32p", "flt", "fltp"):
            return 32
        return 24

    def source_is_float_pcm(self):
        if not self.source_is_lossless() or not self.source_audio_info:
            return False
        sample_format = str(self.source_audio_info.get("sample_fmt", "")).lower()
        return sample_format in ("flt", "fltp", "dbl", "dblp")

    def audio_codec_options(self, extension):
        if extension == ".mp3":
            bitrate = self.export_bitrate(extension)
            return ["-c:a", "libmp3lame", "-b:a", f"{bitrate}k", "-id3v2_version", "3"]
        if extension == ".m4a":
            bitrate = self.export_bitrate(extension)
            return ["-c:a", "aac", "-b:a", f"{bitrate}k"]
        if extension == ".ogg":
            bitrate = self.export_bitrate(extension)
            return ["-c:a", "libvorbis", "-b:a", f"{bitrate}k"]
        if extension == ".opus":
            bitrate = self.export_bitrate(extension)
            return ["-c:a", "libopus", "-b:a", f"{bitrate}k", "-vbr", "on"]
        bits = self.source_bit_depth()
        is_float = self.source_is_float_pcm()
        if extension == ".wav":
            if is_float:
                codec = "pcm_f32le"
            else:
                codec = {
                    8: "pcm_u8",
                    16: "pcm_s16le",
                    24: "pcm_s24le",
                    32: "pcm_s32le",
                }[bits]
            return ["-c:a", codec]
        if extension == ".aiff":
            if is_float:
                codec = "pcm_f32be"
            else:
                codec = {
                    8: "pcm_s8",
                    16: "pcm_s16be",
                    24: "pcm_s24be",
                    32: "pcm_s32be",
                }[bits]
            return ["-c:a", codec]
        if extension == ".flac":
            flac_bits = 16 if bits <= 16 else 24
            sample_format = "s16" if flac_bits == 16 else "s32"
            return [
                "-c:a",
                "flac",
                "-sample_fmt",
                sample_format,
                "-bits_per_raw_sample",
                str(flac_bits),
            ]
        raise ValueError("Unsupported output format.")

    def cover_stream_info(self):
        if self.cover_stream_index is None or not self.source_probe:
            return None
        for stream in self.source_probe.get("streams", []):
            if self.safe_int(stream.get("index"), -1) == self.cover_stream_index:
                return stream
        return None

    def cover_codec_options(self, extension):
        stream = self.cover_stream_info()
        if stream is None:
            return None
        source_cover_codec = str(stream.get("codec_name", "")).lower()
        if extension in (".mp3", ".aiff"):

            # JPEG is the most broadly supported image format in ID3 artwork.
            return "copy" if source_cover_codec == "mjpeg" else "mjpeg"
        if source_cover_codec in ("mjpeg", "png"):
            return "copy"
        return "mjpeg"

    def extract_cover_image(self, codec="png"):
        """Decode the embedded cover to an image byte stream using FFmpeg."""
        if self.cover_stream_index is None:
            raise ValueError("The source file does not contain an embedded cover.")
        result = subprocess.run(
            [
                FFMPEG,
                "-v",
                "error",
                "-i",
                self.source_path,
                "-map",
                f"0:{self.cover_stream_index}",
                "-frames:v",
                "1",
                "-an",
                "-c:v",
                codec,
                "-f",
                "image2pipe",
                "pipe:1",
            ],
            capture_output=True,
            creationflags=subprocess.CREATE_NO_WINDOW,
            check=True,
        )
        if not result.stdout:
            raise ValueError("FFmpeg could not extract the embedded cover image.")
        return result.stdout

    def create_vorbis_picture_metadata_file(self, directory):
        """Create the Xiph METADATA_BLOCK_PICTURE comment for OGG/Opus."""
        stream = self.cover_stream_info()
        if stream is None:
            raise ValueError("The source cover stream could not be found.")
        image_data = self.extract_cover_image("png")
        mime = b"image/png"
        description = b"Front cover"
        width = max(0, self.safe_int(stream.get("width"), 0))
        height = max(0, self.safe_int(stream.get("height"), 0))

        # FLAC picture-block layout, stored as a base64 Vorbis comment.
        picture_block = b"".join(
            [
                struct.pack(">I", 3),  # Front cover picture type.
                struct.pack(">I", len(mime)),
                mime,
                struct.pack(">I", len(description)),
                description,
                struct.pack(">IIIII", width, height, 24, 0, len(image_data)),
                image_data,
            ]
        )
        encoded_picture = base64.b64encode(picture_block).decode("ascii")
        metadata_path = os.path.join(directory, "cover.ffmetadata")
        with open(metadata_path, "w", encoding="utf-8", newline="\n") as metadata_file:
            metadata_file.write(";FFMETADATA1\n")
            metadata_file.write("METADATA_BLOCK_PICTURE=")
            metadata_file.write(encoded_picture)
            metadata_file.write("\n")
        return metadata_path
    @staticmethod

    def extract_aiff_id3_chunk(path):
        """Read the ID3 chunk written by FFmpeg's AIFF muxer."""
        with open(path, "rb") as file:
            header = file.read(12)
            if len(header) != 12 or header[:4] != b"FORM":
                raise ValueError("The temporary AIFF metadata file is invalid.")
            position = 12
            file.seek(0, os.SEEK_END)
            file_size = file.tell()
            while position + 8 <= file_size:
                file.seek(position)
                chunk_header = file.read(8)
                if len(chunk_header) != 8:
                    break
                chunk_id = chunk_header[:4]
                chunk_size = struct.unpack(">I", chunk_header[4:])[0]
                data_position = position + 8
                next_position = data_position + chunk_size + (chunk_size & 1)
                if next_position > file_size:
                    break
                if chunk_id == b"ID3 ":
                    file.seek(data_position)
                    tag_data = file.read(chunk_size)
                    if tag_data.startswith(b"ID3"):
                        return tag_data
                    raise ValueError("The ID3 chunk generated by FFmpeg is invalid.")
                position = next_position
        raise ValueError("FFmpeg did not write an ID3 metadata chunk.")

    def source_stream_metadata_options(self):
        """Promote audio-stream tags missing from container tags to file metadata."""
        if not self.source_audio_info:
            return []

        format_tags = (self.source_format_info or {}).get("tags", {}) or {}
        stream_tags = self.source_audio_info.get("tags", {}) or {}

        # Keep container-level values when a tag exists in both locations.
        format_keys = {
            str(key).strip().casefold()
            for key, value in format_tags.items()
            if value is not None and str(value).strip()
        }

        # These are technical or artwork fields, not ordinary text metadata.
        # Artwork is handled separately by Trimmea's existing cover workflow.
        excluded_keys = {
            "encoder",
            "encoder_settings",
            "vendor",
            "vendor_id",
            "handler_name",
            "language",
            "duration",
            "bit_rate",
            "bps",
            "number_of_frames",
            "number_of_bytes",
            "metadata_block_picture",
            "coverart",
            "coverartmime",
        }

        options = []
        for key, value in stream_tags.items():
            key = str(key).strip()
            if (
                not key
                or key.casefold() in format_keys
                or key.casefold() in excluded_keys
                or any(character in key for character in ("=", "\r", "\n", "\x00"))
                or value is None
            ):
                continue

            value = str(value)
            if not value.strip() or "\x00" in value:
                continue

            options.extend(["-metadata", f"{key}={value}"])

        return options

    def create_id3_tag_with_ffmpeg(self, temporary_directory):
        """Generate a valid ID3v2.3 tag using FFmpeg's AIFF muxer."""
        temporary_aiff = os.path.join(temporary_directory, "metadata_only.aiff")
        channel_layout = "mono" if self.channels == 1 else "stereo"
        silent_source = f"anullsrc=r={self.sample_rate}:cl={channel_layout}"
        command = [
            FFMPEG,
            "-y",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            silent_source,
            "-i",
            self.source_path,
            "-map",
            "0:a:0",
            "-t",
            "0.02",
            "-c:a",
            "pcm_s16be",
            "-map_metadata",
            "1",
            "-map_metadata:s:a:0",
            "1:s:a:0",
        ]
        command.extend(self.source_stream_metadata_options())
        if self.cover_stream_index is not None:
            command.extend(
                [
                    "-map",
                    f"1:{self.cover_stream_index}",
                    "-c:v",
                    "mjpeg",
                    "-disposition:v:0",
                    "attached_pic",
                    "-metadata:s:v:0",
                    "title=Album cover",
                    "-metadata:s:v:0",
                    "comment=Cover (front)",
                ]
            )
        command.extend(
            [
                "-write_id3v2",
                "1",
                "-id3v2_version",
                "3",
                temporary_aiff,
            ]
        )
        subprocess.run(
            command,
            capture_output=True,
            creationflags=subprocess.CREATE_NO_WINDOW,
            check=True,
        )
        return self.extract_aiff_id3_chunk(temporary_aiff)

    def append_wav_id3_metadata(self, wav_path):
        """Append a standard RIFF 'id3 ' chunk to a WAV file."""
        with tempfile.TemporaryDirectory() as temporary_directory:
            id3_tag = self.create_id3_tag_with_ffmpeg(temporary_directory)
        with open(wav_path, "r+b") as wav_file:
            header = wav_file.read(12)
            if len(header) != 12 or header[:4] != b"RIFF" or header[8:12] != b"WAVE":
                raise ValueError("The exported file is not a standard RIFF/WAVE file.")
            wav_file.seek(0, os.SEEK_END)
            original_size = wav_file.tell()
            chunk = b"id3 " + struct.pack("<I", len(id3_tag)) + id3_tag
            if len(id3_tag) & 1:
                chunk += b"\x00"
            final_size = original_size + len(chunk)
            riff_size = final_size - 8
            if riff_size > 0xFFFFFFFF:
                raise ValueError(
                    "The WAV file is too large for a standard RIFF header."
                )
            wav_file.write(chunk)
            wav_file.seek(4)
            wav_file.write(struct.pack("<I", riff_size))

    def output_has_cover(self, path):
        """Confirm that the output container actually contains an embedded cover."""
        try:
            result = subprocess.run(
                [
                    FFPROBE,
                    "-v",
                    "error",
                    "-show_entries",
                    "stream=codec_type:stream_disposition=attached_pic",
                    "-of",
                    "json",
                    path,
                ],
                capture_output=True,
                text=True,
                creationflags=subprocess.CREATE_NO_WINDOW,
                check=True,
            )
            streams = json.loads(result.stdout).get("streams", [])
            return any(
                stream.get("disposition", {}).get("attached_pic") == 1
                for stream in streams
            )
        except (OSError, subprocess.CalledProcessError, json.JSONDecodeError):
            return False

    def build_export_command(
        self,
        path,
        extension,
        audio_options,
        include_cover=True,
        picture_metadata_file=None,
    ):
        output_rate = self.export_sample_rate(extension)
        command = [
            FFMPEG,
            "-y",
            "-v",
            "error",
            "-f",
            "f32le",
            "-ar",
            str(self.sample_rate),
            "-ac",
            str(self.channels),
            "-i",
            "pipe:0",
            "-i",
            self.source_path,
        ]

        # OGG Vorbis and Opus store artwork in a Vorbis comment, not as a

        # separately mapped video stream. An ffmetadata input avoids placing a

        # potentially large base64 image on the Windows command line.
        if picture_metadata_file:
            command.extend(["-f", "ffmetadata", "-i", picture_metadata_file])
        command.extend(
            [
                "-map",
                "0:a:0",
                "-map_metadata",
                "1",
                "-map_metadata:s:a:0",
                "1:s:a:0",
                "-map_chapters",
                "1",
                "-ar",
                str(output_rate),
                "-ac",
                str(self.channels),
            ]
        )
        command.extend(self.source_stream_metadata_options())
        if picture_metadata_file:

            # Merge the FLAC-picture-block comment into the output audio stream.
            command.extend(["-map_metadata:s:a:0", "2"])
        command.extend(audio_options)

        # WAV cannot mux a video/attached-picture stream. Its picture and richer

        # ID3 text tags are added afterwards as a RIFF 'id3 ' chunk.
        if include_cover and self.cover_stream_index is not None:
            if extension in (".ogg", ".opus", ".wav"):
                pass
            else:
                cover_codec = self.cover_codec_options(extension)
                if cover_codec:
                    command.extend(
                        [
                            "-map",
                            f"1:{self.cover_stream_index}",
                            "-c:v",
                            cover_codec,
                            "-disposition:v:0",
                            "attached_pic",
                            "-metadata:s:v:0",
                            "title=Album cover",
                            "-metadata:s:v:0",
                            "comment=Cover (front)",
                        ]
                    )
        if extension == ".aiff":

            # AIFF supports ID3v2 chunks, but FFmpeg leaves them disabled by default.
            command.extend(["-write_id3v2", "1", "-id3v2_version", "3"])
        command.append(path)
        return command

    # Export

    def export_audio(self):
        if self.audio is None:
            messagebox.showwarning("Warning", "Load an audio file first.")
            return
        source_name = os.path.splitext(os.path.basename(self.source_path))[0]
        source_extension = os.path.splitext(self.source_path)[1].lower()
        if source_extension == ".aif":
            source_extension = ".aiff"
        if source_extension not in SUPPORTED_EXTENSIONS:
            source_extension = ".mp3"
        initial_name = f"{source_name}-trimmed{source_extension}"
        filetypes = [
            ("MP3", "*.mp3"),
            ("WAV", "*.wav"),
            ("M4A (AAC)", "*.m4a"),
            ("OGG Vorbis", "*.ogg"),
            ("Opus", "*.opus"),
            ("FLAC", "*.flac"),
            ("AIFF", "*.aiff"),
        ]
        filetypes.sort(key=lambda item: item[1] != f"*{source_extension}")
        self.file_dialog_active = True
        try:
            path = filedialog.asksaveasfilename(
                parent=self.root,
                defaultextension=source_extension,
                initialdir=os.path.dirname(self.source_path),
                initialfile=initial_name,
                filetypes=filetypes,
            )
        finally:
            self.file_dialog_active = False
        if not path:
            return
        picture_temp_directory = None
        try:
            try:
                volume_percent = float(self.volume.get())
            except ValueError:
                raise ValueError("Volume: enter a valid number.")
            if not math.isfinite(volume_percent) or volume_percent < 0:
                raise ValueError("Volume: enter a finite number equal to or above 0%.")
            volume = volume_percent / 100

            # Use the same trim/fade processing as the Calculate max button.
            # Export performs its own True Peak check after these operations.
            audio = self.get_trimmed_faded_audio()

            # Only an increase above 100% needs a safety measurement.
            # Attenuation and unity gain cannot create new overs, so avoid an
            # unnecessary FFmpeg analysis pass in those cases.
            peak_before_gain_dbtp = (
                self.measure_true_peak_dbtp(audio) if volume > 1.0 else None
            )
            applied_volume, peak_before_gain_dbtp, peak_after_gain_dbtp = (
                self.apply_linear_gain(audio, volume, peak_before_gain_dbtp)
            )

            extension = os.path.splitext(path)[1].lower()
            if extension not in SUPPORTED_EXTENSIONS:
                raise ValueError("Unsupported output format.")
            audio_options = self.audio_codec_options(extension)
            raw_audio = audio.astype(np.float32, copy=False).tobytes()
            has_cover = self.cover_stream_index is not None
            cover_preserved = False
            picture_temp_directory = None
            wav_metadata_warning = None
            try:
                picture_metadata_file = None
                if has_cover and extension in (".ogg", ".opus"):
                    picture_temp_directory = tempfile.TemporaryDirectory()
                    picture_metadata_file = self.create_vorbis_picture_metadata_file(
                        picture_temp_directory.name
                    )

                # WAV does not accept attached-picture streams, so it is handled

                # with a post-export RIFF ID3 chunk instead.
                command = self.build_export_command(
                    path,
                    extension,
                    audio_options,
                    include_cover=(has_cover and extension != ".wav"),
                    picture_metadata_file=picture_metadata_file,
                )
                try:
                    subprocess.run(
                        command,
                        input=raw_audio,
                        capture_output=True,
                        creationflags=subprocess.CREATE_NO_WINDOW,
                        check=True,
                    )
                except subprocess.CalledProcessError:
                    if not has_cover:
                        raise

                    # Retry without artwork if the target container/codec rejects it.
                    try:
                        if os.path.exists(path):
                            os.remove(path)
                    except OSError:
                        pass
                    fallback_command = self.build_export_command(
                        path,
                        extension,
                        audio_options,
                        include_cover=False,
                        picture_metadata_file=None,
                    )
                    subprocess.run(
                        fallback_command,
                        input=raw_audio,
                        capture_output=True,
                        creationflags=subprocess.CREATE_NO_WINDOW,
                        check=True,
                    )
                if extension == ".wav":
                    try:

                        # Preserve rich ID3 text tags and the image in a RIFF chunk.
                        self.append_wav_id3_metadata(path)
                    except Exception as metadata_error:
                        wav_metadata_warning = str(metadata_error)
            finally:
                if picture_temp_directory is not None:
                    picture_temp_directory.cleanup()

            # Confirm actual embedded artwork instead of trusting FFmpeg's exit code.
            cover_preserved = has_cover and self.output_has_cover(path)
            completion_notes = []

            if wav_metadata_warning:
                completion_notes.append(
                    "The additional WAV ID3 metadata could not be added. "
                    "The standard WAV metadata written by FFmpeg may still be available.\n"
                    + wav_metadata_warning
                )
            elif has_cover and not cover_preserved:
                completion_notes.append(
                    "This output format could not preserve the embedded cover image; "
                    "the audio and available text metadata were exported."
                )

            if applied_volume < volume:
                if peak_before_gain_dbtp == float("-inf"):
                    volume_note = (
                        "The selected audio is silent. No volume increase was applied."
                    )
                elif peak_before_gain_dbtp >= VOLUME_CEILING_DBTP:
                    volume_note = (
                        "The selected audio already reached or exceeded the -1 dBTP "
                        "True Peak safety ceiling. No additional gain was applied, "
                        "so its existing level was preserved."
                    )
                else:
                    volume_note = (
                        "The requested gain was reduced to keep the processed audio "
                        "at the -1 dBTP True Peak safety ceiling before encoding. "
                        "The same gain was applied uniformly to the entire audio; "
                        "no limiter or compression was used."
                    )

                completion_notes.append(
                    f"Requested volume: {volume * 100:.1f}%.\n"
                    f"Applied volume: {applied_volume * 100:.1f}%.\n"
                    f"Measured input True Peak: {peak_before_gain_dbtp:.2f} dBTP.\n\n"
                    + volume_note
                )

            if completion_notes:
                messagebox.showinfo(
                    "Export completed",
                    "Audio exported successfully.\n\n"
                    + "\n\n".join(completion_notes),
                )
            else:
                messagebox.showinfo("Success", "Audio exported successfully.")
        except subprocess.CalledProcessError as error:
            details = error.stderr
            if isinstance(details, bytes):
                details = details.decode("utf-8", errors="replace")
            details = (details or "").strip()
            messagebox.showerror(
                "Export error",
                details if details else "FFmpeg could not export this audio file.",
            )
        except Exception as error:
            messagebox.showerror("Export error", str(error))

    # Application

    def close(self):
        self.playing = False
        self.close_stream()
        self.root.destroy()
if __name__ == "__main__":
    ctk.set_appearance_mode("light")
    ctk.set_default_color_theme("blue")
    root = ctk.CTk()
    app = AudioEditor(root)
    root.mainloop()
