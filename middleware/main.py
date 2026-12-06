import csv
import json
import socket
import time
from typing import Any
import msgpack
import zmq
from datetime import datetime
from pathlib import Path


SCREEN_WIDTH = 1920
SCREEN_HEIGHT = 1080
CONFIDENCE_THRESHOLD = 0.6

ZMQ_PORT = 50020
SURFACE_NAME = "monitor"
UDP_IP = "127.0.0.1"
UDP_PORT = 5005
LOGS_DIR = Path(__file__).resolve().parent.parent / "logs"
USE_PUPIL_REMOTE = True  # True for real Pupil Capture, False for mock_pupil_stream.py

def run_middleware() -> None:
    """Subscribes to Pupil ZMQ stream, transforms coordinates, and broadcasts via UDP."""
    latency_csv_path = _build_latency_log_path(LOGS_DIR)
    context, sub_socket = _create_sub_socket(ZMQ_PORT, SURFACE_NAME)
    udp_socket = _create_udp_socket()

    print(f"Middleware listening on ZMQ port {ZMQ_PORT}, forwarding to UDP {UDP_IP}:{UDP_PORT}")

    sample_index = 0
    with open(latency_csv_path, mode="w", newline="", encoding="utf-8") as csv_file:
        writer = csv.writer(csv_file)
        writer.writerow(["sample", "latency_ms"])

        try:
            while True:
                _, raw_message = sub_socket.recv_multipart()
                start_time = time.perf_counter()

                data = msgpack.loads(raw_message, raw=False)
                gaze_points = data.get("gaze_on_surfaces", [])

                for gaze in gaze_points:
                    if not _is_valid_gaze(gaze, CONFIDENCE_THRESHOLD):
                        continue

                    norm_x, norm_y = gaze["norm_pos"]
                    px_x, px_y = _map_to_screen(norm_x, norm_y, SCREEN_WIDTH, SCREEN_HEIGHT)
                    timestamp = gaze.get("timestamp", time.perf_counter())

                    _send_udp_packet(udp_socket, UDP_IP, UDP_PORT, px_x, px_y, timestamp)

                    latency_ms = (time.perf_counter() - start_time) * 1000.0
                    sample_index += 1
                    writer.writerow([sample_index, f"{latency_ms:.4f}"])
        except KeyboardInterrupt:
            print(f"Middleware stopped. Logged {sample_index} samples to {latency_csv_path}.")
        finally:
            sub_socket.close()
            udp_socket.close()
            context.term()
            
def _build_latency_log_path(logs_dir: Path) -> Path:
    """Creates the logs directory if needed and returns a timestamped CSV file path."""
    logs_dir.mkdir(parents=True, exist_ok=True)
    timestamp_str = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    return logs_dir / f"latency_log_{timestamp_str}.csv"

def _create_sub_socket(
    port: int,
    surface_name: str,
    use_pupil_remote: bool = USE_PUPIL_REMOTE,
) -> tuple[zmq.Context, zmq.Socket]:
    """Creates a ZeroMQ SUB socket, optionally querying Pupil Remote for the dynamic SUB port."""
    context = zmq.Context()

    if use_pupil_remote:
        req_socket = context.socket(zmq.REQ)
        req_socket.connect(f"tcp://127.0.0.1:{port}")
        req_socket.send_string("SUB_PORT")
        sub_port = req_socket.recv_string()
        req_socket.close()
    else:
        sub_port = str(port)

    sub_socket = context.socket(zmq.SUB)
    sub_socket.connect(f"tcp://127.0.0.1:{sub_port}")
    sub_socket.setsockopt_string(zmq.SUBSCRIBE, f"surfaces.{surface_name}")
    return context, sub_socket

def _create_udp_socket() -> socket.socket:
    """Creates an IPv4 UDP socket for broadcasting coordinates."""
    return socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

def _is_valid_gaze(gaze: dict[str, Any], confidence_threshold: float) -> bool:
    """Returns True if the gaze point is on the surface and meets the confidence threshold."""
    if not gaze.get("on_surface", False):
        return False
    if gaze.get("confidence", 0.0) < confidence_threshold:
        return False
    return True

def _map_to_screen(norm_x: float, norm_y: float, width: int, height: int) -> tuple[int, int]:
    """Maps normalized Pupil coordinates [0, 1] (bottom-left origin) to screen pixels (top-left origin)."""
    pixel_x = int(round(norm_x * width))
    pixel_y = int(round((1.0 - norm_y) * height))

    # Clamp values to valid screen boundaries [0, width-1] and [0, height-1]
    pixel_x = max(0, min(width - 1, pixel_x))
    pixel_y = max(0, min(height - 1, pixel_y))
    return pixel_x, pixel_y

def _send_udp_packet(
    udp_socket: socket.socket,
    ip: str,
    port: int,
    pixel_x: int,
    pixel_y: int,
    timestamp: float,
) -> None:
    """Serializes screen coordinates to JSON and sends them over UDP."""
    packet = {
        "x": pixel_x,
        "y": pixel_y,
        "timestamp": timestamp,
    }
    encoded_packet = json.dumps(packet).encode("utf-8")
    udp_socket.sendto(encoded_packet, (ip, port))

if __name__ == "__main__":
    run_middleware()