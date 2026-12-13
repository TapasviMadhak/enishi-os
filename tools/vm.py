#!/usr/bin/env python3
"""Drive the test VM from tools/test-iso.sh through QEMU's QMP socket.

    vm.py shot out.png          screenshot (PNG)
    vm.py key meta_l z          press keys together (QEMU qcode names: meta_l, shift, ret, esc, a…)
    vm.py type "hello"          type text
    vm.py click X Y [W H]       left click at screen pixel X,Y (screen size W×H, default 1280×800)
"""
import json
import os
import socket
import subprocess
import sys
import tempfile
import time

SOCK = os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/tmp"), "enishi-vm", "qmp.sock")


def qmp(*cmds):
    s = socket.socket(socket.AF_UNIX)
    s.connect(SOCK)
    f = s.makefile("rw")
    f.readline()

    def send(c):
        f.write(json.dumps(c) + "\n")
        f.flush()
        while True:
            r = json.loads(f.readline())
            if "return" in r or "error" in r:
                if "error" in r:
                    print(r["error"], file=sys.stderr)
                return r
    send({"execute": "qmp_capabilities"})
    out = [send(c) for c in cmds]
    s.close()
    return out


def key(*names):
    keys = [{"type": "qcode", "data": n} for n in names]
    qmp({"execute": "send-key", "arguments": {"keys": keys, "hold-time": 80}})


SHIFTED = {'"': "apostrophe", "!": "1", "@": "2", "#": "3", "$": "4", "%": "5", "^": "6", "&": "7", "*": "8",
           "(": "9", ")": "0", "_": "minus", "+": "equal", "{": "bracket_left", "}": "bracket_right",
           ":": "semicolon", "<": "comma", ">": "dot", "?": "slash", "|": "backslash", "~": "grave_accent"}
PLAIN = {" ": "spc", "-": "minus", "=": "equal", "[": "bracket_left", "]": "bracket_right", ";": "semicolon",
         "'": "apostrophe", ",": "comma", ".": "dot", "/": "slash", "\\": "backslash", "`": "grave_accent", "\n": "ret"}


def type_text(t):
    for ch in t:
        if ch.isupper():
            key("shift", ch.lower())
        elif ch in SHIFTED:
            key("shift", SHIFTED[ch])
        elif ch in PLAIN:
            key(PLAIN[ch])
        else:
            key(ch)
        time.sleep(0.12)  # wait out the 80 ms hold, or keys overlap and stick


def click(x, y, w=1280, h=800):
    ev = lambda axis, v: {"type": "abs", "data": {"axis": axis, "value": int(v * 32767)}}  # noqa: E731
    btn = lambda down: {"type": "btn", "data": {"down": down, "button": "left"}}  # noqa: E731
    qmp({"execute": "input-send-event", "arguments": {"events": [ev("x", x / w), ev("y", y / h)]}})
    time.sleep(0.15)
    qmp({"execute": "input-send-event", "arguments": {"events": [btn(True)]}})
    time.sleep(0.08)
    qmp({"execute": "input-send-event", "arguments": {"events": [btn(False)]}})


def shot(path):
    tmp = tempfile.mktemp(suffix=".ppm")
    qmp({"execute": "screendump", "arguments": {"filename": tmp}})
    subprocess.run(["magick", tmp, path], check=True)
    os.unlink(tmp)


def run(command, timeout=120):
    """Run a shell command as root inside the VM (needs qemu-guest-agent) and return its output."""
    import base64, json, socket
    path = os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/tmp"), "enishi-vm", "qga.sock")

    def call(req):
        with socket.socket(socket.AF_UNIX) as s:
            s.connect(path)
            s.settimeout(30)
            s.sendall(json.dumps(req).encode() + b"\n")
            buf = b""
            while not buf.endswith(b"\n"):
                buf += s.recv(65536)
        r = json.loads(buf)
        if "error" in r:
            raise SystemExit(r["error"])
        return r["return"]

    pid = call({"execute": "guest-exec", "arguments": {"path": "/bin/bash", "arg": ["-c", command],
                                                       "capture-output": True}})["pid"]
    end = time.time() + timeout
    while time.time() < end:
        st = call({"execute": "guest-exec-status", "arguments": {"pid": pid}})
        if st["exited"]:
            out = base64.b64decode(st.get("out-data", "")).decode(errors="replace")
            err = base64.b64decode(st.get("err-data", "")).decode(errors="replace")
            return st.get("exitcode", -1), out + err
        time.sleep(0.5)
    return -1, "timeout"


if __name__ == "__main__":
    cmd, args = sys.argv[1], sys.argv[2:]
    if cmd == "shot":
        shot(args[0])
    elif cmd == "key":
        key(*args)
    elif cmd == "type":
        type_text(" ".join(args))
    elif cmd == "run":
        code, out = run(" ".join(args))
        print(out, end="")
        sys.exit(code)
    elif cmd == "click":
        click(*map(float, args))
    else:
        print(__doc__)
