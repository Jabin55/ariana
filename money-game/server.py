"""월급쟁이 탈출 게임 서버.

실행:  uvicorn server:app --host 0.0.0.0 --port 8000   (money-game 폴더에서)

방은 서버 메모리에만 있다. 서버를 다시 켜면 진행 중인 방은 사라진다.
"""
from __future__ import annotations

import asyncio
import contextlib
import logging
import secrets
import time
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from game import data as D
from game.engine import GameError, Room
from game.npc import human_can_sell_market_asset, next_move

STATIC = Path(__file__).parent / "static"
ROOM_IDLE_SECONDS = 6 * 3600
SETUP_IDLE_SECONDS = 15 * 60
MAX_ROOMS = 500
CODE_LETTERS = "ABCDEFGHJKLMNPQRSTUVWXYZ"  # I, O 제외 (1, 0과 헷갈림)
NPC_MOVE_DELAY = 0.8
NPC_TRADE_DELAY = 6.0
logger = logging.getLogger(__name__)

rooms: dict[str, Room] = {}
sockets: dict[str, dict[str, set[WebSocket]]] = {}   # code → player_id → 소켓들
npc_tasks: dict[str, asyncio.Task[None]] = {}
stock_sale_tasks: dict[str, tuple[int, asyncio.Task[None]]] = {}


async def _cleanup_loop():
    while True:
        await asyncio.sleep(600)
        now = time.time()
        for code in [c for c, r in rooms.items()
                     if now - r.touched > (ROOM_IDLE_SECONDS if r.host_id else SETUP_IDLE_SECONDS)]:
            npc_task = npc_tasks.pop(code, None)
            if npc_task:
                npc_task.cancel()
            stock_sale_task = stock_sale_tasks.pop(code, None)
            if stock_sale_task:
                stock_sale_task[1].cancel()
            for socks in sockets.pop(code, {}).values():
                for ws in socks:
                    with contextlib.suppress(Exception):
                        await ws.close()
            rooms.pop(code, None)


@contextlib.asynccontextmanager
async def lifespan(app):
    task = asyncio.create_task(_cleanup_loop())
    try:
        yield
    finally:
        tasks = [task, *npc_tasks.values(), *(timer for _, timer in stock_sale_tasks.values())]
        for pending in tasks:
            pending.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


