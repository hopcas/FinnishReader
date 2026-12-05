# 狂风芬兰语朗读助手 (FinnishReader)

芬兰语文本朗读桌面应用：输入文本后可朗读、切换音色，并可选数字人口型动画与视频导出。

## 运行

需要 Python 3.10+（已在 3.14 上验证）。

```bash
cd src
pip install -r requirements.txt
python main.py
```

## 依赖

见 `src/requirements.txt`：`edge-tts`、`customtkinter`、`pillow`、`pygame-ce`、`imageio-ffmpeg` 等。

## 打包

在 `src` 目录使用 PyInstaller 与 `reader.spec` 生成 Windows 可执行文件。
