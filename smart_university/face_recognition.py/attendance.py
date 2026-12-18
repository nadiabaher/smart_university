"""
University Attendance - Face Recognition
----------------------------------------
Opens the laptop camera, finds every face, and:
  * known student  -> GREEN box + name (and marks them present in a CSV file)
  * unknown person -> RED box + "Stranger"

Usage:
    python attendance.py            (uses the Pics folder next to this file)
    python attendance.py --students ./Pics --camera 0 --threshold 0.40

Student photos folder - either layout works:
    Pics/
        Ahmed_Ali.jpg            -> name "Ahmed Ali"
        Sara_Mohamed_2.jpg       -> also "Sara Mohamed" (trailing number ignored)
        Omar Hassan/             -> a sub-folder per student (best: 2-5 photos each)
            1.jpg
            2.jpg

Press  Q  or  ESC  to quit.
"""

import argparse
import csv
import json
import os
import re
import sys
import threading
import time
import urllib.request
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np

# ---------------------------------------------------------------- models ----
DET_URL = ("https://github.com/opencv/opencv_zoo/raw/main/models/"
           "face_detection_yunet/face_detection_yunet_2023mar.onnx")
REC_URL = ("https://github.com/opencv/opencv_zoo/raw/main/models/"
           "face_recognition_sface/face_recognition_sface_2021dec.onnx")

BASE_DIR = Path(__file__).resolve().parent
MODELS_DIR = BASE_DIR / "models"
IMG_EXT = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}

GREEN = (0, 200, 0)
RED = (0, 0, 255)
WHITE = (255, 255, 255)


