"""
************************************************************
            DANTE LOG LISTENER DISCORD BOT
Bot to listen to dante logs and send to discord chat

Last Updated: 2026-02-17
************************************************************
"""

import os
import time
import requests
from dotenv import load_dotenv
from pathlib import Path
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler

load_dotenv()

WEBHOOK_URL = os.getenv("WEBHOOK_URL")

# SET THIS
LOG_FOLDER = Path("/path/to/dante/logs")  # <-- change this

FILE_TO_WATCH: Path | None = None
FILE_OFFSET = 0  # byte offset into FILE_TO_WATCH


def send_to_discord(log: str):
    if not WEBHOOK_URL:
        raise RuntimeError("WEBHOOK_URL is not set. Check your .env and load_dotenv().")
    requests.post(WEBHOOK_URL, json={"content": log}, timeout=5)


def get_latest_file(folder_path: Path) -> Path | None:
    candidates = [
        f
        for f in folder_path.iterdir()
        if f.is_file() and "internal" not in f.name.lower()
    ]
    if not candidates:
        return None
    return max(candidates, key=lambda f: f.stat().st_mtime)


def split_for_discord(text: str, limit: int = 1900):
    buf = ""
    for line in text.splitlines():
        if len(buf) + len(line) + 1 > limit:
            if buf:
                yield buf
            buf = line
        else:
            buf = (buf + "\n" + line) if buf else line
    if buf:
        yield buf


def init_tail_position():
    """Start at end of file so we only send NEW logs."""
    global FILE_OFFSET
    if not FILE_TO_WATCH:
        return
    try:
        with open(FILE_TO_WATCH, "rb") as f:
            f.seek(0, os.SEEK_END)
            FILE_OFFSET = f.tell()
    except FileNotFoundError:
        FILE_OFFSET = 0


def read_new_and_send():
    """Read everything appended since last offset and send to Discord."""
    global FILE_OFFSET

    if not FILE_TO_WATCH:
        return

    try:
        size = FILE_TO_WATCH.stat().st_size
    except FileNotFoundError:
        return

    # If logs were cleared / file truncated
    if size < FILE_OFFSET:
        FILE_OFFSET = 0

    with open(FILE_TO_WATCH, "rb") as f:
        f.seek(FILE_OFFSET)
        data = f.read()
        FILE_OFFSET = f.tell()

    if not data:
        return

    text = data.decode("utf-8", errors="replace").strip()
    if not text:
        return

    for chunk in split_for_discord(text, limit=1900):
        send_to_discord(chunk)


def CHANGE(changed_file: Path):
    # Keep simple: read new bytes and send
    read_new_and_send()


def RESTART(new_file: Path):
    print(f"New file added: {new_file.name}")


class LogHandler(FileSystemEventHandler):
    def on_modified(self, event):
        if event.is_directory:
            return

        src = Path(event.src_path)

        if FILE_TO_WATCH and src == FILE_TO_WATCH:
            CHANGE(src)

    def on_created(self, event):
        global FILE_TO_WATCH
        if event.is_directory:
            return

        src = Path(event.src_path)

        if src.parent == LOG_FOLDER and "internal" not in src.name.lower():
            RESTART(src)

            # If Dante restarted and created a new log, switch to newest file
            latest = get_latest_file(LOG_FOLDER)
            if latest and latest != FILE_TO_WATCH:
                FILE_TO_WATCH = latest
                init_tail_position()  # don't spam old content in the new file


def main():
    global FILE_TO_WATCH

    if not LOG_FOLDER.exists():
        raise RuntimeError(f"LOG_FOLDER does not exist: {LOG_FOLDER}")

    FILE_TO_WATCH = get_latest_file(LOG_FOLDER)
    init_tail_position()

    print(f"Watching folder: {LOG_FOLDER}")
    print(f"Watching file: {FILE_TO_WATCH.name if FILE_TO_WATCH else '(none found)'}")

    observer = Observer()
    observer.schedule(LogHandler(), str(LOG_FOLDER), recursive=False)
    observer.start()

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        observer.stop()

    observer.join()


if __name__ == "__main__":
    main()
