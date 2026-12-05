import json
import socket
import time
import tkinter as tk
from pathlib import Path
from typing import Any
from PIL import Image, ImageTk

UDP_IP = "127.0.0.1"
UDP_PORT = 5005

POLL_INTERVAL_MS = 16       # ~60 Hz UI refresh rate
DWELL_THRESHOLD_SEC = 1.0   # Time required on a button to trigger activation
COOLDOWN_SEC = 0.8          # Delay after activation to prevent accidental double-triggers
GAZE_RADIUS_PX = 14

IMAGES_DIR = Path(__file__).resolve().parent / "images"
SLIDE_FILENAMES = ["step1.png", "step2.png", "step3.png"]

FONT = "Segoe UI"

def run_gui_viewer() -> None:
    """Orchestrates the fullscreen gaze-controlled slide viewer."""
    udp_socket = _create_udp_socket(UDP_IP, UDP_PORT)

    root = tk.Tk()
    root.title("Gaze-Controlled Instruction Viewer")
    root.attributes("-fullscreen", True)
    root.configure(bg="#181818")

    screen_w = root.winfo_screenwidth()
    screen_h = root.winfo_screenheight()

    canvas = tk.Canvas(root, width=screen_w, height=screen_h, bg="#181818", highlightthickness=0)
    canvas.pack(fill="both", expand=True)

    slides = _load_slide_images(max_width=screen_w * 0.85, max_height=screen_h * 0.72)
    buttons = _build_button_layout(screen_w, screen_h)

    state: dict[str, Any] = {
        "slide_index": 0,
        "gaze_x": screen_w // 2,
        "gaze_y": screen_h // 2,
        "active_button": None,
        "dwell_start": None,
        "dwell_progress": 0.0,
        "cooldown_until": 0.0,
    }

    _render_slide(canvas, state["slide_index"], slides, screen_w, screen_h)

    def _on_close(_event: Any = None) -> None:
        udp_socket.close()
        root.destroy()

    root.bind("<Escape>", _on_close)

    def _update_loop() -> None:
        latest_gaze = _read_latest_gaze(udp_socket)
        if latest_gaze is not None:
            state["gaze_x"], state["gaze_y"] = latest_gaze

        triggered = _update_dwell_state(
            state, state["gaze_x"], state["gaze_y"], buttons, time.perf_counter()
        )
        if triggered == "next":
            state["slide_index"] = (state["slide_index"] + 1) % len(slides)
            _render_slide(canvas, state["slide_index"], slides, screen_w, screen_h)
        elif triggered == "prev":
            state["slide_index"] = (state["slide_index"] - 1) % len(slides)
            _render_slide(canvas, state["slide_index"], slides, screen_w, screen_h)

        _render_buttons(canvas, buttons, state["active_button"], state["dwell_progress"])
        _render_gaze_cursor(canvas, state["gaze_x"], state["gaze_y"])
        root.after(POLL_INTERVAL_MS, _update_loop)

    _update_loop()
    root.mainloop()


def _create_udp_socket(ip: str, port: int) -> socket.socket:
    """Creates a non-blocking IPv4 UDP socket bound to the specified address."""
    udp_socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    udp_socket.bind((ip, port))
    udp_socket.setblocking(False)
    return udp_socket


def _read_latest_gaze(udp_socket: socket.socket) -> tuple[int, int] | None:
    """Drains the UDP buffer and returns the most recent (x, y) gaze coordinate."""
    latest_coords: tuple[int, int] | None = None
    while True:
        try:
            raw_data, _ = udp_socket.recvfrom(1024)
            payload = json.loads(raw_data.decode("utf-8"))
            latest_coords = (int(payload["x"]), int(payload["y"]))
        except BlockingIOError:
            # No more packets waiting in the buffer
            break
        except (KeyError, ValueError):
            continue
    return latest_coords


def _is_point_in_rect(x: int, y: int, rect: tuple[int, int, int, int]) -> bool:
    """Returns True if point (x, y) lies inside rectangle (x1, y1, x2, y2)."""
    x1, y1, x2, y2 = rect
    return x1 <= x <= x2 and y1 <= y <= y2


def _load_slide_images(max_width: int, max_height: int) -> list[Any]:
    """Loads slide images from disk; returns None entries for missing files."""
    loaded_images: list[Any] = []
    for filename in SLIDE_FILENAMES:
        file_path = IMAGES_DIR / filename
        if not file_path.exists():
            loaded_images.append(None)
            continue
        
        img = Image.open(file_path)
        img.thumbnail((max_width, max_height), Image.Resampling.LANCZOS)
        loaded_images.append(ImageTk.PhotoImage(img))
        
    return loaded_images


def _build_button_layout(screen_w: int, screen_h: int) -> dict[str, tuple[int, int, int, int]]:
    """Computes bounding boxes (x1, y1, x2, y2) for the navigation buttons."""
    btn_w = 220
    btn_h = 110
    margin = 40
    y2 = screen_h - margin
    y1 = y2 - btn_h

    return {
        "prev": (margin, y1, margin + btn_w, y2),
        "next": (screen_w - margin - btn_w, y1, screen_w - margin, y2),
    }