def download(url: str, path: Path) -> None:
    if path.exists() and path.stat().st_size > 0:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    print(f"Downloading model {path.name} (first run only)...")
    tmp = path.with_suffix(".part")          # only renamed when complete

    def progress(blocks, block_size, total):
        done = blocks * block_size
        if total > 0:
            pct = min(100, done * 100 // total)
            print(f"\r  {done / 1e6:5.1f} / {total / 1e6:.1f} MB  ({pct}%)", end="", flush=True)
        else:
            print(f"\r  {done / 1e6:5.1f} MB", end="", flush=True)

    try:
        urllib.request.urlretrieve(url, tmp, reporthook=progress)
        print()
        tmp.replace(path)
    except Exception as e:
        tmp.unlink(missing_ok=True)
        sys.exit(f"Could not download {path.name}: {e}\n"
                 f"Download it manually from:\n  {url}\nand put it in: {MODELS_DIR}")


def load_models(det_score: float):
    det_path = MODELS_DIR / "face_detection_yunet_2023mar.onnx"
    rec_path = MODELS_DIR / "face_recognition_sface_2021dec.onnx"
    download(DET_URL, det_path)
    download(REC_URL, rec_path)
    detector = cv2.FaceDetectorYN.create(str(det_path), "", (320, 320),
                                         score_threshold=det_score,
                                         nms_threshold=0.3, top_k=5000)
    recognizer = cv2.FaceRecognizerSF.create(str(rec_path), "")
    return detector, recognizer


# ------------------------------------------------------------- helpers ----
def imread_any(path: Path):
    """cv2.imread fails on non-English (e.g. Arabic) paths on Windows; this doesn't."""
    data = np.fromfile(str(path), dtype=np.uint8)
    return cv2.imdecode(data, cv2.IMREAD_COLOR) if data.size else None


def detect_faces(detector, img):
    h, w = img.shape[:2]
    detector.setInputSize((w, h))
    _, faces = detector.detect(img)
    return faces if faces is not None else np.empty((0, 15), dtype=np.float32)


def embed(recognizer, img, face):
    aligned = recognizer.alignCrop(img, face)
    feat = recognizer.feature(aligned).flatten()
    return feat / (np.linalg.norm(feat) + 1e-10)


def name_from_file(stem: str) -> str:
    stem = re.sub(r"[_\-\s]*\(?\d+\)?$", "", stem)   # drop trailing _2, -3, (1)
    return stem.replace("_", " ").strip() or "Unknown"


def iter_student_images(folder: Path):
    for p in sorted(folder.iterdir()):
        if p.is_dir():
            for q in sorted(p.iterdir()):
                if q.suffix.lower() in IMG_EXT:
                    yield p.name.replace("_", " ").strip(), q
        elif p.suffix.lower() in IMG_EXT:
            yield name_from_file(p.stem), p


def enroll_students(folder: Path, detector, recognizer):
    names, feats = [], []
    for name, path in iter_student_images(folder):
        img = imread_any(path)
        if img is None:
            print(f"  [skip] cannot read {path.name}")
            continue
        # shrink very large photos - faster and detects better
        scale = 1280 / max(img.shape[:2])
        if scale < 1:
            img = cv2.resize(img, None, fx=scale, fy=scale)
        faces = detect_faces(detector, img)
        if len(faces) == 0:
            print(f"  [skip] no face found in {path.name}")
            continue
        largest = max(faces, key=lambda f: f[2] * f[3])  # use the biggest face
        names.append(name)
        feats.append(embed(recognizer, img, largest))
        print(f"  [ok]   {name:<25} <- {path.name}")
    if not feats:
        sys.exit("No usable student photos found. Check the folder path.")
    return names, np.vstack(feats)

# ------------------------------------------------------ dashboard link ----
_warned = False


def send_to_dashboard(url: str, session: str, name=None) -> None:
    """Send ONE attendance message to the Streamlit dashboard (same JSON as
    docs/PROTOCOL.md). name=None means an unknown face. Runs in a background
    thread so a slow network can never freeze the camera."""
    if not url:
        return
    recognized = name is not None
    message = {
        "module": "attendance",
        "message_type": "attendance_update",
        "data": {
            "student_id": name.replace(" ", "_") if recognized else None,
            "student_name": name,
            "recognized": recognized,
            "attendance_recorded": recognized,
            "timestamp": f"{datetime.now():%Y-%m-%d %H:%M:%S}",
            "session_id": session,
        },
    }
    body = json.dumps(message).encode("utf-8")

    def post():
        global _warned
        try:
            req = urllib.request.Request(
                url, data=body, headers={"Content-Type": "application/json"})
            urllib.request.urlopen(req, timeout=3).read()
        except Exception as e:                      # never stop the camera
            if not _warned:
                _warned = True
                print(f"  [dashboard] not reachable at {url}: {e}")

    threading.Thread(target=post, daemon=True).start()
# ---------------------------------------------------------- attendance ----
class AttendanceLog:
    def __init__(self, out_dir: Path):
        out_dir.mkdir(parents=True, exist_ok=True)
        self.path = out_dir / f"attendance_{datetime.now():%Y-%m-%d}.csv"
        self.present = set()
        if self.path.exists():                       # keep today's earlier marks
            with open(self.path, newline="", encoding="utf-8") as f:
                for row in csv.DictReader(f):
                    self.present.add(row["Name"])
        else:
            with open(self.path, "w", newline="", encoding="utf-8") as f:
                csv.writer(f).writerow(["Name", "Date", "Time"])

        def mark(self, name: str) -> bool:
                        """Returns True only the first time this student is marked today."""
        if name in self.present:
            return False
        self.present.add(name)
        now = datetime.now()
        with open(self.path, "a", newline="", encoding="utf-8") as f:
            csv.writer(f).writerow([name, f"{now:%Y-%m-%d}", f"{now:%H:%M:%S}"])
        print(f"  PRESENT: {name} at {now:%H:%M:%S}")
        return True


def draw_label(frame, x, y, w, h, text, color):
    cv2.rectangle(frame, (x, y), (x + w, y + h), color, 2)
    (tw, th), base = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, 0.6, 2)
    top = max(y - th - base - 6, 0)
    cv2.rectangle(frame, (x, top), (x + tw + 8, top + th + base + 6), color, -1)
    cv2.putText(frame, text, (x + 4, top + th + 3),
                cv2.FONT_HERSHEY_SIMPLEX, 0.6, WHITE, 2, cv2.LINE_AA)