app = FastAPI(title="월급쟁이 탈출", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.middleware("http")
async def no_stale_files(request, call_next):
    """화면 파일(HTML·CSS·JS)은 브라우저가 옛 버전을 쓰지 않고 매번 새 버전인지 확인하게 한다."""
    response = await call_next(request)
    path = request.url.path
    if path == "/" or path.endswith((".html", ".css", ".js")):
        response.headers["Cache-Control"] = "no-cache"
    return response


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/api/meta")
def meta():
    """화면에서 쓰는 고정 데이터 (보드, 꿈, 직업과 종목 이름)."""
    return {
        "ratBoard": D.RAT_BOARD, "spaceNames": D.SPACE_NAMES, "fastBoard": D.FAST_BOARD,
        "dreams": D.DREAMS, "stocks": D.STOCKS, "loanNames": D.LOAN_NAMES, "kindNames": D.KIND_NAMES,
        "stockPriceRanges": D.STOCK_PRICE_RANGES, "marketOfferRanges": D.MARKET_OFFER_RANGES,
        "jobNames": [job["name"] for job in D.JOBS],
        "bankUnit": D.BANK_UNIT, "bankRate": D.BANK_RATE, "fastGoal": D.FAST_GOAL,
        "fastMultiplier": D.FAST_MULTIPLIER,
    }


class NameIn(BaseModel):
    name: str
    dream: str | None = None
    hostSetupToken: str | None = Field(default=None, max_length=64)
    spectate: bool = False   # 방을 만든 사람이 플레이하지 않고 관전 화면으로 들어올 때


class RoomSetupIn(BaseModel):
    roomName: str = Field(max_length=40)
    mode: Literal["full", "escape"]
    calc: Literal["auto", "manual"] = "auto"


def _new_code() -> str:
    for _ in range(100):
        code = "".join(secrets.choice(CODE_LETTERS) for _ in range(4))
        if code not in rooms:
            return code
    raise HTTPException(503, "방을 만들 수 없어요. 잠시 뒤 다시 해 보세요.")


def _new_room(*, name: str | None = None, mode: str = "full", calc: str = "auto") -> Room:
    if len(rooms) >= MAX_ROOMS:
        raise HTTPException(503, "서버에 방이 너무 많아요. 잠시 뒤 다시 해 보세요.")
    return Room(_new_code(), name=name, mode=mode, calc=calc)


def _find_room(code: str) -> Room:
    room = rooms.get(code.upper())
    if room is None:
        raise HTTPException(404, "그런 방이 없어요. 방 코드를 확인하세요.")
    return room


def _room_info(room: Room) -> dict:
    return {"code": room.code, "roomName": room.name, "mode": room.settings["mode"], "calc": room.settings["calc"]}


def _session_info(room: Room, player: dict) -> dict:
    return {"code": room.code, "playerId": player["id"], "token": player["token"]}


@app.post("/api/rooms/setup")
async def setup_room(body: RoomSetupIn):
    name = body.roomName.strip()
    if not name:
        raise HTTPException(400, "방 이름을 입력하세요.")
    room = _new_room(name=name, mode=body.mode, calc=body.calc)
    room.setup_token = secrets.token_urlsafe(24)
    rooms[room.code] = room
    return {**_room_info(room), "hostSetupToken": room.setup_token}


@app.post("/api/rooms")
async def create_room(body: NameIn):
    room = _new_room()
    try:
        p = room.add_player(body.name, dream=body.dream)
    except GameError as e:
        raise HTTPException(400, str(e))
    rooms[room.code] = room
    return _session_info(room, p)


@app.post("/api/rooms/fast-preview")
async def fast_preview_room():
    """패스트트랙이 어떻게 생겼는지 바로 볼 수 있도록, 이미 탈출한 상태로 시작하는 연습 방을 만든다."""
    room = _new_room(name="패스트트랙 미리 보기", mode="full")
    me = room.add_player("나", dream=D.DREAMS[0]["id"])
    room.add_player("컴퓨터 상대", npc=True)
    room.setup_fast_preview(me["id"])
    rooms[room.code] = room
    return _session_info(room, me)


@app.get("/api/rooms/{code}")
async def room_info(code: str):
    room = _find_room(code)
    if not room.host_id:
        raise HTTPException(409, "방장이 접속할 때까지 기다려 주세요.")
    if room.status != "lobby":
        raise HTTPException(409, "이미 게임이 시작된 방입니다.")
    return _room_info(room)


@app.post("/api/rooms/{code}/join")
async def join_room(code: str, body: NameIn):
    room = _find_room(code)
    if body.hostSetupToken is not None:
        if not room.setup_token or not secrets.compare_digest(room.setup_token.encode(), body.hostSetupToken.encode()):
            raise HTTPException(403, "방 개설 정보를 확인할 수 없어요.")
        if room.setup_player_id:
            try:
                return _session_info(room, room.member(room.setup_player_id))
            except GameError as e:
                raise HTTPException(403, "이 방에서 나간 참가자입니다.") from e
    elif not room.host_id:
        raise HTTPException(409, "방장이 접속할 때까지 기다려 주세요.")
    if body.spectate:
        if body.hostSetupToken is None:
            raise HTTPException(403, "관전 모드는 방을 만든 사람만 쓸 수 있어요.")
        s = room.add_spectator()
        room.setup_player_id = s["id"]
        room.touched = time.time()
        room.version += 1
        await broadcast(room)
        return _session_info(room, s)
    if room.setup_token and not body.dream:
        raise HTTPException(400, "내 꿈을 선택하세요.")
    try:
        p = room.add_player(body.name, dream=body.dream)
    except GameError as e:
        raise HTTPException(400, str(e))
    if body.hostSetupToken is not None:
        room.setup_player_id = p["id"]
    room.touched = time.time()
    room.version += 1
    await broadcast(room)
    return _session_info(room, p)


async def broadcast(room: Room):
    _schedule_stock_sale(room)
    state = room.state()
    recipients = [(pid, ws) for pid, conns in sockets.get(room.code, {}).items() for ws in conns]
    for pid, ws in recipients:
        try:
            await ws.send_json({"type": "state", "you": pid, "state": state})
        except Exception:
            conns = sockets.get(room.code, {}).get(pid)
            if conns is not None:
                conns.discard(ws)


async def _stock_sale_timeout(room: Room, trade_id: int) -> None:
    try:
        while room.stock_trade_id == trade_id and (remaining := room.stock_sale_remaining()):
            await asyncio.sleep(remaining)
        if rooms.get(room.code) is room and room.expire_stock_sale(trade_id):
            await broadcast(room)
            _schedule_npc(room)
    finally:
        entry = stock_sale_tasks.get(room.code)
        if entry and entry[1] is asyncio.current_task():
            stock_sale_tasks.pop(room.code, None)


def _schedule_stock_sale(room: Room) -> None:
    trade_id = room.stock_trade_id
    remaining = room.stock_sale_remaining()
    entry = stock_sale_tasks.get(room.code)
    if entry:
        old_id, old_task = entry
        if old_id == trade_id and (room.stock_sale_pending or old_task is asyncio.current_task()):
            return
        stock_sale_tasks.pop(room.code, None)
        old_task.cancel()
    if trade_id is not None and remaining:
        stock_sale_tasks[room.code] = (trade_id, asyncio.create_task(_stock_sale_timeout(room, trade_id)))


def _has_viewers(room: Room) -> bool:
    return rooms.get(room.code) is room and any(sockets.get(room.code, {}).values())


async def _play_npc(room: Room) -> None:
    try:
        while _has_viewers(room):
            move = next_move(room)
            if move is None:
                break
            pid, action = move
            version = room.version
            delay = NPC_TRADE_DELAY if action["type"] == "endTurn" and human_can_sell_market_asset(room) else NPC_MOVE_DELAY
            await asyncio.sleep(delay)
            if not _has_viewers(room):
                break
            if room.version != version:
                continue
            try:
                room.act(pid, action)
            except GameError:
                logger.exception("NPC move failed in room %s", room.code)
                break
            await broadcast(room)
    finally:
        if npc_tasks.get(room.code) is asyncio.current_task():
            npc_tasks.pop(room.code, None)


def _schedule_npc(room: Room) -> None:
    if room.code not in npc_tasks and _has_viewers(room) and next_move(room) is not None:
        npc_tasks[room.code] = asyncio.create_task(_play_npc(room))


def _set_connected(room: Room, pid: str):
    conns = sockets.get(room.code, {}).get(pid)
    for p in room.players + room.spectators:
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
    _schedule_npc(room)
    try:
        while True:
            msg = await ws.receive_json()
            if not isinstance(msg, dict):
                continue
            if msg.get("type") == "ping":
                await ws.send_json({"type": "pong"})
                continue
            if not any(p["id"] == pid for p in room.players + room.spectators):
                await ws.send_json({"type": "gone", "message": "방에서 나가게 되었어요."})
                break
            try:
                room.act(pid, msg)
            except GameError as e:
                await ws.send_json({"type": "error", "message": str(e)})
                continue
            # 내보낸 사람의 연결 끊기
            for gone in set(sockets.get(room.code, {})) - {p["id"] for p in room.players + room.spectators}:
                for s in sockets[room.code].pop(gone):
                    with contextlib.suppress(Exception):
                        await s.send_json({"type": "gone", "message": "방장이 방에서 내보냈어요."})
                        await s.close()
            await broadcast(room)
            _schedule_npc(room)
    except (WebSocketDisconnect, RuntimeError, ValueError):
        pass
    finally:
        conns = sockets.get(room.code, {}).get(pid)
        if conns is not None:
            conns.discard(ws)
        if room.code in rooms:
            _set_connected(room, pid)
            await broadcast(room)