def _update_dwell_state(
    state: dict[str, Any],
    gaze_x: int,
    gaze_y: int,
    buttons: dict[str, tuple[int, int, int, int]],
    now: float,
) -> str | None:
    """Updates dwell timer and returns the triggered button name, if threshold is reached."""
    if now < state["cooldown_until"]:
        state["active_button"] = None
        state["dwell_start"] = None
        state["dwell_progress"] = 0.0
        return None

    hovered_button: str | None = None
    for name, rect in buttons.items():
        if _is_point_in_rect(gaze_x, gaze_y, rect):
            hovered_button = name
            break

    if hovered_button is None:
        state["active_button"] = None
        state["dwell_start"] = None
        state["dwell_progress"] = 0.0
        return None

    if state["active_button"] != hovered_button:
        state["active_button"] = hovered_button
        state["dwell_start"] = now
        state["dwell_progress"] = 0.0
        return None

    elapsed = now - state["dwell_start"]
    state["dwell_progress"] = min(1.0, elapsed / DWELL_THRESHOLD_SEC)

    if elapsed >= DWELL_THRESHOLD_SEC:
        state["active_button"] = None
        state["dwell_start"] = None
        state["dwell_progress"] = 0.0
        state["cooldown_until"] = now + COOLDOWN_SEC
        return hovered_button

    return None


def _render_slide(
    canvas: tk.Canvas,
    slide_index: int,
    slides: list[Any],
    screen_w: int,
    screen_h: int,
) -> None:
    """Draws the current slide image or a placeholder if the image file is missing."""
    
    canvas.delete("slide")
    center_x = screen_w // 2
    center_y = int(screen_h * 0.44)

    image = slides[slide_index]
    if image is not None:
        canvas.create_image(center_x, center_y, image=image, tags="slide")
    else:
        box_w = int(screen_w * 0.75)
        box_h = int(screen_h * 0.68)
        canvas.create_rectangle(
            center_x - box_w // 2,
            center_y - box_h // 2,
            center_x + box_w // 2,
            center_y + box_h // 2,
            fill="#2b2b2b",
            outline="#666666",
            width=3,
            tags="slide",
        )
        canvas.create_text(
            center_x,
            center_y - 20,
            text=f"Instruction Step {slide_index + 1} / {len(slides)}",
            fill="#ffffff",
            font=(FONT, 36, "bold"),
            tags="slide",
        )
        canvas.create_text(
            center_x,
            center_y + 40,
            text=f"(Place '{SLIDE_FILENAMES[slide_index]}' in demo_client/images/ to display image)",
            fill="#aaaaaa",
            font=(FONT, 14),
            tags="slide",
        )


def _render_buttons(
    canvas: tk.Canvas,
    buttons: dict[str, tuple[int, int, int, int]],
    active_button: str | None,
    dwell_progress: float,
) -> None:
    """Draws navigation buttons and the dwell-time progress fill."""
    canvas.delete("buttons")
    labels = {"prev": "< PREV", "next": "NEXT >"}

    for name, (x1, y1, x2, y2) in buttons.items():
        is_active = name == active_button
        fill_color = "#3a4f66" if is_active else "#2d2d2d"
        outline_color = "#4fc3f7" if is_active else "#888888"

        canvas.create_rectangle(
            x1, y1, x2, y2,
            fill=fill_color,
            outline=outline_color,
            width=3,
            tags="buttons",
        )

        # Draw dwell progress bar along the bottom of the hovered button
        if is_active and dwell_progress > 0.0:
            bar_height = 14
            bar_width = int((x2 - x1) * dwell_progress)
            canvas.create_rectangle(
                x1, y2 - bar_height, x1 + bar_width, y2,
                fill="#4fc3f7",
                outline="",
                tags="buttons",
            )

        canvas.create_text(
            (x1 + x2) // 2,
            (y1 + y2) // 2,
            text=labels[name],
            fill="#ffffff",
            font=(FONT, 24, "bold"),
            tags="buttons",
        )


def _render_gaze_cursor(canvas: tk.Canvas, gaze_x: int, gaze_y: int) -> None:
    """Draws the gaze indicator dot and coordinate readout."""
    canvas.delete("gaze")
    r = GAZE_RADIUS_PX
    canvas.create_oval(
        gaze_x - r, gaze_y - r, gaze_x + r, gaze_y + r,
        fill="#ff3b30",
        outline="#ffffff",
        width=2,
        tags="gaze",
    )
    canvas.create_text(
        20, 20,
        anchor="nw",
        text=f"Gaze: ({gaze_x:4d}, {gaze_y:4d})  |  Press ESC to exit",
        fill="#cccccc",
        font=("Consolas", 14),
        tags="gaze",
    )



if __name__ == "__main__":
    run_gui_viewer()