# ---------------------------------------------------------------- main ----
def main():
    ap = argparse.ArgumentParser(description="Face-recognition attendance")
    ap.add_argument("--students", default=str(BASE_DIR / "Pics"),
                    help="folder with student photos")
    ap.add_argument("--camera", type=int, default=0, help="camera index (0 = laptop cam)")
    ap.add_argument("--threshold", type=float, default=0.363,
                    help="match threshold (cosine). Higher = stricter. Try 0.36-0.45")
    ap.add_argument("--det-score", type=float, default=0.8, help="face detection confidence")
    ap.add_argument("--out", default=str(BASE_DIR / "attendance"),
                    help="folder for attendance CSV files")
    ap.add_argument("--dashboard", default="http://127.0.0.1:8765/attendance",
                    help='dashboard address to send results to ("" = do not send)')
    ap.add_argument("--session", default="LAB_01",
                    help="session id shown on the dashboard (match SESSION_ID in config.py)")
    ap.add_argument("--save-strangers", action="store_true",
                    help="save a snapshot of strangers to ./strangers")
    args = ap.parse_args()

    students = Path(args.students)
    if not students.is_dir():
        sys.exit(f"Students folder not found: {students}")

    detector, recognizer = load_models(args.det_score)

    print(f"Loading student photos from {students} ...")
    names, known = enroll_students(students, detector, recognizer)
    total = len(set(names))
    print(f"Enrolled {total} students ({len(names)} photos).\n")

    log = AttendanceLog(Path(args.out))
    strangers_dir = BASE_DIR / "strangers"
    last_stranger_save = 0.0
    last_stranger_send = 0.0

    backend = cv2.CAP_DSHOW if os.name == "nt" else cv2.CAP_ANY
    cap = cv2.VideoCapture(args.camera, backend)
    if not cap.isOpened():
        sys.exit("Cannot open camera. Close other apps using it or try --camera 1")
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)

    print("Camera running - press Q or ESC to quit.")
    fps_t, fps = time.time(), 0.0
    while True:
        ok, frame = cap.read()
        if not ok:
            print("Camera frame not received.")
            break
        frame = cv2.flip(frame, 1)                      # mirror view

        stranger_seen = False
        for face in detect_faces(detector, frame):
            x, y, w, h = face[:4].astype(int)
            feat = embed(recognizer, frame, face)
            sims = known @ feat                          # cosine similarity to every photo
            best = int(np.argmax(sims))
            score = float(sims[best])

            if log.mark(name):                      # first time today only
                    send_to_dashboard(args.dashboard, args.session, name)
            else:
                draw_label(frame, x, y, w, h, "Stranger", RED)
                stranger_seen = True
        if stranger_seen and time.time() - last_stranger_send > 10:
            send_to_dashboard(args.dashboard, args.session, None)
            last_stranger_send = time.time()
        if stranger_seen and args.save_strangers and time.time() - last_stranger_save > 5:
            strangers_dir.mkdir(exist_ok=True)
            cv2.imwrite(str(strangers_dir / f"stranger_{datetime.now():%Y%m%d_%H%M%S}.jpg"), frame)
            last_stranger_save = time.time()

        now = time.time()
        fps = 0.9 * fps + 0.1 * (1.0 / max(now - fps_t, 1e-6))
        fps_t = now
        cv2.putText(frame, f"Present: {len(log.present)}/{total}   FPS: {fps:.0f}",
                    (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 0), 2, cv2.LINE_AA)

        cv2.imshow("University Attendance  (Q to quit)", frame)
        if cv2.waitKey(1) & 0xFF in (ord("q"), 27):
            break

    cap.release()
    cv2.destroyAllWindows()
    print(f"\nAttendance saved to: {log.path}")
    print(f"Present ({len(log.present)}/{total}): {', '.join(sorted(log.present)) or '-'}")
    absent = sorted(set(names) - log.present)
    print(f"Absent: {', '.join(absent) or '-'}")


if __name__ == "__main__":
    main()
