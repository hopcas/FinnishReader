"""狂风芬兰语朗读助手 — 芬兰语文本朗读应用。"""

from gui_app import WindstormReaderGUI


def main() -> None:
    app = WindstormReaderGUI()
    app.mainloop()


if __name__ == "__main__":
    main()
