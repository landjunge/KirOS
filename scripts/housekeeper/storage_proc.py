"""One local read-only Linux inquiry over a maintenance-supplied socketpair.

No socket listener, elevation, service or persistent permit. The authorized parent
owns its private endpoint and chooses the base path. The client never supplies it.
"""

import hashlib
import os
import re
import secrets
import socket
import struct
from pathlib import Path


def busy(path):
    raw = os.fsencode(path)
    incomplete = False
    for proc in Path("/proc").iterdir():
        if not proc.name.isdecimal():
            continue
        try:
            if raw in (proc / "maps").read_bytes() or raw in (proc / "cmdline").read_bytes():
                return True
            for item in (proc / "cwd", proc / "exe", *(proc / "fd").iterdir()):
                try:
                    if raw in os.fsencode(os.readlink(item)):
                        return True
                except FileNotFoundError:
                    if item.name in ("cwd", "exe") and (proc / "cmdline").read_bytes():
                        return True
        except PermissionError:
            # Keep looking for a definite veto. A partial scan can never grant clearance.
            incomplete = True
        except (FileNotFoundError, ProcessLookupError):
            if proc.exists():
                return True
    if incomplete:
        raise PermissionError("process_inventory_incomplete")
    return False


def scope(path):
    return hashlib.sha256(os.fsencode(path)).hexdigest().encode()


def answer_once(channel, home):
    """For an independently verified maintenance caller. Never import client code here."""
    request = channel.recv(256)
    if not request:
        return False
    if not re.fullmatch(rb"[0-9a-f]{32}:[0-9a-f]{32}:[0-9a-f]{64}", request):
        raise ValueError("invalid_request")
    target = home / ".local/state/kiros/housekeeper/.storage-v1/objects" / request[:32].decode()
    if request.split(b":")[-1] != scope(target):
        raise ValueError("wrong_scope")
    channel.sendall(request + (b":busy" if busy(target) else b":clear"))
    return True


def checked(path):
    # Even a complete-looking unprivileged /proc can hide other users (hidepid).
    # A visible hit vetoes immediately. Only an all-user privileged scan may clear.
    try:
        if busy(path):
            return True
        if os.geteuid() == 0:
            return False
    except PermissionError:
        pass
    inherited = os.environ.get("KIROS_STORAGE_PROBE_FD", "")
    if not inherited.isdecimal():
        raise ValueError("process_inventory_incomplete")
    expected = Path.home() / ".local/state/kiros/housekeeper/.storage-v1/objects"
    if path.parent != expected or not re.fullmatch("[0-9a-f]{32}", path.name):
        raise ValueError("process_scope")
    with socket.socket(fileno=os.dup(int(inherited))) as channel:
        if channel.family != socket.AF_UNIX or channel.type != socket.SOCK_SEQPACKET:
            raise ValueError("invalid_probe")
        channel.settimeout(15)
        channel.setsockopt(socket.SOL_SOCKET, socket.SO_PASSCRED, 1)
        nonce = path.name.encode() + b":" + secrets.token_hex(16).encode() + b":" + scope(path)
        channel.sendall(nonce)
        payload, aux, flags, _ = channel.recvmsg(256, socket.CMSG_SPACE(12))
        if flags or len(aux) != 1 or aux[0][:2] != (socket.SOL_SOCKET, socket.SCM_CREDENTIALS):
            raise ValueError("missing_peer")
        pid, uid, _ = struct.unpack("3i", aux[0][2])
        if uid != 0 or pid <= 0 or payload not in (nonce + b":busy", nonce + b":clear"):
            raise ValueError("untrusted_probe")
        return payload != nonce + b":clear"
