"""월급쟁이 탈출 게임 서버.

실행:  uvicorn server:app --host 0.0.0.0 --port 8000   (money-game 폴더에서)

방은 서버 메모리에만 있다. 서버를 다시 켜면 진행 중인 방은 사라진다.
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import secrets
import time
from pathlib import Path
from collections import deque
from typing import Literal

from fastapi import FastAPI, HTTPException, Request, Response, WebSocket, WebSocketDisconnect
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
# ── 악용 막기 ──
WS_MAX_MESSAGE = 4096            # 한 번에 보내는 메시지 최대 크기 (바이트)
WS_RATE = (30, 5.0)              # 한 연결에서 5초에 30개까지
WS_MAX_PER_PLAYER = 6            # 한 참가자가 동시에 여는 연결 수
# 한 학교(같은 IP)에서 한 반이 함께 접속해도 걸리지 않을 만큼 넉넉하게
CREATE_RATE = (60, 60.0)         # 한 IP에서 1분에 방 만들기 60개까지
JOIN_RATE = (300, 60.0)          # 한 IP에서 1분에 방 참가 300개까지
PASSWORD_FAIL_RATE = (10, 600.0)  # 교사 비밀번호는 한 IP에서 10분에 10번까지 틀릴 수 있다

# 방 개설 비밀번호: 코드에 적지 않고 서버 환경 변수(Render의 Environment)로 정한다.
# 비워 두면 비밀번호 없이 누구나 방을 만들 수 있다.
TEACHER_PASSWORD = os.environ.get("TEACHER_PASSWORD", "").strip()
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


# 자동 API 문서(/docs 등)는 학생에게 필요 없으니 끈다
app = FastAPI(title="월급쟁이 탈출", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.middleware("http")
async def no_stale_files(request, call_next):
    """화면 파일(HTML·CSS·JS)은 브라우저가 옛 버전을 쓰지 않고 매번 새 버전인지 확인하게 한다."""
    response = await call_next(request)
    # 보안 헤더: 다른 사이트의 스크립트·삽입(iframe)을 막는다
    response.headers.setdefault("Content-Security-Policy",
        "default-src 'self'; connect-src 'self' ws: wss:; img-src 'self' data:; "
        "object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'")
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "same-origin")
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
        "realEstateKinds": D.REAL_ESTATE_KINDS,
        "stockPriceRanges": D.STOCK_PRICE_RANGES, "marketOfferRanges": D.MARKET_OFFER_RANGES,
        "jobNames": [job["name"] for job in D.JOBS],
        "bankUnit": D.BANK_UNIT, "bankRate": D.BANK_RATE, "fastGoal": D.FAST_GOAL,
        "fastMultiplier": D.FAST_MULTIPLIER,
        "needPassword": bool(TEACHER_PASSWORD),
    }


_hits: dict[str, deque] = {}


def _rate_ok(key: str, limit: tuple[int, float]) -> bool:
    count, window = limit
    now = time.monotonic()
    q = _hits.setdefault(key, deque())
    while q and now - q[0] > window:
        q.popleft()
    if len(q) >= count:
        return False
    q.append(now)
    if len(_hits) > 20000:       # 오래된 기록이 쌓이지 않게
        for k in [k for k, v in _hits.items() if not v or now - v[-1] > 600]:
            _hits.pop(k, None)
    return True


def _client_ip(request: Request) -> str:
    # Render는 Cloudflare 뒤에 있어 실제 접속 주소를 이 헤더로 알려 준다
    return request.headers.get("cf-connecting-ip") or (request.client.host if request.client else "?")


def _limit(request: Request, kind: str = "create") -> None:
    if not _rate_ok(f"{kind}:{_client_ip(request)}", JOIN_RATE if kind == "join" else CREATE_RATE):
        raise HTTPException(429, "요청이 너무 많아요. 잠시 뒤 다시 해 보세요.")


def _check_teacher(request: Request, password: str | None) -> None:
    """방 개설 비밀번호 확인 (환경 변수에 비밀번호가 있을 때만)."""
    if not TEACHER_PASSWORD:
        return
    key = "pwfail:" + _client_ip(request)
    count, window = PASSWORD_FAIL_RATE
    q = _hits.get(key, deque())
    now = time.monotonic()
    while q and now - q[0] > window:
        q.popleft()
    if len(q) >= count:
        raise HTTPException(429, "비밀번호를 너무 많이 틀렸어요. 10분 뒤 다시 해 보세요.")
    if not secrets.compare_digest((password or "").strip().encode(), TEACHER_PASSWORD.encode()):
        _rate_ok(key, (count + 1, window))   # 틀린 기록 남기기
        raise HTTPException(403, "교사 비밀번호가 맞지 않아요." if password else "교사 비밀번호를 입력하세요.")


def _strict_json(text: str):
    def bad(c):
        raise ValueError(c)
    return json.loads(text, parse_constant=bad)   # NaN, Infinity 같은 값은 받지 않는다


class NameIn(BaseModel):
    name: str = Field(max_length=100)
    dream: str | None = Field(default=None, max_length=64)
    hostSetupToken: str | None = Field(default=None, max_length=64)
    password: str | None = Field(default=None, max_length=200)
    spectate: bool = False   # 방을 만든 사람이 플레이하지 않고 관전 화면으로 들어올 때


class RoomSetupIn(BaseModel):
    roomName: str = Field(max_length=40)
    mode: Literal["full", "escape"]
    calc: Literal["auto", "manual"] = "auto"
    password: str | None = Field(default=None, max_length=200)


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
async def setup_room(request: Request, body: RoomSetupIn):
    _limit(request)
    _check_teacher(request, body.password)
    name = body.roomName.strip()
    if not name:
        raise HTTPException(400, "방 이름을 입력하세요.")
    room = _new_room(name=name, mode=body.mode, calc=body.calc)
    room.setup_token = secrets.token_urlsafe(24)
    rooms[room.code] = room
    return {**_room_info(room), "hostSetupToken": room.setup_token}


@app.post("/api/rooms")
async def create_room(request: Request, body: NameIn):
    _limit(request)
    _check_teacher(request, body.password)
    room = _new_room()
    try:
        p = room.add_player(body.name, dream=body.dream)
    except GameError as e:
        raise HTTPException(400, str(e))
    rooms[room.code] = room
    return _session_info(room, p)


@app.post("/api/rooms/fast-preview")
async def fast_preview_room(request: Request):
    """패스트트랙이 어떻게 생겼는지 바로 볼 수 있도록, 이미 탈출한 상태로 시작하는 연습 방을 만든다."""
    _limit(request)
    room = _new_room(name="패스트트랙 미리 보기", mode="full")
    me = room.add_player("나", dream=D.DREAMS[0]["id"])
    room.add_player("컴퓨터 상대", npc=True)
    room.setup_fast_preview(me["id"])
    rooms[room.code] = room
    return _session_info(room, me)


@app.get("/api/rooms")
async def open_rooms(response: Response):
    response.headers["Cache-Control"] = "no-store"
    return {"rooms": [_room_info(room) for room in reversed(rooms.values())
                      if room.setup_token and room.host_id and room.status == "lobby"]}


def _check_room_joinable(room: Room) -> None:
    if not room.host_id:
        raise HTTPException(409, "방장이 접속할 때까지 기다려 주세요.")
    if room.status != "lobby":
        raise HTTPException(409, "이미 게임이 시작된 방입니다.")


@app.get("/api/rooms/{code}")
async def room_info(code: str):
    room = _find_room(code)
    _check_room_joinable(room)
    return _room_info(room)


@app.post("/api/rooms/{code}/join")
async def join_room(request: Request, code: str, body: NameIn):
    _limit(request, "join")
    room = _find_room(code)
    if body.hostSetupToken is not None:
        if not room.setup_token or not secrets.compare_digest(room.setup_token.encode(), body.hostSetupToken.encode()):
            raise HTTPException(403, "방 개설 정보를 확인할 수 없어요.")
        if room.setup_player_id:
            try:
                return _session_info(room, room.member(room.setup_player_id))
            except GameError as e:
                raise HTTPException(403, "이 방에서 나간 참가자입니다.") from e
    else:
        _check_room_joinable(room)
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
    if len(sockets.get(room.code, {}).get(pid, ())) >= WS_MAX_PER_PLAYER:
        await ws.send_json({"type": "error", "message": "이 참가 정보로 열린 화면이 너무 많아요. 다른 창을 닫아 주세요."})
        await ws.close()
        return
    sockets.setdefault(room.code, {}).setdefault(pid, set()).add(ws)
    _set_connected(room, pid)
    room.touched = time.time()
    await broadcast(room)
    _schedule_npc(room)
    try:
        recent: deque = deque()
        while True:
            text = await ws.receive_text()
            if len(text) > WS_MAX_MESSAGE:
                continue
            now = time.monotonic()
            while recent and now - recent[0] > WS_RATE[1]:
                recent.popleft()
            if len(recent) >= WS_RATE[0]:
                continue                     # 너무 빨리 보내는 메시지는 버린다
            recent.append(now)
            try:
                msg = _strict_json(text)
            except ValueError:
                continue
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
            except Exception:
                logger.exception("unexpected error in room %s action %r", room.code, msg.get("type"))
                await ws.send_json({"type": "error", "message": "처리할 수 없는 요청이에요."})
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
