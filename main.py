import os
import threading
import psutil
from PIL import Image, ImageDraw
import pystray
from src.gui import SonicBridgeApp


def elevate_process_priority():
    try:
        proc = psutil.Process(os.getpid())
        proc.nice(psutil.HIGH_PRIORITY_CLASS)
    except Exception:
        pass


def create_tray_icon():
    img = Image.new("RGBA", (64, 64), (24, 28, 36, 255))
    draw = ImageDraw.Draw(img)
    draw.ellipse((8, 8, 56, 56), fill=(31, 106, 165, 255))
    draw.ellipse((22, 22, 42, 42), fill=(255, 255, 255, 255))
    return img


def main():
    elevate_process_priority()
    tray_icon = None

    def show_window():
        app.after(0, app.deiconify)
        app.after(0, app.lift)

    def hide_to_tray():
        app.withdraw()

    def quit_app():
        if tray_icon:
            tray_icon.stop()
        app.after(0, app.shutdown)

    app = SonicBridgeApp(on_minimize_to_tray=hide_to_tray)

    menu = pystray.Menu(
        pystray.MenuItem("Open SonicBridge", lambda icon, item: show_window(), default=True),
        pystray.MenuItem("Quit & Reset Audio", lambda icon, item: quit_app()),
    )
    tray_icon = pystray.Icon("SonicBridge", create_tray_icon(), "SonicBridge Audio Router", menu)
    threading.Thread(target=tray_icon.run, daemon=True).start()

    app.mainloop()


if __name__ == "__main__":
    main()