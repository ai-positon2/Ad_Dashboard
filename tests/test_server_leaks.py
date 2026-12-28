"""The server must not run out of processes or threads: Chromium's left-over helpers are cleared after each build, and a silent connection is dropped."""
import http.server
import os
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import main  # noqa: E402


def fake_children(monkeypatch, answers):
    """os.waitpid giving these answers in turn (an exception is raised)."""
    left = list(answers)

    def waitpid(pid, flags):
        assert (pid, flags) == (-1, 1)
        a = left.pop(0)
        if isinstance(a, Exception):
            raise a
        return a, 0
    monkeypatch.setattr(os, "WNOHANG", 1, raising=False)
    monkeypatch.setattr(os, "waitpid", waitpid)
    return left


def test_every_finished_process_is_cleared_and_running_ones_are_left(monkeypatch):
    left = fake_children(monkeypatch, [11, 12, 13, 0])
    assert main.reap_orphans() == 3 and not left


def test_nothing_to_clear(monkeypatch):
    fake_children(monkeypatch, [ChildProcessError()])
    assert main.reap_orphans() == 0


def test_does_nothing_on_windows(monkeypatch):
    monkeypatch.delattr(os, "WNOHANG", raising=False)
    assert main.reap_orphans() == 0


def test_cleared_after_each_build_and_never_during_one(monkeypatch):
    log = []

    class Stop(Exception):
        pass

    class FakeSite:
        next_build = 0.0

        def __init__(self, key):
            self.key, self.rebuild_now = key, threading.Event()

        def schedule_first_build(self):
            pass

        def run_build(self):
            log.append(f"start {self.key}")
            log.append(f"end {self.key}")

    def stop(_seconds):
        raise Stop
    monkeypatch.setattr(main, "SITES", [FakeSite("a"), FakeSite("b")])
    monkeypatch.setattr(main, "reap_orphans", lambda: log.append("clear"))
    monkeypatch.setattr(main.wake, "wait", stop)
    with pytest.raises(Stop):
        main.rebuild_loop()
    assert log == ["start a", "end a", "clear", "start b", "end b", "clear", "clear"]


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="needs Linux process handling")
def test_real_orphans_are_cleared_on_linux():
    code = ("import ctypes, os, subprocess, sys, time; sys.path.insert(0, sys.argv[1]); import main\n"
            "assert ctypes.CDLL(None).prctl(36, 1, 0, 0, 0) == 0\n"  # orphans come to this process, as they do to process 1 in the container
            "[subprocess.run(['sh', '-c', 'sleep 0.2 &']) for _ in range(5)]; time.sleep(1)\n"
            "print(main.reap_orphans(), main.reap_orphans(), subprocess.run(['sh', '-c', 'exit 3']).returncode)")
    p = subprocess.run([sys.executable, "-c", code, str(Path(main.__file__).parent)], capture_output=True, text=True, timeout=60)
    assert p.stdout.split() == ["5", "0", "3"], p.stderr


def test_a_silent_connection_gives_its_thread_back(monkeypatch):
    assert 60 <= main.Handler.timeout <= 600
    monkeypatch.setattr(main.Handler, "timeout", 0.5)
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), main.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    before = threading.active_count()
    quiet = [socket.create_connection(server.server_address) for _ in range(10)]
    try:
        time.sleep(0.2)
        assert threading.active_count() == before + 10
        end = time.time() + 10
        while threading.active_count() > before and time.time() < end:
            time.sleep(0.1)
        assert threading.active_count() == before
    finally:
        for s in quiet:
            s.close()
        server.shutdown()
        server.server_close()
