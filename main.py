import os
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox

import customtkinter as ctk
import numpy as np
import sounddevice as sd

# Configuration
APP_NAME = "Trimmea v1.0"
SAMPLE_RATE = 44100
CHANNELS = 2
BLOCK_SIZE = 2048

if getattr(sys, "frozen", False):
    RESOURCE_DIR = sys._MEIPASS
    APP_DIR = os.path.dirname(sys.executable)
else:
    RESOURCE_DIR = os.path.dirname(os.path.abspath(__file__))
    APP_DIR = RESOURCE_DIR

FFMPEG = os.path.join(APP_DIR, "ffmpeg.exe")
ICON = os.path.join(RESOURCE_DIR, "assets", "logo.ico")


class AudioEditor:
    def __init__(self, root):
        self.root = root
        self.root.title(APP_NAME)
        self.root.geometry("650x570")
        self.root.minsize(600, 540)

        if os.path.isfile(ICON):
            self.root.iconbitmap(ICON)

        self.audio = None
        self.duration = 0.0
        self.position = 0.0
        self.playing = False

        self.playback_frame = 0
        self.stream = None
        self.lock = threading.Lock()

        self.create_interface()
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.root.after(50, self.update_playback)

    # Interface

    def create_interface(self):
        main = ctk.CTkFrame(self.root, fg_color="transparent")
        main.pack(fill="both", expand=True, padx=20, pady=15)

        ctk.CTkButton(main, text="Open Audio", command=self.open_audio).pack(
            fill="x", pady=(0, 12)
        )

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

        self.position_entry.bind(
            "<FocusOut>", lambda event: self.normalize_time_entry(self.position_entry)
        )
        self.position_entry.bind(
            "<Return>", lambda event: self.normalize_time_entry(self.position_entry)
        )

        ctk.CTkButton(
            position_frame, text="Go", width=55, command=self.go_to_position
        ).pack(side="right")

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

        self.volume = self.add_setting(settings, "Volume (%)", "100", is_time=False)

        self.fade_in = self.add_setting(settings, "Fade In", "00:00:00")

        self.fade_out = self.add_setting(settings, "Fade Out", "00:00:00")

        # Export

        ctk.CTkButton(
            main, text="Export Audio", height=38, command=self.export_audio
        ).pack(fill="x", pady=(15, 5))

        # Footer

        ctk.CTkLabel(
            main,
            text="Desarrollado por Guillermo Yacob",
            font=ctk.CTkFont(size=11),
            text_color="gray",
        ).pack(anchor="e", pady=(8, 0))

    def add_setting(self, parent, label, default, is_time=True):
        frame = ctk.CTkFrame(parent, fg_color="transparent")
        frame.pack(fill="x", padx=12, pady=5)

        ctk.CTkLabel(frame, text=label, width=130, anchor="w").pack(side="left")

        entry = ctk.CTkEntry(frame, width=130, height=30)

        if is_time:
            entry.bind("<FocusOut>", lambda event: self.normalize_time_entry(entry))
            entry.bind("<Return>", lambda event: self.normalize_time_entry(entry))

        entry.insert(0, default)
        entry.pack(side="right")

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
        value = value.strip()

        if not value:
            raise ValueError("The field is empty.")

        parts = value.split(":")

        if not 1 <= len(parts) <= 3:
            raise ValueError("Invalid time format.")

        # Only leading empty components are accepted.
        while parts and parts[0] == "":
            parts.pop(0)

        if not parts or any(part == "" for part in parts):
            raise ValueError("Invalid time format.")

        if not all(part.isdigit() for part in parts):
            raise ValueError("Invalid time format.")

        parts = [int(part) for part in parts]

        if len(parts) == 1:
            # A single number represents total seconds.
            hours, minutes, seconds = 0, 0, parts[0]

        elif len(parts) == 2:
            hours, minutes, seconds = 0, parts[0], parts[1]

        else:
            hours, minutes, seconds = parts

        if minutes >= 60:
            raise ValueError("Minutes must be less than 60.")

        if seconds >= 60:
            raise ValueError("Seconds must be less than 60.")

        return hours * 3600 + minutes * 60 + seconds

    # Normalize

    def normalize_time_entry(self, entry):
        try:
            seconds = self.parse_time(entry.get())

            entry.delete(0, "end")
            entry.insert(0, self.format_time(seconds))

        except ValueError:
            pass

    def get_time_value(self, entry, field_name):
        try:
            return self.parse_time(entry.get())
        except ValueError as error:
            raise ValueError(f"{field_name}: {error}") from error

    # Audio loading

    def open_audio(self):
        if not os.path.isfile(FFMPEG):
            messagebox.showerror("Error", "ffmpeg.exe was not found.")
            return

        path = filedialog.askopenfilename(
            filetypes=[
                ("Audio files", "*.mp3 *.wav *.m4a *.ogg *.opus *.flac *.aiff *.aif"),
                ("All files", "*.*"),
            ]
        )

        if not path:
            return

        self.stop()

        try:
            result = subprocess.run(
                [
                    FFMPEG,
                    "-v",
                    "error",
                    "-i",
                    path,
                    "-f",
                    "f32le",
                    "-acodec",
                    "pcm_f32le",
                    "-ar",
                    str(SAMPLE_RATE),
                    "-ac",
                    str(CHANNELS),
                    "pipe:1",
                ],
                capture_output=True,
                creationflags=subprocess.CREATE_NO_WINDOW,
                check=True,
            )

            if not result.stdout:
                raise ValueError("The audio file is empty.")

            self.audio = (
                np.frombuffer(result.stdout, dtype=np.float32)
                .reshape(-1, CHANNELS)
                .copy()
            )

            self.duration = len(self.audio) / SAMPLE_RATE
            self.position = 0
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
            messagebox.showerror("Error", str(error))

    # Playback

    def audio_callback(self, outdata, frames, time_info, status):
        with self.lock:
            start = self.playback_frame
            end = min(start + frames, len(self.audio))

            available = end - start

            outdata.fill(0)

            if available > 0:
                outdata[:available] = self.audio[start:end]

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
                samplerate=SAMPLE_RATE,
                channels=CHANNELS,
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

        self.position = self.playback_frame / SAMPLE_RATE
        self.update_timeline()

    def stop(self):
        self.playing = False
        self.close_stream()

        self.playback_frame = 0
        self.position = 0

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

            self.playback_frame = int(self.position * SAMPLE_RATE)

            self.playing = False
            self.play()

        else:
            self.playback_frame = int(self.position * SAMPLE_RATE)

        self.update_time_label()

    def go_to_position(self):
        if self.audio is None:
            return

        try:
            position = self.get_time_value(self.position_entry, "Position")

            if position > self.duration:
                raise ValueError("Position: exceeds audio duration.")

            self.timeline.set(position)
            self.seek(position)

        except ValueError as error:
            messagebox.showerror("Invalid time", str(error))

    def update_playback(self):
        if self.playing:
            with self.lock:
                self.position = self.playback_frame / SAMPLE_RATE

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

        self.position_entry.delete(0, "end")
        self.position_entry.insert(0, self.format_time(self.position))

    # Export

    def export_audio(self):
        if self.audio is None:
            messagebox.showwarning("Warning", "Load an audio file first.")
            return

        path = filedialog.asksaveasfilename(
            defaultextension=".mp3",
            filetypes=[
                ("MP3", "*.mp3"),
                ("WAV", "*.wav"),
                ("M4A (AAC)", "*.m4a"),
                ("OGG Vorbis", "*.ogg"),
                ("Opus", "*.opus"),
                ("FLAC", "*.flac"),
                ("AIFF", "*.aiff"),
            ],
        )

        if not path:
            return

        try:
            start = self.get_time_value(self.trim_start, "Trim start")

            end = self.get_time_value(self.trim_end, "Trim end")

            try:
                volume = float(self.volume.get()) / 100
            except ValueError:
                raise ValueError("Volume: enter a valid number.")

            fade_in = self.get_time_value(self.fade_in, "Fade In")

            fade_out = self.get_time_value(self.fade_out, "Fade Out")

            if not (0 <= start < end <= self.duration):
                raise ValueError(
                    "Trim: start must be before end, "
                    "and both must be within audio duration."
                )

            if not (0 <= volume <= 2):
                raise ValueError("Volume: must be between 0 and 200%.")

            audio = self.audio[int(start * SAMPLE_RATE) : int(end * SAMPLE_RATE)].copy()

            length = len(audio)

            fade_in_frames = fade_in * SAMPLE_RATE
            fade_out_frames = fade_out * SAMPLE_RATE

            if fade_in_frames > length:
                raise ValueError("Fade In: exceeds the trimmed audio length.")

            if fade_out_frames > length:
                raise ValueError("Fade Out: exceeds the trimmed audio length.")

            if fade_in_frames + fade_out_frames > length:
                raise ValueError(
                    "Fade In / Fade Out: their combined "
                    "duration exceeds the trimmed audio length."
                )

            audio *= volume

            if fade_in_frames > 0:
                count = int(fade_in_frames)

                audio[:count] *= np.linspace(0, 1, count, dtype=np.float32)[:, None]

            if fade_out_frames > 0:
                count = int(fade_out_frames)

                audio[-count:] *= np.linspace(1, 0, count, dtype=np.float32)[:, None]

            audio = np.clip(audio, -1, 1)

            extension = os.path.splitext(path)[1].lower()

            codecs = {
                ".mp3": ["-c:a", "libmp3lame", "-q:a", "2"],
                ".wav": ["-c:a", "pcm_s16le"],
                ".m4a": ["-c:a", "aac", "-b:a", "192k"],
                ".ogg": ["-c:a", "libvorbis", "-q:a", "5"],
                ".opus": ["-c:a", "libopus", "-b:a", "128k"],
                ".flac": ["-c:a", "flac"],
                ".aiff": ["-c:a", "pcm_s16be"],
            }

            if extension not in codecs:
                raise ValueError("Unsupported output format.")

            subprocess.run(
                [
                    FFMPEG,
                    "-y",
                    "-f",
                    "f32le",
                    "-ar",
                    str(SAMPLE_RATE),
                    "-ac",
                    str(CHANNELS),
                    "-i",
                    "pipe:0",
                    *codecs[extension],
                    path,
                ],
                input=audio.tobytes(),
                capture_output=True,
                creationflags=subprocess.CREATE_NO_WINDOW,
                check=True,
            )

            messagebox.showinfo("Success", "Audio exported successfully.")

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
