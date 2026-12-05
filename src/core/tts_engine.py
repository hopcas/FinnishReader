"""Natural Finnish TTS via Microsoft Edge neural voices (edge-tts)."""

from __future__ import annotations

import asyncio
import os
import re
import subprocess
import tempfile
import threading
import time

import edge_tts
import imageio_ffmpeg

DEFAULT_VOICE = "fi-FI-NooraNeural"
SYNTH_TIMEOUT_SEC = 90
VOICE_OPTIONS = [
    ("fi-FI-NooraNeural", "Noora（芬兰女声，推荐）"),
    ("fi-FI-HarriNeural", "Harri（芬兰男声）"),
]
_CHUNK_LIMIT = 2500
_SYNTH_RETRIES = 3


def _split_for_tts(text: str) -> list[str]:
    """Split long text so each chunk stays within the online TTS limit."""
    text = text.strip()
    if len(text) <= _CHUNK_LIMIT:
        return [text]

    chunks: list[str] = []
    paragraphs = re.split(r"\n{2,}", text)
    buffer = ""

    def flush() -> None:
        nonlocal buffer
        piece = buffer.strip()
        if piece:
            chunks.append(piece)
        buffer = ""

    for para in paragraphs:
        if len(para) > _CHUNK_LIMIT:
            flush()
            sentences = re.split(r"(?<=[.!?])\s+", para)
            for sentence in sentences:
                if len(sentence) > _CHUNK_LIMIT:
                    flush()
                    for i in range(0, len(sentence), _CHUNK_LIMIT):
                        chunks.append(sentence[i : i + _CHUNK_LIMIT])
                elif len(buffer) + len(sentence) + 1 > _CHUNK_LIMIT:
                    flush()
                    buffer = sentence
                else:
                    buffer = f"{buffer} {sentence}".strip() if buffer else sentence
        elif len(buffer) + len(para) + 2 > _CHUNK_LIMIT:
            flush()
            buffer = para
        else:
            buffer = f"{buffer}\n\n{para}".strip() if buffer else para

    flush()
    return chunks if chunks else [text]


def _ffmpeg_exe() -> str:
    return imageio_ffmpeg.get_ffmpeg_exe()


def _run_ffmpeg(args: list[str]) -> None:
    cmd = [_ffmpeg_exe(), "-y", *args]
    proc = subprocess.run(cmd, capture_output=True)
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or b"").decode("utf-8", "replace")
        raise RuntimeError(f"ffmpeg 执行失败\n{err}")


def _concat_mp3_files(mp3_paths: list[str]) -> str:
    list_fd, list_path = tempfile.mkstemp(suffix=".txt")
    merged_fd, merged_path = tempfile.mkstemp(suffix=".mp3")
    os.close(merged_fd)
    try:
        with os.fdopen(list_fd, "w", encoding="utf-8") as f:
            for path in mp3_paths:
                safe = path.replace("\\", "/").replace("'", r"'\''")
                f.write(f"file '{safe}'\n")
        _run_ffmpeg(
            ["-f", "concat", "-safe", "0", "-i", list_path, "-c", "copy", merged_path]
        )
        return merged_path
    finally:
        try:
            os.remove(list_path)
        except OSError:
            pass


def _mp3_to_mp4(mp3_path: str, mp4_path: str) -> None:
    _run_ffmpeg(
        [
            "-i",
            mp3_path,
            "-vn",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-movflags",
            "+faststart",
            mp4_path,
        ]
    )


