import json
import socket


def run_receiver(ip: str = "127.0.0.1", port: int = 5005) -> None:
    """Listens for JSON-formatted gaze coordinates over UDP."""
    udp_socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    udp_socket.bind((ip, port))
    print(f"UDP client listening on {ip}:{port}")

    try:
        while True:
            raw_data, _ = udp_socket.recvfrom(1024)
            coords = json.loads(raw_data.decode("utf-8"))
            print(f"Received gaze -> X: {coords['x']:4d}, Y: {coords['y']:4d}")
    except KeyboardInterrupt:
        print("UDP client stopped.")
    finally:
        udp_socket.close()


if __name__ == "__main__":
    run_receiver()