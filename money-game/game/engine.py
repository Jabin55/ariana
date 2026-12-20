"""게임 규칙과 진행. 서버가 이 모듈의 Room 하나로 방 하나를 관리한다.

모든 행동은 Room.act(player_id, action) 으로 들어오고, 규칙에 맞지 않으면 GameError 를 던진다.
금액 단위는 모두 '만원'.
"""
from __future__ import annotations

import random
import secrets
import time
from math import ceil

from . import data as D

NPC_WATCH_MAX = 4
COLORS = ["#e4572e", "#2e86ab", "#f2a541", "#3bb273", "#7b5ea7", "#e15ba6"]
NAME_MAX = 12
LOG_MAX = 80
STOCK_SALE_SECONDS = 20


class GameError(Exception):
    """사용자에게 그대로 보여 줄 수 있는 규칙 위반."""


def won(n: int | float) -> str:
    """만원 단위 금액을 원까지 표시한다."""
    sign = "-" if n < 0 else ""
    whole, remainder = divmod(round(abs(n) * 10_000), 10_000)
    eok, man = divmod(whole, 10_000)
    if remainder:
        prefix = (f"{eok:,}억 " if eok else "") + (f"{man:,}만 " if man else "")
        return f"{sign}{prefix}{remainder:,}원"
    if eok and man:
        return f"{sign}{eok:,}억 {man:,}만원"
    if eok:
        return f"{sign}{eok:,}억원"
    return f"{sign}{man:,}만원"


class Deck:
    def __init__(self, cards, rng: random.Random):
        self.cards = list(cards)
        self.rng = rng
        self.pile: list = []

    def draw(self) -> dict:
        if not self.pile:
            self.pile = [dict(c) for c in self.cards]
            self.rng.shuffle(self.pile)
        return self.pile.pop()


# ── 플레이어 계산 ───────────────────────────────────────
def _change_cash(p, amount):
    # 만원 단위 소수점 네 자리까지가 실제 원화 금액이다.
    p["cash"] = round(p["cash"] + amount, 4)


def passive_income(p) -> int | float:
    return round(sum(a["cf"] for a in p["assets"]), 4)


def total_income(p) -> int | float:
    return round(p["salary"] + passive_income(p), 4)


def bank_interest(p) -> int:
    return p["bankLoan"] // D.BANK_UNIT * D.BANK_RATE


def total_expenses(p) -> int:
    return (p["tax"] + p["living"] + p["children"] * p["childCost"]
            + sum(l["pay"] for l in p["loans"].values()) + bank_interest(p))


def monthly_cashflow(p) -> int | float:
    return round(total_income(p) - total_expenses(p), 4)


def total_debt(p) -> int:
    return sum(l["debt"] for l in p["loans"].values()) + sum(a["mortgage"] for a in p["assets"]) + p["bankLoan"]


# 거래 기록에 남길 숫자 (화면의 재무제표 이름과 같게)
LEDGER_FIGURES = (
    ("cash", "현금", lambda p: p["cash"]),
    ("income", "총수입", total_income),
    ("passive", "불로소득", passive_income),
    ("expenses", "총지출", total_expenses),
    ("cashflow", "월급날 받는 돈", monthly_cashflow),
    ("debt", "부채", total_debt),
)
# 패스트트랙에서는 현금과 자유 현금흐름의 변화를 기록한다.
FAST_LEDGER_FIGURES = (
    ("cash", "현금", lambda p: p["cash"]),
    ("fastcf", "자유 현금흐름", lambda p: p["fast"]["cf"]),
)
LEDGER_MAX = 40


def ledger_table(p):
    return FAST_LEDGER_FIGURES if p.get("track") == "fast" and p.get("fast") else LEDGER_FIGURES


def ledger_figures(p) -> dict:
    return {key: fn(p) for key, _, fn in ledger_table(p)}


# 관전 화면(플레이하지 않는 방장)이 할 수 있는 행동
SPECTATOR_ACTIONS = {"leave", "start", "kick", "addNpc", "forceSkip", "endGame", "backToLobby", "setSettings", "pause", "resume"}
# 일시정지 중에도 할 수 있는 행동 (그 밖의 버튼은 정지가 풀릴 때까지 작동하지 않는다)
PAUSE_OK_ACTIONS = {"leave", "pause", "resume", "endGame", "backToLobby", "kick", "claimHost"}


