"""월급 탈출 게임 서버.

실행:  uvicorn server:app --host 0.0.0.0 --port 8000   (money-game 폴더에서)

방은 서버 메모리에만 있다. 서버를 다시 켜면 진행 중인 방은 사라진다.
"""
from __future__ import annotations

import asyncio
import contextlib
import secrets
import time
from pathlib import Path

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from game import data as D
from game.engine import GameError, Room

STATIC = Path(__file__).parent / "static"
ROOM_IDLE_SECONDS = 6 * 3600
MAX_ROOMS = 500
CODE_LETTERS = "ABCDEFGHJKLMNPQRSTUVWXYZ"  # I, O 제외 (1, 0과 헷갈림)

rooms: dict[str, Room] = {}
sockets: dict[str, dict[str, set[WebSocket]]] = {}   # code → player_id → 소켓들


async def _cleanup_loop():
    while True:
        await asyncio.sleep(600)
        now = time.time()
        for code in [c for c, r in rooms.items() if now - r.touched > ROOM_IDLE_SECONDS]:
            for socks in sockets.pop(code, {}).values():
                for ws in socks:
                    with contextlib.suppress(Exception):
                        await ws.close()
            rooms.pop(code, None)


@contextlib.asynccontextmanager
async def lifespan(app):
    task = asyncio.create_task(_cleanup_loop())
    yield
    task.cancel()


app = FastAPI(title="월급 탈출", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/api/meta")
def meta():
    """화면에서 쓰는 고정 데이터 (보드, 꿈, 종목 이름)."""
    return {
        "ratBoard": D.RAT_BOARD, "spaceNames": D.SPACE_NAMES, "fastBoard": D.FAST_BOARD,
        "dreams": D.DREAMS, "stocks": D.STOCKS, "loanNames": D.LOAN_NAMES, "kindNames": D.KIND_NAMES,
        "bankUnit": D.BANK_UNIT, "bankRate": D.BANK_RATE, "fastGoal": D.FAST_GOAL,
        "fastMultiplier": D.FAST_MULTIPLIER,
    }


class NameIn(BaseModel):
    name: str


def _new_code() -> str:
    for _ in range(100):
        code = "".join(secrets.choice(CODE_LETTERS) for _ in range(4))
        if code not in rooms:
            return code
    raise HTTPException(503, "방을 만들 수 없어요. 잠시 뒤 다시 해 보세요.")


@app.post("/api/rooms")
def create_room(body: NameIn):
    if len(rooms) >= MAX_ROOMS:
        raise HTTPException(503, "서버에 방이 너무 많아요. 잠시 뒤 다시 해 보세요.")
    room = Room(_new_code())
    try:
        p = room.add_player(body.name)
    except GameError as e:
        raise HTTPException(400, str(e))
    rooms[room.code] = room
    return {"code": room.code, "playerId": p["id"], "token": p["token"]}


@app.post("/api/rooms/{code}/join")
async def join_room(code: str, body: NameIn):
    room = rooms.get(code.upper())
    if room is None:
        raise HTTPException(404, "그런 방이 없어요. 방 코드를 확인하세요.")
    try:
        p = room.add_player(body.name)
    except GameError as e:
        raise HTTPException(400, str(e))
    room.version += 1
    await broadcast(room)
    return {"code": room.code, "playerId": p["id"], "token": p["token"]}


async def broadcast(room: Room):
    state = room.state()
    recipients = [(pid, ws) for pid, conns in sockets.get(room.code, {}).items() for ws in conns]
    for pid, ws in recipients:
        try:
            await ws.send_json({"type": "state", "you": pid, "state": state})
        except Exception:
            conns = sockets.get(room.code, {}).get(pid)
            if conns is not None:
                conns.discard(ws)


def _set_connected(room: Room, pid: str):
    conns = sockets.get(room.code, {}).get(pid)
    for p in room.players:
        if p["id"] == pid:
            p["connected"] = bool(conns)


@app.websocket("/ws/{code}")
async def ws_endpoint(ws: WebSocket, code: str, token: str = ""):
    await ws.accept()
    room = rooms.get(code.upper())
    player = room.by_token(token) if room else None
    if player is None:
        await ws.send_json({"type": "gone", "message": "방이 없거나 참가 정보가 없어요. 처음 화면으로 돌아갑니다."})
        await ws.close()
        return
    pid = player["id"]
    sockets.setdefault(room.code, {}).setdefault(pid, set()).add(ws)
    _set_connected(room, pid)
    room.touched = time.time()
    await broadcast(room)
    try:
        while True:
            msg = await ws.receive_json()
            if not isinstance(msg, dict):
                continue
            if msg.get("type") == "ping":
                await ws.send_json({"type": "pong"})
                continue
            if not any(p["id"] == pid for p in room.players):
                await ws.send_json({"type": "gone", "message": "방에서 나가게 되었어요."})
                break
            try:
                room.act(pid, msg)
            except GameError as e:
                await ws.send_json({"type": "error", "message": str(e)})
                continue
            # 내보낸 사람의 연결 끊기
            for gone in set(sockets.get(room.code, {})) - {p["id"] for p in room.players}:
                for s in sockets[room.code].pop(gone):
                    with contextlib.suppress(Exception):
                        await s.send_json({"type": "gone", "message": "방장이 방에서 내보냈어요."})
                        await s.close()
            await broadcast(room)
    except (WebSocketDisconnect, RuntimeError, ValueError):
        pass
    finally:
        conns = sockets.get(room.code, {}).get(pid)
        if conns is not None:
            conns.discard(ws)
        if room.code in rooms:
            _set_connected(room, pid)
            await broadcast(room)
