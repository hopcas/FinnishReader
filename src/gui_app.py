import os
import sys
from pathlib import Path
from tkinter import filedialog, messagebox

import customtkinter as ctk
from PIL import Image

from core.digital_human import AVATAR_HEIGHT, AVATAR_WIDTH, DigitalHumanAnimator
from core.tts_engine import DEFAULT_VOICE, VOICE_OPTIONS, TTSEngine

ctk.set_appearance_mode("System")
ctk.set_default_color_theme("blue")


def _resource_root() -> Path:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)
    return Path(__file__).resolve().parent


class WindstormReaderGUI(ctk.CTk):
    def __init__(self) -> None:
        super().__init__()

        self.title("狂风芬兰语朗读助手")
        self.geometry("1120x720")
        self.minsize(880, 600)
        self._apply_window_icon()

        self.tts = TTSEngine()
        self.tts.init_audio()
        self.digital_human = DigitalHumanAnimator()
        self._avatar_ctk_image = None
        self._avatar_job = None

        self._setup_ui()
        self._refresh_avatar(force=True)
        self._schedule_avatar_tick()

    def _apply_window_icon(self) -> None:
        icon = _resource_root() / "assets" / "app.ico"
        if icon.is_file():
            try:
                self.iconbitmap(str(icon), default=str(icon))
            except Exception:
                try:
                    self.iconbitmap(default=str(icon))
                except Exception:
                    pass

    def _setup_ui(self) -> None:
        self.grid_columnconfigure(0, weight=1)
        self.grid_columnconfigure(1, weight=0)
        self.grid_rowconfigure(1, weight=1)

        header = ctk.CTkLabel(
            self,
            text="狂风芬兰语朗读助手",
            font=ctk.CTkFont(size=22, weight="bold"),
        )
        header.grid(row=0, column=0, columnspan=2, padx=24, pady=(20, 8), sticky="w")

        hint = ctk.CTkLabel(
            self,
            text="输入芬兰语文本后可「朗读」收听；开启数字人可同步口型动画，也可导出数字人视频。",
            font=ctk.CTkFont(size=13),
            text_color="gray",
        )
        hint.grid(row=0, column=0, columnspan=2, padx=24, pady=(48, 0), sticky="w")

        self.text_box = ctk.CTkTextbox(
            self,
            font=ctk.CTkFont(size=16),
            wrap="word",
            corner_radius=8,
        )
        self.text_box.grid(row=1, column=0, padx=(24, 12), pady=16, sticky="nsew")
        self.text_box.insert(
            "1.0",
            "欢迎使用狂风芬兰语朗读助手。\n在下方输入芬兰语文本，点击「朗读」即可收听。\n示例：Hyvää huomenta! Mitä kuuluu?",
        )

        avatar_panel = ctk.CTkFrame(self, corner_radius=12, width=320)
        avatar_panel.grid(row=1, column=1, padx=(0, 24), pady=16, sticky="ns")
        avatar_panel.grid_propagate(False)
        avatar_panel.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            avatar_panel,
            text="数字人",
            font=ctk.CTkFont(size=16, weight="bold"),
        ).grid(row=0, column=0, padx=16, pady=(16, 4), sticky="w")

        self.avatar_name_label = ctk.CTkLabel(
            avatar_panel,
            text="人像数字人",
            font=ctk.CTkFont(size=13),
            text_color="gray",
        )
        self.avatar_name_label.grid(row=1, column=0, padx=16, pady=(0, 8), sticky="w")

        self.avatar_canvas = ctk.CTkLabel(
            avatar_panel,
            text="",
            width=AVATAR_WIDTH,
            height=AVATAR_HEIGHT,
            corner_radius=12,
        )
        self.avatar_canvas.grid(row=2, column=0, padx=16, pady=8)

        self.dh_enabled = ctk.BooleanVar(value=True)
        self.dh_switch = ctk.CTkSwitch(
            avatar_panel,
            text="启用数字人动画",
            variable=self.dh_enabled,
            command=self._on_dh_toggle,
        )
        self.dh_switch.grid(row=3, column=0, padx=16, pady=(8, 4), sticky="w")

        self.dh_export = ctk.BooleanVar(value=True)
        self.dh_export_switch = ctk.CTkSwitch(
            avatar_panel,
            text="导出时含数字人画面",
            variable=self.dh_export,
        )
        self.dh_export_switch.grid(row=4, column=0, padx=16, pady=(4, 16), sticky="w")

        self.avatar_status = ctk.CTkLabel(
            avatar_panel,
            text="待机",
            font=ctk.CTkFont(size=12),
            text_color="gray",
        )
        self.avatar_status.grid(row=5, column=0, padx=16, pady=(0, 16), sticky="w")

        voice_row = ctk.CTkFrame(self, fg_color="transparent")
        voice_row.grid(row=2, column=0, columnspan=2, padx=24, pady=(0, 8), sticky="ew")

        ctk.CTkLabel(
            voice_row,
            text="朗读音色：",
            font=ctk.CTkFont(size=13),
        ).pack(side="left", padx=(0, 8))

        self._voice_ids = {label: vid for vid, label in VOICE_OPTIONS}
        self.voice_var = ctk.StringVar(value=VOICE_OPTIONS[0][1])
        self.voice_menu = ctk.CTkOptionMenu(
            voice_row,
            variable=self.voice_var,
            values=[label for _, label in VOICE_OPTIONS],
            width=280,
            command=self._on_voice_change,
        )
        self.voice_menu.pack(side="left")

        bottom = ctk.CTkFrame(self, fg_color="transparent")
        bottom.grid(row=3, column=0, columnspan=2, padx=24, pady=(0, 20), sticky="ew")
        bottom.grid_columnconfigure(3, weight=1)

        self.read_btn = ctk.CTkButton(
            bottom,
            text="朗读",
            font=ctk.CTkFont(size=18, weight="bold"),
            width=140,
            height=48,
            command=self._on_read,
        )
        self.read_btn.grid(row=0, column=0, padx=(0, 12))

        self.stop_btn = ctk.CTkButton(
            bottom,
            text="停止",
            font=ctk.CTkFont(size=16),
            width=100,
            height=48,
            fg_color="gray40",
            hover_color="gray30",
            command=self._on_stop,
        )
        self.stop_btn.grid(row=0, column=1, padx=(0, 12), sticky="w")

        self.export_btn = ctk.CTkButton(
            bottom,
            text="导出 MP4",
            font=ctk.CTkFont(size=16, weight="bold"),
            width=140,
            height=48,
            fg_color="#2D7A4E",
            hover_color="#246840",
            command=self._on_export_mp4,
        )
        self.export_btn.grid(row=0, column=2, padx=(0, 12), sticky="w")

        self.status_label = ctk.CTkLabel(
            bottom,
            text="就绪（自然语音需联网）",
            font=ctk.CTkFont(size=13),
            anchor="w",
        )
        self.status_label.grid(row=0, column=3, sticky="ew")

        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _on_dh_toggle(self) -> None:
        self.digital_human.set_enabled(self.dh_enabled.get())
        self._refresh_avatar(force=True)
        if self.dh_enabled.get():
            self.avatar_status.configure(text="待机")
        else:
            self.avatar_status.configure(text="已关闭动画")

    def _on_voice_change(self, label: str) -> None:
        voice_id = self._voice_ids.get(label, DEFAULT_VOICE)
        self.tts.set_voice(voice_id)
        self.digital_human.set_voice(voice_id)
        self.avatar_name_label.configure(text="人像数字人")
        self._refresh_avatar(force=True)

    def _get_text(self) -> str:
        return self.text_box.get("1.0", "end").strip()

    def _set_busy(self, busy: bool) -> None:
        state = "disabled" if busy else "normal"
        self.read_btn.configure(state=state)
        self.export_btn.configure(state=state)
        self.text_box.configure(state="disabled" if busy else "normal")
        self.voice_menu.configure(state=state)
        self.dh_switch.configure(state=state)
        self.dh_export_switch.configure(state=state)

    def _refresh_avatar(self, force: bool = False) -> None:
        frame = self.digital_human.current_frame()
        if not isinstance(frame, Image.Image):
            return
        if frame.mode != "RGB":
            frame = frame.convert("RGB")
        self._avatar_ctk_image = ctk.CTkImage(
            light_image=frame,
            dark_image=frame,
            size=(AVATAR_WIDTH, AVATAR_HEIGHT),
        )
        self.avatar_canvas.configure(image=self._avatar_ctk_image)

    def _schedule_avatar_tick(self) -> None:
        self._refresh_avatar()
        delay = 80 if self.digital_human.is_speaking else 200
        self._avatar_job = self.after(delay, self._schedule_avatar_tick)

    def _on_read(self) -> None:
        self._on_voice_change(self.voice_var.get())
        text = self._get_text()
        self.tts.speak(
            text,
            on_start=self._on_speak_start,
            on_prepare=self._on_speak_prepare,
            on_playback=self._on_speak_playback,
            on_finish=self._on_speak_finish,
            on_error=self._on_speak_error,
        )

    def _on_stop(self) -> None:
        self.tts.stop()
        self.digital_human.stop_speaking()
        self._set_busy(False)
        self.avatar_status.configure(text="已停止")
        self.status_label.configure(text="已停止", text_color=("black", "white"))
        self._refresh_avatar(force=True)

    def _on_speak_start(self) -> None:
        self.after(0, lambda: self._set_busy(True))
        self.after(
            0,
            lambda: self.status_label.configure(
                text="正在准备自然语音…", text_color=("#1F6AA5", "#5FA8D3")
            ),
        )
        self.after(0, lambda: self.avatar_status.configure(text="准备中…"))

    def _on_speak_prepare(self, message: str) -> None:
        self.after(
            0,
            lambda: self.status_label.configure(
                text=message, text_color=("#1F6AA5", "#5FA8D3")
            ),
        )

    def _on_speak_playback(self) -> None:
        def start_mouth() -> None:
            if self.dh_enabled.get():
                self.digital_human.start_speaking()
                self.avatar_status.configure(text="正在朗读…")
            else:
                self.avatar_status.configure(text="朗读中（动画已关）")

        self.after(0, start_mouth)

    def _on_speak_finish(self) -> None:
        def done() -> None:
            self.digital_human.stop_speaking()
            self._set_busy(False)
            self.avatar_status.configure(text="朗读完成")
            self.status_label.configure(text="朗读完成", text_color=("green", "#6BCB77"))
            self._refresh_avatar(force=True)

        self.after(0, done)

    def _on_speak_error(self, message: str) -> None:
        def fail() -> None:
            self.digital_human.stop_speaking()
            self._set_busy(False)
            self.avatar_status.configure(text="出错")
            self.status_label.configure(text=message, text_color="red")
            self._refresh_avatar(force=True)

        self.after(0, fail)

    def _on_export_mp4(self) -> None:
        text = self._get_text()
        if not text:
            self.status_label.configure(text="请先输入芬兰语文本", text_color="red")
            return
        with_dh = self.dh_export.get()
        title = "保存数字人视频" if with_dh else "保存 MP4 音频"
        initial = "芬兰语数字人.mp4" if with_dh else "芬兰语朗读.mp4"
        filetype_label = "MP4 视频" if with_dh else "MP4 音频"
        save_path = filedialog.asksaveasfilename(
            title=title,
            defaultextension=".mp4",
            filetypes=[(filetype_label, "*.mp4"), ("所有文件", "*.*")],
            initialfile=initial,
        )
        if not save_path:
            return
        if not save_path.lower().endswith(".mp4"):
            save_path += ".mp4"
        self._on_voice_change(self.voice_var.get())
        self.tts.export_to_mp4(
            text,
            save_path,
            on_start=self._on_export_start,
            on_progress=self._on_export_progress,
            on_finish=self._on_export_finish,
            on_error=self._on_export_error,
            with_digital_human=with_dh,
        )

    def _on_export_start(self) -> None:
        self.after(0, lambda: self._set_busy(True))
        msg = "正在导出数字人视频…" if self.dh_export.get() else "正在导出 MP4…"
        self.after(
            0,
            lambda: self.status_label.configure(
                text=msg, text_color=("#1F6AA5", "#5FA8D3")
            ),
        )
        self.after(0, lambda: self.avatar_status.configure(text="导出中…"))

    def _on_export_progress(self, message: str) -> None:
        self.after(
            0,
            lambda: self.status_label.configure(
                text=message, text_color=("#1F6AA5", "#5FA8D3")
            ),
        )

    def _on_export_finish(self, path: str) -> None:
        def done() -> None:
            self._set_busy(False)
            self.avatar_status.configure(text="导出完成")
            self.status_label.configure(
                text=f"已保存：{path}", text_color=("green", "#6BCB77")
            )
            kind = "数字人视频" if self.dh_export.get() else "MP4 音频"
            messagebox.showinfo("导出成功", f"{kind}已保存到：\n{path}")
            folder = os.path.dirname(os.path.abspath(path))
            if folder and os.path.isdir(folder):
                os.startfile(folder)

        self.after(0, done)

    def _on_export_error(self, message: str) -> None:
        def fail() -> None:
            self._set_busy(False)
            self.avatar_status.configure(text="导出失败")
            self.status_label.configure(text=message, text_color="red")
            messagebox.showerror("导出失败", message)

        self.after(0, fail)

    def _on_close(self) -> None:
        if self._avatar_job is not None:
            try:
                self.after_cancel(self._avatar_job)
            except Exception:
                pass
        self.tts.stop()
        self.destroy()


if __name__ == "__main__":
    app = WindstormReaderGUI()
    app.mainloop()
