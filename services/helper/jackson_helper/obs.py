"""Starts and stops OBS, one copy per screen, through its own remote control (obs-websocket 5).

Protocol (github.com/obsproject/obs-websocket, docs/generated/protocol.md): the server says
Hello (op 0) with a salt and challenge; Identify (op 1) answers with
base64(sha256(base64(sha256(password + salt)) + challenge)); Identified is op 2; requests are
op 6 and their answers op 7."""

from __future__ import annotations

import base64
import hashlib
import json
import uuid
from contextlib import contextmanager


class ObsError(Exception):
    pass


def answer(password: str, salt: str, challenge: str) -> str:
    def h(s: str) -> str:
        return base64.b64encode(hashlib.sha256(s.encode()).digest()).decode()
    return h(h(password + salt) + challenge)


class Obs:
    def __init__(self, port: int, password: str, host: str = "127.0.0.1", connect=None):
        import websocket

        self.port = port
        try:
            self.ws = (connect or websocket.create_connection)(f"ws://{host}:{port}", timeout=5)
        except OSError as e:
            raise ObsError(f"OBS isn't open on port {port}") from e
        hello = json.loads(self.ws.recv())["d"]
        d: dict = {"rpcVersion": 1, "eventSubscriptions": 0}
        if hello.get("authentication"):
            a = hello["authentication"]
            d["authentication"] = answer(password, a["salt"], a["challenge"])
        self.ws.send(json.dumps({"op": 1, "d": d}))
        try:
            ok = json.loads(self.ws.recv() or "{}").get("op") == 2
        except Exception as e:  # noqa: BLE001 - OBS hangs up on a wrong password
            raise ObsError(f"OBS on port {port} refused the password") from e
        if not ok:
            raise ObsError(f"OBS on port {port} refused the password")

    def ask(self, what: str, **data) -> dict:
        rid = uuid.uuid4().hex
        self.ws.send(json.dumps({"op": 6, "d": {"requestType": what, "requestId": rid,
                                                "requestData": data}}))
        while True:
            m = json.loads(self.ws.recv())
            if m.get("op") == 7 and m["d"]["requestId"] == rid:
                st = m["d"]["requestStatus"]
                if not st["result"]:
                    raise ObsError(f"OBS on port {self.port}: {st.get('comment') or st['code']}")
                return m["d"].get("responseData") or {}

    def recording(self) -> bool:
        return bool(self.ask("GetRecordStatus")["outputActive"])

    def start(self) -> None:
        if not self.recording():
            self.ask("StartRecord")

    def stop(self) -> str | None:
        return self.ask("StopRecord").get("outputPath") if self.recording() else None

    def close(self) -> None:
        self.ws.close()


class Recorders:
    """All of them together. If one can't start, none keep running: a clip missing a screen is
    worse than hearing about it first."""

    def __init__(self, ports: list[int], password: str, make=Obs):
        self.ports, self.password, self.make = ports, password, make
        self.on = False

    @contextmanager
    def _each(self):
        open_ = []
        try:
            for p in self.ports:
                open_.append(self.make(p, self.password))
            yield open_
        finally:
            for o in open_:
                o.close()

    def start(self) -> None:
        if not self.ports:
            raise ObsError("Recording isn't set up on this computer yet")
        with self._each() as all_:
            try:
                for o in all_:
                    o.start()
            except ObsError:
                for o in all_:
                    o.stop()
                raise
        self.on = True

    def stop(self) -> list[str]:
        """Always tries every one, even after one fails."""
        files, bad = [], None
        for p in self.ports:
            try:
                o = self.make(p, self.password)
                f = o.stop()
                o.close()
                files += [f] if f else []
            except ObsError as e:
                bad = e
        self.on = False
        if bad:
            raise bad
        return files