def _mp3_to_digital_human_mp4(
    mp3_path: str, mp4_path: str, frame_paths: list[str], fps: int = 8
) -> None:
    """Mux a looping talking-head PNG sequence with audio into an MP4 video."""
    if not frame_paths:
        raise RuntimeError("数字人画面帧为空。")
    list_fd, list_path = tempfile.mkstemp(suffix=".txt")
    try:
        with os.fdopen(list_fd, "w", encoding="utf-8") as f:
            cycles = max(1, int(fps) * 4)
            for _ in range(cycles):
                for path in frame_paths:
                    safe = path.replace("\\", "/").replace("'", r"'\''")
                    f.write(f"file '{safe}'\n")
                    f.write(f"duration {1 / fps:.4f}\n")
            last = frame_paths[-1].replace("\\", "/").replace("'", r"'\''")
            f.write(f"file '{last}'\n")
        _run_ffmpeg(
            [
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                list_path,
                "-i",
                mp3_path,
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                "-r",
                str(fps),
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                "-shortest",
                "-movflags",
                "+faststart",
                mp4_path,
            ]
        )
    finally:
        try:
            os.remove(list_path)
        except OSError:
            pass


def _friendly_tts_error(exc: BaseException) -> str:
    text = str(exc)
    lower = text.lower()
    if "403" in text or "handshake" in lower or "invalid response status" in lower:
        return (
            "微软在线语音握手被拒绝（常见于 Sec-MS-GEC 令牌过期或接口变更）。"
            "请确认网络可访问 speech.platform.bing.com，稍后重试。"
        )
    if "timeout" in lower or isinstance(exc, TimeoutError):
        return "生成语音超时，请检查网络后重试。"
    if "ssl" in lower or "certificate" in lower:
        return "TLS/证书校验失败，请检查系统时间与网络代理。"
    return text