class Room:
    def __init__(self, code: str, seed: int | None = None, *, name: str | None = None, mode: str = "full",
                 calc: str = "auto"):
        self.code = code
        self.name = name or f"방 {code}"
        self.rng = random.Random(seed)
        self.players: list[dict] = []
        self.spectators: list[dict] = []   # 관전 모드: 플레이하지 않고 교실 화면에 게임을 보여 주는 사람
        self.host_id: str | None = None
        self.setup_token: str | None = None
        self.setup_player_id: str | None = None
        self.status = "lobby"          # lobby | drawing | playing | ended
        # calc: auto(게임이 계산) | manual(월급날 받을 돈과 산 뒤의 불로소득을 학생이 직접 계산)
        self.settings = {"mode": mode, "calc": calc}
        self.log: list[dict] = []
        self.log_count = 0             # 지금까지 남긴 기록 수 (log는 오래된 것부터 지워지므로 따로 센다)
        self.touched = time.time()
        self.version = 0
        self._next_asset = 1
        self._reset_game_state()

    def _reset_game_state(self):
        self.stock_prices: dict[str, int | float] = {}   # 종목별 마지막으로 나온 주가 (순자산 계산용)
        self.turn = 0
        self.phase = None
        self.card = None
        self.dice: list[int] = []
        self.roll_id = 0
        self.payday = None
        self.paused = False         # 방장(교사)이 설명하려고 잠시 멈춤
        self.pause_left = 0.0       # 멈춘 순간 남아 있던 주식 매도 응답 시간
        # 직접 계산 모드: 참가자별로 지금 풀어야 하는 계산 문제와, 틀렸을 때 보여 줄 도움말
        # (빚 갚기는 자기 차례가 아닐 때도 할 수 있어서 참가자마다 따로 둔다)
        self.calc_checks: dict[str, dict] = {}
        self.calc_feedback: dict[str, dict] = {}
        self._clear_stock_trade()
        self.job_decks: list[list[dict]] = []
        self.job_groups: dict[str, int] = {}
        self.job_picks: dict[str, int] = {}
        self.job_ready: set[str] = set()
        self.winner_id = None
        self.end_reason = None
        self.fast_owned: dict[int, str] = {}
        self.escape_order = 0
        self.decks = {
            "small": Deck(D.SMALL_DEALS, self.rng),
            "big": Deck(D.BIG_DEALS, self.rng),
            "market": Deck(D.MARKET_CARDS, self.rng),
            "spend": Deck(D.SPENDING_CARDS, self.rng),
        }

    # ── 참가 ──────────────────────────────────────────
    def _available_color(self) -> str:
        used = {p["color"] for p in self.players}
        for color in COLORS:
            if color not in used:
                return color
        index = len(self.players)
        while True:
            # Spread consecutive additions around the color wheel.
            hue = (index * 137.507764) % 360
            color = f"hsl({hue:.6f} 72% 45%)"
            if color not in used:
                return color
            index += 1

    def add_player(self, name: str, *, dream: str | None = None, npc: bool = False) -> dict:
        name = (name or "").strip()[:NAME_MAX]
        if not name:
            raise GameError("이름을 입력하세요.")
        if self.status != "lobby":
            raise GameError("이미 게임이 시작된 방입니다.")
        if any(p["name"] == name for p in self.players):
            raise GameError("같은 이름이 이미 있어요. 다른 이름을 쓰세요.")
        if dream is not None and dream not in D.DREAMS_BY_ID:
            raise GameError("목록에 있는 꿈을 선택하세요.")
        p = {
            "id": secrets.token_hex(4),
            "token": None if npc else secrets.token_urlsafe(18),
            "name": name,
            "color": self._available_color(),
            "connected": npc,
            "isNpc": npc,
            "dream": dream,
        }
        self.players.append(p)
        if self.host_id is None:
            self.host_id = p["id"]
        self._log(f"{name} 님이 들어왔어요.")
        return p

    def add_spectator(self) -> dict:
        """관전 모드로 들어온다. 방을 만든 사람이면 플레이하지 않는 방장이 된다."""
        s = {"id": secrets.token_hex(4), "token": secrets.token_urlsafe(18), "name": "관전 화면",
             "connected": False, "isSpectator": True}
        self.spectators.append(s)
        if self.host_id is None:
            self.host_id = s["id"]
        return s

    def by_token(self, token: str):
        members = [p for p in self.players if not p["isNpc"]] + self.spectators
        return next((p for p in members if secrets.compare_digest(p["token"], token or "")), None)

    def member(self, pid: str):
        """플레이어 또는 관전자."""
        s = next((s for s in self.spectators if s["id"] == pid), None)
        return s if s is not None else self.get(pid)

    def get(self, pid: str):
        p = next((p for p in self.players if p["id"] == pid), None)
        if p is None:
            raise GameError("플레이어를 찾을 수 없어요.")
        return p

    @property
    def current(self):
        return self.players[self.turn] if self.players else None

    def _log(self, text: str, kind: str = "info"):
        self.log_count += 1
        self.log.append({"t": text, "k": kind})
        del self.log[:-LOG_MAX]

    # ── 시작 ──────────────────────────────────────────
    def _a_start(self, p, a, is_host):
        self._need_lobby()
        self._need_host(is_host)
        if not self.players:
            raise GameError("참가자가 한 명 이상 있어야 시작할 수 있어요.")
        self._reset_game_state()
        for index, player in enumerate(self.players):
            group, slot = divmod(index, len(D.JOBS))
            if slot == 0:
                self.job_decks.append(self.rng.sample(D.JOBS, len(D.JOBS)))
            self.job_groups[player["id"]] = group
        self.status = "drawing"
        self._log("직업 카드를 섞었어요. 뒷면을 보고 한 장씩 골라 주세요.")

    def available_job_cards(self, pid):
        group = self.job_groups[pid]
        taken = {slot for player, slot in self.job_picks.items() if self.job_groups[player] == group}
        return [slot for slot in range(len(D.JOBS)) if slot not in taken]

    def _a_pick_job(self, p, a, is_host):
        pid = p["id"]
        if self.status != "drawing" or pid in self.job_picks:
            raise GameError("지금은 직업 카드를 뽑을 수 없어요.")
        slot = a.get("slot")
        if type(slot) is not int or slot not in self.available_job_cards(pid):
            raise GameError("남아 있는 직업 카드를 골라 주세요.")
        self.job_picks[pid] = slot
        if p["isNpc"]:
            self._a_confirm_job(p, a, is_host)

    def _drawn_job(self, pid):
        return self.job_decks[self.job_groups[pid]][self.job_picks[pid]]

    def _a_confirm_job(self, p, a, is_host):
        pid = p["id"]
        if self.status != "drawing" or pid not in self.job_picks or pid in self.job_ready:
            raise GameError("뽑은 직업 카드를 먼저 확인해 주세요.")
        self.job_ready.add(pid)
        self._begin_if_all_ready()

    def _begin_if_all_ready(self):
        if self.status != "drawing" or not self.players or len(self.job_ready) < len(self.players):
            return
        for p in self.players:
            job = self._drawn_job(p["id"])
            p.update({
                "jobId": job["id"], "jobName": job["name"],
                "salary": job["salary"], "tax": job["tax"], "living": job["living"],
                "childCost": job["child"], "children": 0,
                "loans": {k: {"pay": pay, "debt": debt} for k, (pay, debt) in job["loans"].items() if debt > 0},
                "bankLoan": 0, "assets": [], "stocks": {},
                "pos": 0, "track": "rat", "charityTurns": 0, "skipTurns": 0,
                "fast": None, "escaped": 0, "ledger": [], "ledgerSeq": 0,
            })
            if not p["dream"]:
                p["dream"] = self.rng.choice(D.DREAMS)["id"]
            p["cash"] = round(job["savings"] + monthly_cashflow(p), 4)
        self.rng.shuffle(self.players)
        self.status = "playing"
        self.turn = 0
        self.phase = "roll"
        self._log("게임 시작! 불로소득이 총지출보다 많아지면 쳇바퀴를 탈출합니다.", "big")
        self._log(f"{self.current['name']} 님 차례입니다.", "turn")

    # ── 돈 ────────────────────────────────────────────
    def _borrow(self, p, amount: int | float, auto: bool = False):
        units = ceil(amount / D.BANK_UNIT)
        amount = units * D.BANK_UNIT
        p["bankLoan"] += amount
        _change_cash(p, amount)
        self._log(f"{p['name']} 님이 은행에서 {won(amount)}을 {'자동으로 ' if auto else ''}빌렸어요 "
                  f"(월 이자 +{won(units * D.BANK_RATE)}).", "loan")

    def _pay(self, p, amount: int | float, reason: str):
        """돈을 내고, 받을 월급이 있으면 차례가 끝날 때까지 대출 정산을 미룬다."""
        if amount <= 0:
            return
        _change_cash(p, -amount)
        if not self._has_payday_funds(p):
            self._settle_cash_shortfall(p)

    def _has_payday_funds(self, p):
        return self.current is p and self.payday is not None and self.payday["amount"] > 0

    def _settle_cash_shortfall(self, p):
        if p["cash"] < 0:
            self._borrow(p, -p["cash"], auto=True)

    # ── 행동 처리 ──────────────────────────────────────
    def act(self, pid: str, a: dict):
        t = a.get("type")
        p = self.member(pid)
        is_host = pid == self.host_id
        if p.get("isSpectator") and t not in SPECTATOR_ACTIONS:
            raise GameError("관전 화면에서는 볼 수만 있어요.")
        handler = {
            "setDream": self._a_set_dream, "setSettings": self._a_set_settings,
            "start": self._a_start, "kick": self._a_kick, "addNpc": self._a_add_npc,
            "pickJob": self._a_pick_job, "confirmJob": self._a_confirm_job,
            "roll": self._a_roll, "drawCard": self._a_draw_card, "chooseDeal": self._a_choose_deal, "buy": self._a_buy,
            "claimPayday": self._a_claim_payday, "answerCalc": self._a_answer_calc,
            "pass": self._a_pass, "sellStock": self._a_sell_stock, "skipStockSale": self._a_skip_stock_sale,
            "sellAsset": self._a_sell_asset,
            "donate": self._a_donate, "skipCharity": self._a_skip_charity, "endTurn": self._a_end_turn,
            "borrow": self._a_borrow, "repay": self._a_repay,
            "fastBuy": self._a_fast_buy, "forceSkip": self._a_force_skip,
            "endGame": self._a_end_game, "backToLobby": self._a_back_to_lobby,
            "claimHost": self._a_claim_host, "pause": self._a_pause, "resume": self._a_resume,
            "leave": self._a_leave,
        }.get(t)
        if handler is None:
            raise GameError("알 수 없는 행동이에요.")
        if self.paused and t not in PAUSE_OK_ACTIONS:
            raise GameError("선생님이 게임을 잠시 멈췄어요. 정지가 풀리면 계속할 수 있어요.")
        before = self._ledger_snapshot()
        log_start = self.log_count
        handler(p, a, is_host)
        self._check_escapes()
        self._record_ledger(before, log_start)
        self.touched = time.time()
        self.version += 1

    # ── 거래 기록: 한 행동으로 쳇바퀴 재무제표 숫자가 바뀌면 무엇이 얼마나 바뀌었는지 남긴다 ──
    def _ledger_snapshot(self):
        if self.status != "playing":
            return {}
        return {q["id"]: (q.get("track"), ledger_figures(q)) for q in self.players if "salary" in q}

    def _record_ledger(self, before, log_start):
        added = self.log_count - log_start
        new_logs = [entry["t"] for entry in self.log[len(self.log) - added:]] if added else []
        for q in self.players:
            if q["id"] not in before or "salary" not in q:
                continue
            track, old = before[q["id"]]
            if q.get("track") != track:  # 쳇바퀴 탈출 순간은 기록하지 않는다
                continue
            now = ledger_figures(q)
            changes = [{"key": key, "label": label, "delta": round(now[key] - old[key], 4), "after": now[key]}
                       for key, label, _ in ledger_table(q) if now[key] != old[key]]
            if not changes:
                continue
            mine = [t for t in new_logs if q["name"] + " 님" in t and "칸 움직여" not in t]
            mine.sort(key=lambda t: "빌렸어요" in t)  # 무엇을 했는지 먼저, 자동 대출은 뒤에
            title = " · ".join(mine or [t for t in new_logs if "칸 움직여" not in t] or ["재무 변화"])
            ledger = q.setdefault("ledger", [])
            q["ledgerSeq"] = q.get("ledgerSeq", 0) + 1
            ledger.append({"n": q["ledgerSeq"], "title": title, "changes": changes})
            del ledger[:-LEDGER_MAX]

    # 대기실
    def _need_lobby(self):
        if self.status != "lobby":
            raise GameError("대기실에서만 할 수 있어요.")

    def _need_host(self, is_host):
        if not is_host:
            raise GameError("방장만 할 수 있어요.")

    def _a_set_dream(self, p, a, is_host):
        self._need_lobby()
        if self.setup_token:
            raise GameError("내 꿈은 접속할 때 정해요.")
        if not isinstance(a.get("dream"), str) or a["dream"] not in D.DREAMS_BY_ID:
            raise GameError("꿈을 다시 고르세요.")
        p["dream"] = a["dream"]

    def _a_set_settings(self, p, a, is_host):
        self._need_lobby()
        self._need_host(is_host)
        if self.setup_token:
            raise GameError("게임 방식은 방을 개설할 때 정해요.")
        if a.get("mode") not in ("full", "escape"):
            raise GameError("잘못된 설정이에요.")
        self.settings["mode"] = a["mode"]

    def _a_add_npc(self, p, a, is_host):
        self._need_lobby()
        self._need_host(is_host)
        taken = {q["name"] for q in self.players}
        if self.member(p["id"]) in self.spectators:
            # 관전 화면 방장은 NPC끼리 하는 게임을 띄울 수 있어요.
            if len(self.players) >= NPC_WATCH_MAX:
                raise GameError(f"NPC는 {NPC_WATCH_MAX}명까지 추가할 수 있어요.")
            name = next(f"컴퓨터 {n}" for n in range(1, 100) if f"컴퓨터 {n}" not in taken)
        else:
            if len(self.players) != 1:
                raise GameError("참가자가 혼자일 때 NPC 한 명을 추가할 수 있어요.")
            name = "컴퓨터 상대" if "컴퓨터 상대" not in taken else "컴퓨터"
        self.add_player(name, dream=self.rng.choice(D.DREAMS)["id"], npc=True)

    def _a_claim_host(self, p, a, is_host):
        host = next((q for q in self.players + self.spectators if q["id"] == self.host_id), None)
        if host is not None and host["connected"]:
            raise GameError("방장이 접속해 있어서 방장을 넘겨받을 수 없어요.")
        self.host_id = p["id"]
        self._log(f"{p['name']} 님이 방장이 되었어요.", "big")

    def _a_leave(self, p, a, is_host):
        """대기실·꿈·직업 고르기 중에 스스로 방에서 나간다 (다른 사람이 나를 기다리지 않게)."""
        if self.status not in ("lobby", "drawing"):
            return   # 게임 중에는 자리만 비운다 (방장이 차례를 넘길 수 있다)
        pid = p["id"]
        if p in self.players:
            self.players.remove(p)
        elif p in self.spectators:
            self.spectators.remove(p)
        self.job_picks.pop(pid, None)
        self.job_ready.discard(pid)
        if self.setup_player_id == pid:
            self.setup_player_id = None   # 방을 만든 교사는 같은 방 개설 정보로 다시 들어올 수 있다
        self._log(f"{p['name']} 님이 방에서 나갔어요.")
        if pid == self.host_id:
            nxt = next((q for q in self.spectators + self.players if q["connected"] and not q.get("isNpc")), None)
            self.host_id = nxt["id"] if nxt else None
            if nxt:
                self._log(f"{nxt['name']} 님이 방장이 되었어요.", "big")
        if self.status == "drawing":
            if not any(not q.get("isNpc") for q in self.players):
                self.status = "lobby"          # 사람이 아무도 없으면 대기실로
                self._reset_game_state()
            else:
                self._begin_if_all_ready()

    def _a_kick(self, p, a, is_host):
        self._need_host(is_host)
        target = self.get(a.get("player"))
        if target["id"] == self.host_id:
            raise GameError("방장은 내보낼 수 없어요.")
        if self.status == "ended":
            raise GameError("게임이 끝난 뒤에는 내보낼 수 없어요.")
        if self.status == "playing":
            # 게임 중에 아무것도 하지 않는 참가자: 방장이 내보내면 그 사람 없이 계속한다
            self._log(f"방장이 {target['name']} 님을 게임에서 내보냈어요.", "big")
            self._remove_from_game(target)
            return
        if self.status == "drawing":
            self._a_leave(target, {}, False)   # 직업 뽑기 중: 스스로 나간 것과 같이 처리
            return
        self.players.remove(target)
        self._log(f"{target['name']} 님이 방에서 나갔어요.")

    def _remove_from_game(self, target):
        pid = target["id"]
        idx = self.players.index(target)
        was_current = self.current is target
        if was_current:
            self.payday = None
            self.card = None
            self.dice = []
            self._clear_stock_trade()
        self.stock_sale_pending.discard(pid)
        self.calc_checks.pop(pid, None)
        self.calc_feedback.pop(pid, None)
        for pos in [k for k, owner in self.fast_owned.items() if owner == pid]:
            del self.fast_owned[pos]
        self.players.remove(target)
        if not self.players:
            self._finish(None, "host")
            return
        if idx < self.turn:
            self.turn -= 1
        elif was_current:
            self.turn = (idx - 1) % len(self.players)
            self._advance_turn()

    # 차례 확인
    def _need_turn(self, p, *phases):
        if self.status != "playing":
            raise GameError("게임 중이 아니에요.")
        if self.current["id"] != p["id"]:
            raise GameError("내 차례가 아니에요.")
        if phases and self.phase not in phases:
            raise GameError("지금은 할 수 없는 행동이에요.")

    # 주사위·이동
    def _a_roll(self, p, a, is_host):
        self._need_turn(p, "roll")
        if p["track"] == "fast":
            self.dice = [self.rng.randint(1, 6), self.rng.randint(1, 6)]
            self.roll_id += 1
            self._move_fast(p, sum(self.dice))
            return
        n = 1
        if a.get("dice") == 2:
            if p["charityTurns"] <= 0:
                raise GameError("기부한 사람만 주사위 2개를 굴릴 수 있어요.")
            n = 2
        if p["charityTurns"] > 0:
            p["charityTurns"] -= 1
        self.dice = [self.rng.randint(1, 6) for _ in range(n)]
        self.roll_id += 1
        self._move_rat(p, sum(self.dice))

    def _move_rat(self, p, steps: int):
        size = len(D.RAT_BOARD)
        count = sum(D.RAT_BOARD[(p["pos"] + i) % size] == "payday" for i in range(1, steps + 1))
        if count:
            cashflow = monthly_cashflow(p)
            if cashflow < 0:
                for _ in range(count):
                    due = -monthly_cashflow(p)
                    self._pay(p, due, "월급날 현금흐름 적자")
                    self._log(f"{p['name']} 님 월급날 정산으로 {won(due)}을 냈어요.", "bad")
            else:
                self.payday = {"count": count, "amount": count * cashflow}
        p["pos"] = (p["pos"] + steps) % size
        space = D.RAT_BOARD[p["pos"]]
        self._log(f"{p['name']} 님이 {steps}칸 움직여 '{D.SPACE_NAMES[space]}' 칸에 도착했어요.")
        self.card = None
        self._land_rat(p, space)

    # ── 직접 계산 모드 ────────────────────────────────
    def _manual(self, p) -> bool:
        return self.settings.get("calc") == "manual" and not p["isNpc"]

    def _answer_ok(self, p, kind: str, a: dict, correct: int | float, hint: str, formula: str) -> bool:
        """학생이 쓴 답을 확인한다. 틀리면 도움말을 남기고, 두 번째부터는 계산식을 보여 준다."""
        raw = str(a.get("answer", "")).replace(",", "").replace("만원", "").replace("만", "").strip()
        try:
            answer = float(raw)
            if not abs(answer) < 10**15:
                raise ValueError
        except ValueError:
            raise GameError("계산한 금액을 숫자로 입력하세요. (만원 단위)")
        old = self.calc_feedback.get(p["id"])
        fb = old if old and old["kind"] == kind else {"player": p["id"], "kind": kind, "misses": 0}
        if answer == round(correct, 4):
            self.calc_feedback.pop(p["id"], None)
            return True
        fb["misses"] += 1
        fb["text"] = f"{won(answer)}은(는) 아니에요. " + (f"계산식: {formula}" if fb["misses"] >= 2 else hint)
        self.calc_feedback[p["id"]] = fb
        return False

    def _a_answer_calc(self, p, a, is_host):
        if self.status != "playing":
            raise GameError("게임 중이 아니에요.")
        check = self.calc_checks.get(p["id"])
        if not check:
            raise GameError("지금 풀 계산 문제가 없어요.")
        if not self._answer_ok(p, check["key"], a, check["answer"], check["hint"], check["formula"]):
            return
        del self.calc_checks[p["id"]]
        self._log(f"{p['name']} 님이 계산했어요: {check['label']} {check['formula']}", "pay")

    def _ask(self, p, key, label, answer, question, how, hint, formula, hide):
        """직접 계산 모드에서 이번 차례에 풀 계산 문제를 낸다. hide: 푸는 동안 화면에서 감출 숫자"""
        self.calc_checks[p["id"]] = {"player": p["id"], "key": key, "label": label, "answer": answer,
                                     "question": question, "how": how, "hint": hint, "formula": formula, "hide": hide}
        self.calc_feedback.pop(p["id"], None)

    def _ask_cash(self, p, cash_before, loan_before, amount, what, kind, question):
        """직접 계산 모드: 돈을 낸 뒤 남는 현금을 묻는다 (모자라 자동으로 빌린 은행 대출금도 더한다)."""
        loan = p["bankLoan"] - loan_before
        formula = f"현금 {won(cash_before)} − {kind} {won(amount)}" + (
            f" + 은행 대출 {won(loan)}" if loan else "") + f" = {won(p['cash'])}"
        self._ask(p, "cash", "현금", p["cash"], question,
                  f"지금까지의 현금에서 {what} {won(amount)}을 빼요."
                  + (f" 현금이 모자라 은행에서 {won(loan)}을 자동으로 빌렸어요." if loan else ""),
                  f"{kind} 전 현금에서 낸 돈을 빼 보세요." + (" 자동으로 빌린 은행 대출금도 더해요." if loan else ""),
                  formula, ["cash"])

    def _a_claim_payday(self, p, a, is_host):
        self._need_turn(p)
        if not self.payday or p["track"] != "rat":
            raise GameError("이번 차례에 받을 월급이 없어요.")
        amount = self.payday["amount"]
        count = self.payday["count"]
        if self._manual(p):
            times = f" × {count}번" if count > 1 else ""
            hint = "손익계산서에서 총수입 − 총지출을 계산해 보세요." + (
                f" 월급날을 {count}번 지나서 {count}번 받아요." if count > 1 else "")
            formula = (f"총수입 {won(total_income(p))} − 총지출 {won(total_expenses(p))}"
                       f" = {won(monthly_cashflow(p))}" + (f"{times} = {won(amount)}" if count > 1 else ""))
            if not self._answer_ok(p, "payday", a, amount, hint, formula):
                return
        before = p["cash"]
        self.payday = None
        p["knownCashflow"] = monthly_cashflow(p)  # 직접 계산 모드: 한 번 계산한 값은 바뀌기 전까지 재무제표에 보여 준다
        _change_cash(p, amount)
        times = f" × {count}번" if count > 1 else ""
        self._log(f"{p['name']} 님 월급날: 총수입 {won(total_income(p))} − 총지출 {won(total_expenses(p))}"
                  f" = {won(monthly_cashflow(p))}{times} → 현금 {won(before)} + {won(amount)} = {won(p['cash'])}", "pay")
        self._settle_cash_shortfall(p)

    def _land_rat(self, p, space):
        if space == "payday":
            self.phase = "end"
        elif space in D.RAT_CARD_DECKS:
            self.phase = "drawCard"
        elif space == "charity":
            self.phase = "charity"
        elif space == "child":
            if p["children"] < D.MAX_CHILDREN:
                p["children"] += 1
                self._log(f"{p['name']} 님 가족에게 아기가 태어났어요! 월 양육비 +{won(p['childCost'])}.", "big")
            else:
                self._log(f"{p['name']} 님은 이미 자녀가 {D.MAX_CHILDREN}명이에요.")
            self.phase = "end"
        elif space == "jobloss":
            exp = total_expenses(p)
            self._pay(p, exp, "실직")
            p["skipTurns"] = D.JOBLOSS_SKIP
            self._log(f"{p['name']} 님 실직! 한 달 지출 {won(exp)}을 내고 {D.JOBLOSS_SKIP}번 쉽니다.", "bad")
            self.phase = "end"

    # 쳇바퀴 카드
    def _a_draw_card(self, p, a, is_host):
        self._need_turn(p, "drawCard")
        if a.get("rollId", self.roll_id) != self.roll_id:
            raise GameError("차례가 바뀌었어요. 도착한 칸을 확인해 주세요.")
        deck = a.get("deck")
        if deck not in D.RAT_CARD_DECKS.get(D.RAT_BOARD[p["pos"]], ()):
            raise GameError("도착한 칸에 맞는 카드 더미를 골라 주세요.")
        if deck == "market":
            self._market(p)
        elif deck == "spend":
            self._spend(p)
        else:
            self._draw_deal(p, deck)

    def _a_choose_deal(self, p, a, is_host):
        size = a.get("size")
        if size not in ("small", "big"):
            raise GameError("작은 기회와 큰 기회 중에 고르세요.")
        self._a_draw_card(p, {**a, "deck": size}, is_host)

    def _draw_deal(self, p, size):
        card = self.decks[size].draw()
        card["deck"] = size
        self.card = card
        self.phase = "deal"
        label = "작은 기회" if size == "small" else "큰 기회"
        if card["type"] == "stock":
            self.stock_prices[card["symbol"]] = card["price"]
            if card.get("sellOnly"):
                self.phase = "dealDone"
            self.stock_trade_id = self.version + 1
            self.stock_sale_pending = {
                q["id"] for q in self.players
                if q is not p and q["track"] == "rat" and q["connected"] and q["stocks"].get(card["symbol"], 0) > 0
            }
            self.stock_sale_deadline = time.monotonic() + STOCK_SALE_SECONDS
            self._log(f"{p['name']} 님 {label}: {D.STOCKS[card['symbol']]} 주가 {won(card['price'])}. "
                      f"이 종목을 가진 사람은 누구나 이 값에 팔 수 있어요.", "card")
        elif card["type"] == "asset":
            self._log(f"{p['name']} 님 {label}: {card['name']} (가격 {won(card['cost'])}, "
                      f"계약금 {won(card['down'])}, 월 {won(card['cf'])}).", "card")
        elif card["type"] == "split":
            for q in self.players:
                if q["track"] == "rat" and q.get("stocks", {}).get(card["symbol"]):
                    q["stocks"][card["symbol"]] *= 2
            if card["symbol"] in self.stock_prices:   # 주식 수가 2배가 되면 한 주 값은 절반
                self.stock_prices[card["symbol"]] /= 2
            self._log(card["text"], "card")
            self.phase = "end"
        elif card["type"] == "capitalReduction":
            for q in self.players:
                if q["track"] == "rat" and card["symbol"] in q.get("stocks", {}):
                    shares = q["stocks"].pop(card["symbol"]) // 2
                    if shares:
                        q["stocks"][card["symbol"]] = shares
            self._log(card["text"], "bad")
            self.phase = "end"
        elif card["type"] == "delist":
            for q in self.players:
                if q["track"] == "rat":
                    q.get("stocks", {}).pop(card["symbol"], None)
            self.stock_prices.pop(card["symbol"], None)
            self._log(card["text"], "bad")
            self.phase = "end"

    def _a_buy(self, p, a, is_host):
        self._need_turn(p, "deal")
        c = self.card
        if c["type"] == "stock":
            if c.get("sellOnly"):
                raise GameError("이번 카드는 보유 주식 매도에만 사용할 수 있어요.")
            try:
                qty = int(a.get("qty", 0))
            except (TypeError, ValueError, OverflowError):
                qty = 0
            if qty <= 0 or qty > 100000:
                raise GameError("살 주식 수를 바르게 입력하세요.")
            cost = qty * c["price"]
            self._pay(p, cost, "주식")
            p["stocks"][c["symbol"]] = p["stocks"].get(c["symbol"], 0) + qty
            self._log(f"{p['name']} 님이 {D.STOCKS[c['symbol']]} {qty:,}주를 {won(cost)}에 샀어요.", "buy")
            # 주식 카드는 다른 사람이 팔 수 있도록 카드를 남겨 둔다
            c["bought"] = True
            self.phase = "dealDone"
        elif c["type"] == "asset":
            cash_before, loan_before = p["cash"], p["bankLoan"]
            self._pay(p, c["down"], "계약금")
            asset = {"id": self._next_asset, "kind": c["kind"], "name": c["name"], "cost": c["cost"],
                     "mortgage": c["cost"] - c["down"], "cf": c["cf"]}
            self._next_asset += 1
            p["assets"].append(asset)
            self._log(f"{p['name']} 님이 {c['name']}을(를) 샀어요! 불로소득 월 {won(c['cf'])}.", "buy")
            if self._manual(p) and c["cf"]:
                after = passive_income(p)
                self._ask(p, "passive", "불로소득", after,
                          "자산을 샀어요! 이제 한 달 불로소득은 얼마일까요?",
                          f"손익계산서 자산 목록의 월 현금흐름을 모두 더해요. (새 자산 +{won(c['cf'])})",
                          "손익계산서 자산 목록의 월 현금흐름을 모두 더해 보세요.",
                          f"기존 불로소득 {won(after - c['cf'])} + 새 자산 {won(c['cf'])} = {won(after)}",
                          ["passive", "income"])
            elif self._manual(p) and c["down"]:
                # 금·땅처럼 현금흐름이 없는 자산: 낸 돈만큼 현금이 줄어드는 것을 계산
                self._ask_cash(p, cash_before, loan_before, c["down"], c["name"], "구입",
                               f"{c['name']}을(를) 샀어요! 이제 현금은 얼마일까요?")
            self.card = None
            self.phase = "end"
        else:
            raise GameError("살 수 있는 카드가 아니에요.")

    def _a_pass(self, p, a, is_host):
        self._need_turn(p, "deal")
        if self.card and self.card["type"] == "stock":
            self.phase = "dealDone"
        else:
            self.card = None
            self.phase = "end"
        self._log(f"{p['name']} 님이 사지 않고 넘겼어요.")

    def _clear_stock_trade(self):
        self.stock_trade_id: int | None = None
        self.stock_sale_pending: set[str] = set()
        self.stock_sale_deadline = 0.0

    def stock_sale_remaining(self) -> float:
        if not self.stock_sale_pending:
            return 0.0
        if self.paused:  # 멈춘 동안은 시간이 줄지 않는다
            return self.pause_left
        return max(0.0, self.stock_sale_deadline - time.monotonic())

    def expire_stock_sale(self, trade_id: int) -> bool:
        if self.stock_trade_id != trade_id or not self.stock_sale_pending:
            return False
        self.stock_sale_pending.clear()
        self._check_escapes()
        self.version += 1
        return True

    def _a_skip_stock_sale(self, p, a, is_host):
        if a.get("tradeId") != self.stock_trade_id or p["id"] not in self.stock_sale_pending or not self.stock_sale_remaining():
            raise GameError("응답할 수 있는 주식 거래가 없어요.")
        self.stock_sale_pending.remove(p["id"])

    def _a_sell_stock(self, p, a, is_host):
        if self.status != "playing" or p["track"] != "rat" or self.phase not in ("deal", "dealDone") or not self.card \
                or self.card["type"] != "stock":
            raise GameError("지금은 주식을 팔 수 없어요. 주식 카드가 나왔을 때 팔 수 있어요.")
        if "tradeId" in a and a["tradeId"] != self.stock_trade_id:
            raise GameError("이 주식 거래는 끝났어요. 현재 카드를 확인해 주세요.")
        sym = self.card["symbol"]
        have = p.get("stocks", {}).get(sym, 0)
        try:
            qty = int(a.get("qty", 0))
        except (TypeError, ValueError, OverflowError):
            qty = 0
        if qty <= 0 or qty > have:
            raise GameError(f"팔 수 있는 주식은 {have:,}주예요.")
        gain = qty * self.card["price"]
        p["stocks"][sym] = have - qty
        if not p["stocks"][sym]:
            del p["stocks"][sym]
        self.stock_sale_pending.discard(p["id"])
        _change_cash(p, gain)
        self._log(f"{p['name']} 님이 {D.STOCKS[sym]} {qty:,}주를 {won(gain)}에 팔았어요.", "sell")

    # 시장
    def _market(self, p):
        card = self.decks["market"].draw()
        card["deck"] = "market"
        self.card = card
        self._log(f"시장 소식: {card['text']}", "card")
        if card["type"] == "boost":
            for q in (player for player in self.players if player["track"] == "rat"):
                for asset in q.get("assets", []):
                    if asset["kind"] == card["kind"]:
                        asset["cf"] = round(asset["cf"] + card["amount"], 4)
        elif card["type"] == "repair":
            n = sum(1 for asset in p["assets"] if asset["kind"] == card["kind"])
            if n:
                self._pay(p, n * card["amount"], "수리비")
                self._log(f"{p['name']} 님이 수리비 {won(n * card['amount'])}을 냈어요.", "bad")
            else:
                self._log(f"{p['name']} 님은 해당 부동산이 없어 아무 일도 없어요.")
        self.phase = "market"

    def _a_sell_asset(self, p, a, is_host):
        c = self.card
        if self.status != "playing" or p["track"] != "rat" or self.phase != "market" or not c or c["type"] != "offer":
            raise GameError("지금은 자산을 팔 수 없어요. 시장 카드에 매수 제안이 나왔을 때 팔 수 있어요.")
        asset = next((x for x in p.get("assets", []) if x["id"] == a.get("asset")), None)
        if asset is None or asset["kind"] != c["kind"]:
            raise GameError("이 제안으로 팔 수 있는 자산이 아니에요.")
        proceeds = c["price"] - asset["mortgage"]
        p["assets"].remove(asset)
        _change_cash(p, proceeds)
        self._log(f"{p['name']} 님이 {asset['name']}을(를) {won(c['price'])}에 팔았어요 "
                  f"(대출 {won(asset['mortgage'])} 갚고 {won(proceeds)} 받음).", "sell")
        if not self._has_payday_funds(p):
            self._settle_cash_shortfall(p)

    # 소비
    def _spend(self, p):
        card = self.decks["spend"].draw()
        card["deck"] = "spend"
        cost = card["cost"] * p["children"] if card.get("perChild") else card["cost"]
        card["paid"] = cost
        self.card = card
        if cost:
            cash_before, loan_before = p["cash"], p["bankLoan"]
            self._pay(p, cost, card["name"])
            self._log(f"{p['name']} 님 소비: {card['name']} {won(cost)}.", "bad")
            if self._manual(p):
                self._ask_cash(p, cash_before, loan_before, cost, card["name"], "소비",
                               "소비하고 나면 현금은 얼마일까요?")
        else:
            self._log(f"{p['name']} 님은 자녀가 없어 '{card['name']}' 지출이 없어요.")
        self.phase = "end"

    # 기부
    def _a_donate(self, p, a, is_host):
        self._need_turn(p, "charity")
        amount = round(total_income(p) * 0.1)
        self._pay(p, amount, "기부")
        p["charityTurns"] = D.CHARITY_TURNS
        self._log(f"{p['name']} 님이 수입의 10%인 {won(amount)}을 기부했어요. "
                  f"다음 {D.CHARITY_TURNS}번은 주사위 2개를 굴릴 수 있어요.", "good")
        self.phase = "end"

    def _a_skip_charity(self, p, a, is_host):
        self._need_turn(p, "charity")
        self._log(f"{p['name']} 님은 기부하지 않았어요.")
        self.phase = "end"

    # 대출
    def _a_borrow(self, p, a, is_host):
        if self.status != "playing" or p.get("track") != "rat":
            raise GameError("쳇바퀴에서만 은행 대출을 받을 수 있어요.")
        try:
            amount = int(a.get("amount", 0))
        except (TypeError, ValueError, OverflowError):
            amount = 0
        if amount <= 0 or amount % D.BANK_UNIT or amount > 1_000_000:
            raise GameError(f"대출은 {won(D.BANK_UNIT)} 단위로 받을 수 있어요.")
        self._borrow(p, amount)

    def _a_repay(self, p, a, is_host):
        if self.status != "playing" or p.get("track") != "rat":
            raise GameError("쳇바퀴에서만 빚을 갚을 수 있어요.")
        old = self.calc_checks.get(p["id"])
        # 갚기 전 총지출 (앞서 갚고 아직 계산하지 않았다면 그 전 값부터 이어서 계산)
        before = old["base"] if old and old["key"] == "expenses" else total_expenses(p)
        self._repay(p, a)
        after = total_expenses(p)
        if self._manual(p) and after != before:
            self._ask(p, "expenses", "총지출", after,
                      "빚을 갚았어요! 이제 한 달 총지출은 얼마일까요?",
                      "손익계산서의 지출 항목을 모두 더해요. 갚은 빚의 월 상환액(이자)은 이제 나가지 않아요.",
                      "손익계산서의 지출 항목을 모두 더해 보세요. 다 갚은 빚은 더 이상 매달 내지 않아요.",
                      f"갚기 전 총지출 {won(before)} − 줄어든 월 상환액 {won(before - after)} = {won(after)}",
                      ["expenses"])
            self.calc_checks[p["id"]]["base"] = before

    def _repay(self, p, a):
        key = a.get("loan")
        if not isinstance(key, str):
            raise GameError("갚을 빚을 고르세요.")
        if key == "bank":
            try:
                amount = int(a.get("amount", 0))
            except (TypeError, ValueError, OverflowError):
                amount = 0
            if amount <= 0 or amount % D.BANK_UNIT or amount > p["bankLoan"]:
                raise GameError(f"은행 대출은 {won(D.BANK_UNIT)} 단위로, 빌린 금액까지만 갚을 수 있어요.")
            if amount > p["cash"]:
                raise GameError("현금이 부족해요.")
            _change_cash(p, -amount)
            p["bankLoan"] -= amount
            self._log(f"{p['name']} 님이 은행 대출 {won(amount)}을 갚았어요.", "good")
        elif key in p["loans"]:
            loan = p["loans"][key]
            if loan["debt"] > p["cash"]:
                raise GameError(f"현금이 부족해요. {D.LOAN_NAMES[key]}을 다 갚으려면 {won(loan['debt'])}이 필요해요.")
            _change_cash(p, -loan["debt"])
            del p["loans"][key]
            # 직접 계산 모드에서는 줄어든 월 지출을 학생이 계산하므로 기록에 쓰지 않는다
            self._log(f"{p['name']} 님이 {D.LOAN_NAMES[key]} {won(loan['debt'])}을 모두 갚았어요!"
                      + ("" if self._manual(p) else f" 월 지출 -{won(loan['pay'])}."), "good")
        else:
            raise GameError("갚을 빚을 고르세요.")

    # 탈출
    def _check_escapes(self):
        if self.status != "playing":
            return
        for p in self.players:
            if p.get("track") != "rat" or p["cash"] < 0:
                continue
            if p is self.current and (self.phase == "drawCard" or self.stock_sale_remaining()):
                continue
            if passive_income(p) > total_expenses(p):
                self.escape_order += 1
                p["escaped"] = self.escape_order
                if self.settings["mode"] == "escape":
                    self._log(f"🎉 {p['name']} 님이 쳇바퀴를 탈출했어요! 불로소득 {won(passive_income(p))} > "
                              f"총지출 {won(total_expenses(p))}", "win")
                    self._finish(p, "escape")
                    return
                unit = D.FAST_ROUND_UNIT
                rounded_passive = (passive_income(p) + unit // 2) // unit * unit
                start_cf = rounded_passive * D.FAST_MULTIPLIER
                p["track"] = "fast"
                self.stock_sale_pending.discard(p["id"])
                p["pos"] = 0
                p["fast"] = {"cf": start_cf, "start": start_cf, "invests": []}
                p["cash"] = start_cf
                p["charityTurns"] = 0
                p["skipTurns"] = 0
                self._log(f"🎉 {p['name']} 님이 쳇바퀴를 탈출했어요! "
                          f"패스트트랙 시작 현금은 {won(start_cf)}입니다.", "win")
                if self.current is p and self.phase not in ("roll",):
                    self.payday = None
                    self.card = None
                    self._clear_stock_trade()
                    self.phase = "end"

    def setup_fast_preview(self, pid: str):
        """패스트트랙 미리 보기 방: 직업을 나눠 주고 pid 참가자를 바로 패스트트랙으로 보낸 뒤 그 사람 차례로 시작한다."""
        self._a_start(self.players[0], {}, True)
        for player in self.players:
            self.job_picks[player["id"]] = self.available_job_cards(player["id"])[0]
        for player in self.players:
            self._a_confirm_job(player, {}, True)
        p = self.get(pid)
        need = total_expenses(p) - passive_income(p) + D.FAST_ROUND_UNIT
        p["assets"].append({"id": 0, "kind": "preview", "name": "미리 보기용 사업", "cost": 0, "mortgage": 0, "cf": need})
        self.turn = self.players.index(p)
        self.phase = "roll"
        self._check_escapes()
        self._log("패스트트랙 미리 보기 방이에요. 주사위를 굴려 패스트트랙을 돌아보세요.", "big")

    # 자유 트랙
    def _move_fast(self, p, steps: int):
        size = len(D.FAST_BOARD)
        for i in range(1, steps + 1):
            idx = (p["pos"] + i) % size
            if D.FAST_BOARD[idx]["type"] == "payday":
                p["cash"] += p["fast"]["cf"]
                self._log(f"{p['name']} 님 자유 월급날! {won(p['fast']['cf'])}을 받았어요.", "pay")
        p["pos"] = (p["pos"] + steps) % size
        sp = D.FAST_BOARD[p["pos"]]
        self.card = dict(sp, deck="fast", pos=p["pos"])
        self.phase = "end"
        if sp["type"] == "payday":
            self._log(f"{p['name']} 님이 {steps}칸 움직여 자유 월급날에 도착했어요.")
        elif sp["type"] in ("invest", "venture"):
            owner = self.fast_owned.get(p["pos"])
            if owner:
                self._log(f"{p['name']} 님이 {sp['name']}에 도착했지만 이미 "
                          f"{self.get(owner)['name']} 님 소유예요.")
            else:
                self._log(f"{p['name']} 님이 {sp['name']}에 도착했어요 (투자금 {won(sp['cost'])}).", "card")
                self.phase = "fastAction"
        elif sp["type"] == "dream":
            dream = D.DREAMS_BY_ID[sp["dream"]]
            self.card["name"] = dream["name"]
            self.card["cost"] = dream["cost"]
            if p["dream"] == sp["dream"]:
                self._log(f"{p['name']} 님이 꿈 '{dream['name']}' 칸에 도착했어요! {won(dream['cost'])}이 있으면 이룰 수 있어요.", "card")
                self.phase = "fastAction"
            else:
                self._log(f"{p['name']} 님이 '{dream['name']}' 칸에 도착했어요. 내 꿈이 아니라 지나갑니다.")
        elif sp["type"] == "crisis":
            loss = p["cash"] // 2
            p["cash"] -= loss
            self._log(f"{p['name']} 님 위기: {sp['name']}! 현금 {won(loss)}을 잃었어요.", "bad")

    def _add_fast_investment(self, p, card):
        fast = p["fast"]
        fast["cf"] += card["cf"]
        fast["invests"].append({"name": card["name"], "gain": card["cf"], "total": fast["cf"]})
        self.fast_owned[card["pos"]] = p["id"]

    def _a_fast_buy(self, p, a, is_host):
        self._need_turn(p, "fastAction")
        c = self.card
        if p["cash"] < c["cost"]:
            raise GameError(f"현금이 부족해요. {won(c['cost'])}이 필요해요.")
        p["cash"] -= c["cost"]
        if c["type"] == "invest":
            self._add_fast_investment(p, c)
            self._log(f"{p['name']} 님이 {c['name']}에 투자했어요! 자유 현금흐름 +{won(c['cf'])}.", "buy")
        elif c["type"] == "venture":
            roll = self.rng.randint(1, 6)
            self.dice = [roll]
            self.roll_id += 1
            c["roll"] = roll
            if roll >= c["need"]:
                self._add_fast_investment(p, c)
                self._log(f"{p['name']} 님 {c['name']} 성공! (주사위 {roll}) 자유 현금흐름 +{won(c['cf'])}.", "good")
            else:
                self._log(f"{p['name']} 님 {c['name']} 실패… (주사위 {roll}, {c['need']} 이상 필요) "
                          f"투자금 {won(c['cost'])}을 잃었어요.", "bad")
        elif c["type"] == "dream":
            self._log(f"🏆 {p['name']} 님이 꿈 '{c['name']}'을(를) 이뤘어요!", "win")
            self._finish(p, "dream")
            return
        self.phase = "end"
        if p["fast"]["cf"] - p["fast"]["start"] >= D.FAST_GOAL:
            self._log(f"🏆 {p['name']} 님이 자유 현금흐름을 {won(D.FAST_GOAL)} 이상 늘려 승리했어요!", "win")
            self._finish(p, "cashflow")

    # 차례 넘기기
    def _a_end_turn(self, p, a, is_host):
        allowed_phases = ("end", "dealDone", "market", "fastAction")
        card = self.card or {}
        if self.phase == "deal" and (card.get("type") == "stock"
                                     or (card.get("type") == "asset" and card.get("kind") in D.REAL_ESTATE_KINDS)):
            allowed_phases += ("deal",)
        self._need_turn(p, *allowed_phases)
        if p["id"] in self.calc_checks:
            raise GameError(f"먼저 바뀐 {self.calc_checks[p['id']]['label']}을 계산해 입력하세요.")
        self._next_turn()

    def _a_force_skip(self, p, a, is_host):
        self._need_host(is_host)
        if self.status != "playing":
            raise GameError("게임 중이 아니에요.")
        self._need_stock_sale_responses()
        if self.phase == "drawCard":
            space = D.RAT_BOARD[self.current["pos"]]
            if space == "market":
                self._market(self.current)
                return
            if space == "spend":
                self._spend(self.current)
        self._log(f"방장이 {self.current['name']} 님 차례를 넘겼어요.")
        self._next_turn()

    def _need_stock_sale_responses(self):
        if self.stock_sale_remaining():
            raise GameError("다른 참가자가 주식 매도 여부를 결정하고 있어요.")

    def _next_turn(self):
        self._need_stock_sale_responses()
        if self.payday:
            self._log(f"{self.current['name']} 님이 월급 {won(self.payday['amount'])}을 수령하지 않고 차례를 마쳤어요.")
            self.payday = None
            self._settle_cash_shortfall(self.current)
        self.card = None
        # 차례를 넘기면 그 사람의 계산 문제는 없앤다 (다른 사람이 빚을 갚고 푸는 문제는 남긴다)
        self.calc_checks.pop(self.current["id"], None)
        self.calc_feedback.pop(self.current["id"], None)
        self._clear_stock_trade()
        self.dice = []
        self._advance_turn()

    def _advance_turn(self):
        n = len(self.players)
        for _ in range(n * (D.JOBLOSS_SKIP + 2)):
            self.turn = (self.turn + 1) % n
            q = self.current
            if q["skipTurns"] > 0:
                q["skipTurns"] -= 1
                self._log(f"{q['name']} 님은 실직 중이라 이번 차례를 쉽니다.")
                continue
            break
        self.phase = "roll"
        self._log(f"{self.current['name']} 님 차례입니다.", "turn")

    # 종료
    def _finish(self, winner, reason):
        if self.payday:
            self._settle_cash_shortfall(self.current)
        self.status = "ended"
        self.winner_id = winner["id"] if winner else None
        self.end_reason = reason
        self.phase = None
        self.payday = None
        self.paused = False
        self._clear_stock_trade()

    # 일시정지
    def _a_pause(self, p, a, is_host):
        self._need_host(is_host)
        if self.status != "playing":
            raise GameError("게임 중에만 멈출 수 있어요.")
        if self.paused:
            return
        self.pause_left = self.stock_sale_remaining()
        self.paused = True
        self._log("⏸ 선생님이 게임을 잠시 멈췄어요.", "big")

    def _a_resume(self, p, a, is_host):
        self._need_host(is_host)
        if not self.paused:
            return
        self.paused = False
        if self.stock_sale_pending:
            self.stock_sale_deadline = time.monotonic() + self.pause_left
        self.pause_left = 0.0
        self._log("▶ 게임을 다시 시작해요.", "big")

    def _a_end_game(self, p, a, is_host):
        self._need_host(is_host)
        if self.status != "playing":
            raise GameError("게임 중이 아니에요.")
        self._log("방장이 게임을 끝냈어요.", "big")
        self._finish(None, "host")

    def _a_back_to_lobby(self, p, a, is_host):
        self._need_host(is_host)
        if self.status != "ended":
            raise GameError("게임이 끝난 뒤에 할 수 있어요.")
        self.status = "lobby"
        self._reset_game_state()
        self._log("대기실로 돌아왔어요. 방장이 다시 시작할 수 있어요.", "big")

    def net_worth(self, p):
        """순자산 = 현금 + 자산(산 값) + 주식(마지막으로 나온 주가) − 모든 부채."""
        stocks = sum(qty * self.stock_prices.get(sym, 0) for sym, qty in p.get("stocks", {}).items())
        return round(p["cash"] + sum(a["cost"] for a in p["assets"]) + stocks - total_debt(p), 4)

    def ranking(self):
        # 우승자 > 패스트트랙 > 쳇바퀴. 쳇바퀴끼리는 탈출 진행률(불로소득 ÷ 총지출), 같으면 순자산.
        def key(p):
            if p["id"] == self.winner_id:
                return (3, 0, 0)
            if p.get("track") == "fast":
                return (2, p["fast"]["cf"] - p["fast"]["start"], -p["escaped"])
            exp = total_expenses(p) or 1
            return (1, passive_income(p) / exp, self.net_worth(p))
        return [p["id"] for p in sorted(self.players, key=key, reverse=True)]

    # ── 화면에 보낼 상태 ──────────────────────────────
    def public_player(self, p):
        out = {k: v for k, v in p.items() if k != "token"}
        if self.status == "drawing":
            pid = p["id"]
            job = self._drawn_job(pid) if pid in self.job_picks else None
            return {k: out[k] for k in ("id", "name", "color", "connected", "isNpc", "dream")} | {
                "jobGroup": self.job_groups[pid], "jobSlot": self.job_picks.get(pid),
                "jobName": job["name"] if job else None, "jobReady": pid in self.job_ready,
            }
        if self.status in ("playing", "ended") and "salary" in p:
            out["calc"] = {
                "passive": passive_income(p),
                "income": total_income(p),
                "expenses": total_expenses(p),
                "cashflow": monthly_cashflow(p),
                "bankInterest": bank_interest(p),
                "debt": total_debt(p),
                "netWorth": self.net_worth(p),
            }
        return out

    def state(self):
        sale_remaining_ms = ceil(self.stock_sale_remaining() * 1000)
        return {
            "code": self.code,
            "roomName": self.name,
            "status": self.status,
            "hostId": self.host_id,
            "settings": self.settings,
            "players": [self.public_player(p) for p in self.players],
            "spectators": [{"id": q["id"], "name": q["name"], "connected": q["connected"]} for q in self.spectators],
            "turn": self.current["id"] if self.status == "playing" and self.players else None,
            "phase": self.phase,
            "card": self.card,
            "stockTrade": {
                "id": self.stock_trade_id,
                "waiting": sorted(self.stock_sale_pending) if sale_remaining_ms else [],
                "remainingMs": sale_remaining_ms,
            } if self.stock_trade_id is not None else None,
            "dice": self.dice,
            "rollId": self.roll_id,
            "log": self.log[-40:],
            "winnerId": self.winner_id,
            "endReason": self.end_reason,
            "ranking": self.ranking() if self.status == "ended" else None,
            "fastOwned": {str(k): v for k, v in self.fast_owned.items()},
            # 직접 계산 모드: 답(금액)은 보내지 않는다
            "paused": self.paused,
            "paydayCount": self.payday["count"] if self.payday else 0,
            "calcChecks": {pid: {k: c[k] for k in ("player", "key", "label", "question", "how", "hide")}
                           for pid, c in self.calc_checks.items()},
            "calcFeedback": self.calc_feedback,
            "version": self.version,
        }
