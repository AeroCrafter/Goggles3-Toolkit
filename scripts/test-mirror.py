"""Round-trip synthetic JPEGs through the packaged AG3N client and decoder."""
import os
from pathlib import Path
import shutil
import socket
import struct
import subprocess
import tempfile
import threading

APP = Path(__file__).resolve().parents[1] / "dist/Goggles3 Toolkit.app/Contents"
COUNT = 12


def read_exact(conn, n):
    data = bytearray()
    while len(data) < n:
        chunk = conn.recv(n - len(data))
        if not chunk:
            raise EOFError
        data.extend(chunk)
    return data


def serve(listener, jpeg):
    conn, _ = listener.accept()
    with conn:
        conn.settimeout(5)
        assert read_exact(conn, 12) == struct.pack("<4sHHHH", b"AG3N", 0, 30, 84, 0)
        for i in range(COUNT):
            header = struct.pack("<4s7I", b"AG3N", i, 1920, 1080, len(jpeg), 0, i, 1)
            conn.sendall(header[:9])
            conn.sendall(header[9:] + jpeg)


def main():
    fixture = subprocess.check_output([
        "ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=1920x1080",
        "-frames:v", "1", "-c:v", "mjpeg", "-f", "mjpeg", "pipe:1"
    ])
    with tempfile.TemporaryDirectory() as directory, socket.socket() as listener:
        root = Path(directory)
        (root / "MacOS").mkdir()
        (root / "Resources/analog").mkdir(parents=True)
        adb = root / "Resources/analog/adb"
        adb.write_text("""#!/bin/sh
case "$*" in
  'devices -l') echo "mock device usb:1-1 product:$MODEL transport_id:12" ;;
  '-t 12 forward tcp:0 tcp:5900') echo "$PORT" ;;
  "-t 12 forward --remove tcp:$PORT") echo removed >> "$TRACE" ;;
  *) exit 1 ;;
esac
""")
        adb.chmod(0o755)
        listener.bind(("127.0.0.1", 0))
        listener.settimeout(5)
        listener.listen()
        client = shutil.copy2(APP / "MacOS/goggles-mirror", root / "MacOS")
        trace = root / "events"
        for model, product in [("Goggles 3", "e3t_zv902"), ("Goggles N3", "e3t_zv300")]:
            server = threading.Thread(target=serve, args=(listener, fixture), daemon=True)
            server.start()
            env = dict(os.environ, PORT=str(listener.getsockname()[1]), MODEL=product, TRACE=str(trace))
            result = subprocess.run([client, model], env=env, capture_output=True, timeout=10)
            server.join(6)
            # The simulated peer deliberately hangs up after COUNT frames.
            assert result.returncode == 7 and result.stdout == fixture * COUNT, result.stderr
            assert trace.read_text() == "removed\n"
            trace.unlink()
            output = subprocess.check_output([
                APP / "MacOS/g3-video-decoder", "-hide_banner", "-loglevel", "error",
                "-nostdin", "-flags2", "+showall", "-threads", "2", "-probesize", "65536",
                "-analyzeduration", "0", "-f", "mjpeg", "-i", "pipe:0", "-an",
                "-vf", "scale=1920:1080", "-pix_fmt", "bgra", "-fps_mode", "passthrough",
                "-f", "rawvideo", "pipe:1"
            ], input=result.stdout, timeout=15)
            assert len(output) == COUNT * 1920 * 1080 * 4
            print(model, COUNT, "frames decoded, temporary forward removed")


if __name__ == "__main__":
    main()