class TTSEngine:
    def __init__(self, voice: str = DEFAULT_VOICE) -> None:
        self.voice = voice
        self._lock = threading.Lock()
        self._speaking = False
        self._exporting = False
        self._cancelled = False
        self._pygame = None

    def init_audio(self) -> None:
        """Call once from the main UI thread before playback."""
        try:
            import pygame
        except ImportError:
            import pygame_ce as pygame
        self._pygame = pygame
        if not pygame.mixer.get_init():
            pygame.mixer.init()

    def set_voice(self, voice_id: str) -> None:
        self.voice = voice_id

    @property
    def is_speaking(self) -> bool:
        return self._speaking

    async def _synthesize_to_file(self, text: str, path: str) -> None:
        last_error: BaseException | None = None
        for attempt in range(_SYNTH_RETRIES):
            try:
                communicate = edge_tts.Communicate(text, self.voice)
                await asyncio.wait_for(communicate.save(path), timeout=SYNTH_TIMEOUT_SEC)
                return
            except Exception as exc:
                last_error = exc
                if attempt + 1 >= _SYNTH_RETRIES:
                    break
                await asyncio.sleep(1.2 * (attempt + 1))
        assert last_error is not None
        raise last_error

    def _play_file(self, path: str) -> bool:
        """Play mp3; return False if cancelled."""
        mixer = self._pygame.mixer
        mixer.music.load(path)
        mixer.music.play()
        while mixer.music.get_busy():
            if self._cancelled:
                mixer.music.stop()
                return False
            time.sleep(0.05)
        return not self._cancelled

    def speak(
        self,
        text: str,
        on_start=None,
        on_prepare=None,
        on_playback=None,
        on_finish=None,
        on_error=None,
    ) -> None:
        text = (text or "").strip()
        if not text:
            if on_error:
                on_error("请先输入要朗读的芬兰语文本。")
            return

        def run() -> None:
            try:
                with self._lock:
                    self._speaking = True
                    self._cancelled = False
                if on_start:
                    on_start()
                if self._pygame is None:
                    raise RuntimeError("音频未初始化，请重新启动程序。")
                chunks = _split_for_tts(text)
                for i, chunk in enumerate(chunks):
                    if self._cancelled:
                        break
                    if on_prepare:
                        on_prepare(f"正在生成自然语音（{i + 1}/{len(chunks)}）…")
                    fd, path = tempfile.mkstemp(suffix=".mp3")
                    os.close(fd)
                    try:
                        asyncio.run(self._synthesize_to_file(chunk, path))
                        if self._cancelled:
                            break
                        if on_playback:
                            on_playback()
                        if not self._play_file(path):
                            break
                    except TimeoutError:
                        raise TimeoutError("生成语音超时，请检查网络后重试。") from None
                    except Exception as exc:
                        raise RuntimeError(f"朗读失败：{_friendly_tts_error(exc)}") from exc
                    finally:
                        try:
                            os.remove(path)
                        except OSError:
                            pass
                if not self._cancelled and on_finish:
                    on_finish()
            except Exception as exc:
                if on_error:
                    msg = str(exc)
                    if "自然语音需联网" not in msg:
                        msg = f"{msg}\n自然语音需联网，请确认网络可访问 Microsoft 语音服务。"
                    on_error(msg)
            finally:
                with self._lock:
                    self._speaking = False

        threading.Thread(target=run, daemon=True).start()

    def stop(self) -> None:
        with self._lock:
            self._cancelled = True
            if self._pygame is not None:
                try:
                    self._pygame.mixer.music.stop()
                except Exception:
                    pass
            self._speaking = False

    @property
    def is_exporting(self) -> bool:
        return self._exporting

    def export_to_mp4(
        self,
        text: str,
        output_path: str,
        on_start=None,
        on_progress=None,
        on_finish=None,
        on_error=None,
        with_digital_human: bool = False,
        digital_human_frames=None,
    ) -> None:
        text = (text or "").strip()
        if not text:
            if on_error:
                on_error("请先输入要转换的芬兰语文本。")
            return

        def run() -> None:
            temp_mp3s: list[str] = []
            merged_mp3 = None
            frame_dir = None
            try:
                with self._lock:
                    if self._speaking or self._exporting:
                        raise RuntimeError("请等待当前朗读或导出任务完成后再试。")
                    self._exporting = True
                if on_start:
                    on_start()
                chunks = _split_for_tts(text)
                for i, chunk in enumerate(chunks):
                    if on_progress:
                        on_progress(f"正在合成语音（{i + 1}/{len(chunks)}）…")
                    fd, path = tempfile.mkstemp(suffix=".mp3")
                    os.close(fd)
                    temp_mp3s.append(path)
                    asyncio.run(self._synthesize_to_file(chunk, path))
                merged_mp3 = _concat_mp3_files(temp_mp3s) if len(temp_mp3s) > 1 else temp_mp3s[0]
                if with_digital_human:
                    if on_progress:
                        on_progress("正在合成数字人视频…")
                    from core.digital_human import AvatarLibrary, style_for_voice

                    frames = digital_human_frames
                    if not frames:
                        lib = AvatarLibrary()
                        name = style_for_voice(self.voice)
                        frame_dir = tempfile.mkdtemp(prefix="dh_export_")
                        frames = lib.export_frame_paths(name, frame_dir)
                    if on_progress:
                        on_progress("正在合并并转换为 MP4…")
                    _mp3_to_digital_human_mp4(merged_mp3, output_path, frames)
                else:
                    if on_progress:
                        on_progress("正在合并并转换为 MP4…")
                    _mp3_to_mp4(merged_mp3, output_path)
                if on_finish:
                    on_finish(output_path)
            except Exception as exc:
                if on_error:
                    on_error(f"导出失败：{_friendly_tts_error(exc)}\n请确认网络正常，且目标路径可写入。")
            finally:
                for path in temp_mp3s:
                    try:
                        if merged_mp3 != path:
                            os.remove(path)
                    except OSError:
                        pass
                if merged_mp3 and merged_mp3 not in temp_mp3s:
                    try:
                        os.remove(merged_mp3)
                    except OSError:
                        pass
                if frame_dir:
                    try:
                        for name in os.listdir(frame_dir):
                            os.remove(os.path.join(frame_dir, name))
                        os.rmdir(frame_dir)
                    except OSError:
                        pass
                with self._lock:
                    self._exporting = False

        threading.Thread(target=run, daemon=True).start()
