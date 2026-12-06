import math
import random
import time
import msgpack
import zmq
import threading
from typing import Any

def run_mock_stream(
    remote_port: int = 50020,
    pub_port: int = 50021,
    surface_name: str = "monitor",
    frequency_hz: int = 120,
    noise_std: float = 0.01,
    out_of_surface_prob: float = 0.05,
    low_confidence_prob: float = 0.05,
) -> None:
    """
    Publishes simulated Pupil Capture Surface Tracker data over ZeroMQ.

    Args:
        remote_port: Local TCP port to bind the ZMQ REP socket.
        pub_port: Local TCP port to bind the ZMQ PUB socket.
        surface_name: Target surface identifier used in the ZMQ topic.
        frequency_hz: Publishing rate in Hz.
        noise_std: Standard deviation of Gaussian noise added to coordinates (0.0 disables noise).
        out_of_surface_prob: Probability [0.0, 1.0] of generating an out-of-surface gaze sample.
        low_confidence_prob: Probability [0.0, 1.0] of generating a low-confidence sample.
    """
    context, pub_socket = _create_pub_socket(pub_port)
    stop_event = threading.Event()
    remote_thread = threading.Thread(
        target=_serve_pupil_remote,
        args=(context, remote_port, pub_port, stop_event),
        daemon=True,
    )
    remote_thread.start()
    
    topic = f"surfaces.{surface_name}".encode("utf-8")
    interval_sec = 1.0 / frequency_hz
    angle = 0.0

    print(
        f"Mock Pupil stream started (Remote: {remote_port}, PUB: {pub_port}, "
        f"topic: surfaces.{surface_name})"
    )

    try:
        while True:
            now = time.perf_counter()
            gaze_sample = _generate_gaze_sample(
                angle=angle,
                noise_std=noise_std,
                out_of_surface_prob=out_of_surface_prob,
                low_confidence_prob=low_confidence_prob,
                timestamp=now,
            )
            payload = _build_surface_payload(surface_name, gaze_sample, now)

            pub_socket.send_multipart([topic, msgpack.dumps(payload)])
            angle += 0.05
            time.sleep(interval_sec)
            
    except KeyboardInterrupt:
        print("Mock stream stopped.")
    finally:
        stop_event.set()
        remote_thread.join(timeout=1.0)
        pub_socket.close()
        context.term()
        
def _serve_pupil_remote(
    context: zmq.Context,
    remote_port: int,
    pub_port: int,
    stop_event: threading.Event,
) -> None:
    """Emulates Pupil Remote REQ/REP handshake by returning the PUB port."""
    rep_socket = context.socket(zmq.REP)
    rep_socket.setsockopt(zmq.RCVTIMEO, 200)
    rep_socket.bind(f"tcp://127.0.0.1:{remote_port}")

    try:
        while not stop_event.is_set():
            try:
                request = rep_socket.recv_string()
            except zmq.Again:
                continue

            if request == "SUB_PORT":
                rep_socket.send_string(str(pub_port))
            else:
                rep_socket.send_string("OK")
    finally:
        rep_socket.close()
        
def _create_pub_socket(port: int) -> tuple[zmq.Context, zmq.Socket]:
    """Creates and binds a local ZeroMQ PUB socket."""
    context = zmq.Context()
    pub_socket = context.socket(zmq.PUB)
    pub_socket.bind(f"tcp://127.0.0.1:{port}")
    return context, pub_socket

def _generate_gaze_sample(
    angle: float,
    noise_std: float,
    out_of_surface_prob: float,
    low_confidence_prob: float,
    timestamp: float,
) -> dict[str, Any]:
    """Generates a single simulated gaze point with optional noise and anomalies."""
    # Base circular gaze movement in normalized [0, 1] space
    norm_x = 0.5 + 0.3 * math.cos(angle)
    norm_y = 0.5 + 0.3 * math.sin(angle)

    if noise_std > 0.0:
        norm_x += random.gauss(0.0, noise_std)
        norm_y += random.gauss(0.0, noise_std)

    on_surface = True
    if random.random() < out_of_surface_prob:
        on_surface = False
        norm_x = random.choice([-0.2, 1.2])
        norm_y = random.choice([-0.2, 1.2])

    confidence = 0.95
    if random.random() < low_confidence_prob:
        confidence = round(random.uniform(0.0, 0.5), 2)

    return {
        "norm_pos": [norm_x, norm_y],
        "confidence": confidence,
        "on_surf": on_surface,
        "timestamp": timestamp,
    }
    
def _build_surface_payload(
    surface_name: str,
    gaze_sample: dict[str, Any],
    timestamp: float,
) -> dict[str, Any]:
    """Wraps a gaze sample into the Pupil Capture Surface Tracker message schema."""
    return {
        "name": surface_name,
        "timestamp": timestamp,
        "gaze_on_surfaces": [gaze_sample],
    }


if __name__ == "__main__":
    run_mock_stream(
        noise_std=0.01,
        out_of_surface_prob=0.05,
        low_confidence_prob=0.05,
    )