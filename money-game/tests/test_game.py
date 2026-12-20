import random
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402

from game import data as D  # noqa: E402
from game.engine import GameError, Room, monthly_cashflow, passive_income, total_expenses  # noqa: E402
from game.npc import next_move  # noqa: E402


def make_room(n=3, mode="full", seed=1):
    room = Room("TEST", seed=seed)
    players = [room.add_player(f"p{i}") for i in range(n)]
    room.act(players[0]["id"], {"type": "setSettings", "mode": mode})
    room.act(players[0]["id"], {"type": "start"})
    for player in players:
        draw_job(room, player["id"])
    return room


def draw_job(room, pid):
    room.act(pid, {"type": "pickJob", "slot": room.available_job_cards(pid)[0]})
    room.act(pid, {"type": "confirmJob"})


def play_turn(room, rng):
    """현재 플레이어가 가능한 행동 중 하나를 골라 차례를 끝까지 진행한다."""
    for _ in range(20):
        if room.status != "playing":
            return
        p = room.current
        pid = p["id"]
        ph = room.phase
        if room.payday:
            room.act(pid, {"type": "claimPayday"})
        elif ph == "roll":
            room.act(pid, {"type": "roll", "dice": 2 if p["charityTurns"] > 0 and rng.random() < .5 else 1})
        elif ph == "drawCard":
            decks = D.RAT_CARD_DECKS[D.RAT_BOARD[p["pos"]]]
            room.act(pid, {"type": "drawCard", "deck": rng.choice(decks), "rollId": room.roll_id})
        elif ph == "deal":
            c = room.card
            if rng.random() < .7:
                room.act(pid, {"type": "buy", "qty": rng.choice([10, 50, 100])} if c["type"] == "stock" else {"type": "buy"})
            else:
                room.act(pid, {"type": "pass"})
        elif ph == "dealDone":
            for q in room.players:
                if q["track"] != "rat":
                    continue
                have = q.get("stocks", {}).get(room.card["symbol"], 0)
                if have and room.card["price"] >= 4:
                    room.act(q["id"], {"type": "sellStock", "qty": have})
            for seller_id in tuple(room.stock_sale_pending):
                room.act(seller_id, {"type": "skipStockSale", "tradeId": room.stock_trade_id})
            room.act(pid, {"type": "endTurn"})
        elif ph == "market":
            c = room.card
            if c["type"] == "offer":
                for q in list(room.players):
                    if q["track"] != "rat":
                        continue
                    for a in [a for a in q.get("assets", []) if a["kind"] == c["kind"]]:
                        if room.phase == "market" and c["price"] - a["mortgage"] > 0:
                            room.act(q["id"], {"type": "sellAsset", "asset": a["id"]})
            if room.status == "playing" and room.current["id"] == pid and room.phase in ("market", "end"):
                room.act(pid, {"type": "endTurn"})
        elif ph == "charity":
            room.act(pid, {"type": rng.choice(["donate", "skipCharity"])})
        elif ph == "fastAction":
            if p["cash"] >= room.card["cost"]:
                room.act(pid, {"type": "fastBuy"})
            if room.status == "playing" and room.phase in ("fastAction", "end"):
                room.act(pid, {"type": "endTurn"})
        elif ph == "end":
            # 가끔 빚을 갚는다
            for key, loan in list(p["loans"].items()) if p["track"] == "rat" else []:
                if p["cash"] > loan["debt"] + 500:
                    room.act(pid, {"type": "repay", "loan": key})
                    if room.status != "playing" or p["track"] != "rat":
                        break
            if room.status == "playing":
                room.act(pid, {"type": "endTurn"})
        if room.status != "playing" or room.current["id"] != pid or room.log[-1]["k"] == "turn":
            return
    raise AssertionError(f"차례가 끝나지 않음: phase={room.phase}")


@pytest.mark.parametrize("seed", range(40))
def test_random_games_finish_without_errors(seed):
    rng = random.Random(seed)
    room = make_room(n=rng.randint(1, 6), mode=rng.choice(["full", "escape"]), seed=seed)
    for _ in range(3000):
        if room.status != "playing":
            break
        play_turn(room, rng)
    state = room.state()
    assert "token" not in str(state["players"])
    if room.status == "ended":
        assert room.winner_id is not None
        assert state["ranking"][0] == room.winner_id


def test_start_values():
    room = make_room(n=2)
    for p in room.players:
        job = next(j for j in D.JOBS if j["id"] == p["jobId"])
        assert p["cash"] == job["savings"] + monthly_cashflow(p)
        assert passive_income(p) == 0
        assert p["dream"]


def test_job_draw_reveals_only_picked_cards_and_waits_for_everyone():
    room = Room("DRAW", seed=5)
    host = room.add_player("방장")
    guest = room.add_player("친구")
    room.act(host["id"], {"type": "start"})
    state = room.state()
    assert state["status"] == "drawing" and state["turn"] is None
    assert all(p["jobName"] is None and "salary" not in p for p in state["players"])
    assert "job_decks" not in state
    with pytest.raises(GameError):
        room.act(host["id"], {"type": "roll"})
    with pytest.raises(GameError):
        room.act(host["id"], {"type": "confirmJob"})
    with pytest.raises(GameError):
        room.act(host["id"], {"type": "pickJob", "slot": False})

    slot = 2
    room.act(host["id"], {"type": "pickJob", "slot": slot})
    shown = room.public_player(host)
    assert shown["jobSlot"] == slot and shown["jobName"] == room.job_decks[0][slot]["name"]
    with pytest.raises(GameError):
        room.act(host["id"], {"type": "pickJob", "slot": 0})
    with pytest.raises(GameError):
        room.act(guest["id"], {"type": "pickJob", "slot": slot})
    room.act(host["id"], {"type": "confirmJob"})
    assert room.status == "drawing" and room.public_player(host)["jobReady"]
    draw_job(room, guest["id"])
    assert room.status == "playing" and room.phase == "roll"
    assert host["jobName"] == shown["jobName"] and guest["jobName"] != host["jobName"]


def test_host_can_return_to_lobby_only_after_the_game_ends():
    room = Room("WAIT", seed=2)
    host = room.add_player("방장")
    room.act(host["id"], {"type": "start"})
    room.act(host["id"], {"type": "pickJob", "slot": 0})
    drawn = room.public_player(host)["jobName"]
    with pytest.raises(GameError):
        room.act(host["id"], {"type": "backToLobby"})
    assert room.status == "drawing" and room.public_player(host)["jobName"] == drawn
    room.act(host["id"], {"type": "confirmJob"})
    assert room.status == "playing"
    room.act(host["id"], {"type": "endGame"})
    room.act(host["id"], {"type": "backToLobby"})
    assert room.status == "lobby"


def test_payday_claim_only_during_own_turn_and_expires_when_skipped():
    room = make_room(n=2)
    player, other = room.players
    cash = player["cash"]
    player["pos"] = 5
    room.rng.randint = lambda a, b: 1
    room.act(player["id"], {"type": "roll"})
    assert room.phase == "end" and room.payday == {"count": 1, "amount": monthly_cashflow(player)}
    assert "payday" not in room.state()
    assert player["cash"] == cash
    with pytest.raises(GameError):
        room.act(other["id"], {"type": "claimPayday"})
    room.act(player["id"], {"type": "claimPayday"})
    assert player["cash"] == cash + monthly_cashflow(player)
    with pytest.raises(GameError):
        room.act(player["id"], {"type": "claimPayday"})

    room.act(player["id"], {"type": "endTurn"})
    cash = other["cash"]
    other["pos"] = 5
    room.act(other["id"], {"type": "roll"})
    room.act(other["id"], {"type": "endTurn"})
    assert room.payday is None and other["cash"] == cash
    with pytest.raises(GameError):
        room.act(player["id"], {"type": "claimPayday"})


def test_multiple_paydays_can_fund_landing_expenses_before_automatic_borrowing():
    room = make_room(n=1)
    player = room.current
    player.update(pos=1, charityTurns=1, cash=0)
    room.rng.randint = lambda a, b: 6
    amount = 2 * monthly_cashflow(player)
    room.decks["spend"].pile = [{"name": "지출", "cost": amount}]
    room.act(player["id"], {"type": "roll", "dice": 2})
    assert room.payday == {"count": 2, "amount": amount}
    assert room.phase == "drawCard" and room.card is None and player["cash"] == 0
    room.act(player["id"], {"type": "drawCard", "deck": "spend"})
    assert room.phase == "end" and room.card["paid"] == amount
    assert player["cash"] == -amount and player["bankLoan"] == 0
    room.act(player["id"], {"type": "claimPayday"})
    assert room.phase == "end" and room.card["paid"] == amount
    assert player["cash"] == player["bankLoan"] == 0


def test_ending_turn_without_collecting_still_applies_the_landing_expense():
    room = make_room(n=1)
    player = room.current
    player["cash"] = 0
    player["pos"] = len(D.RAT_BOARD) - 1
    room.rng.randint = lambda a, b: 3
    room.decks["spend"].pile = [{"name": "지출", "cost": 10}]
    room.act(player["id"], {"type": "roll"})
    room.act(player["id"], {"type": "drawCard", "deck": "spend"})
    assert room.phase == "end" and room.payday
    assert player["cash"] == -10 and player["bankLoan"] == 0
    room.act(player["id"], {"type": "endTurn"})
    assert player["cash"] == D.BANK_UNIT - 10 and player["bankLoan"] == D.BANK_UNIT
    assert room.payday is None


def test_market_opens_normally_with_an_unclaimed_payday():
    room = make_room(n=1)
    player = room.current
    player["pos"] = 5
    room.rng.randint = lambda a, b: 3
    room.decks["market"].pile = [{"type": "offer", "text": "매수 제안"}]
    room.act(player["id"], {"type": "roll"})
    assert room.phase == "drawCard" and room.card is None
    room.act(player["id"], {"type": "drawCard", "deck": "market"})
    assert room.phase == "market" and room.payday
    assert room.card["type"] == "offer"
    room.act(player["id"], {"type": "claimPayday"})
    assert room.phase == "market" and room.payday is None


@pytest.mark.parametrize("landing,deck,new_phase", [
    (1, "small", "deal"), (1, "big", "deal"), (2, "spend", "end"), (8, "market", "market"),
])
def test_rolling_waits_for_exactly_one_card_from_the_correct_deck(landing, deck, new_phase):
    room = make_room(n=2)
    actor, other = room.players
    actor["pos"] = landing - 1
    room.rng.randint = lambda a, b: 1
    room.decks["small"].pile = [{"type": "stock", "symbol": "HB", "price": 5}]
    room.decks["big"].pile = [dict(D.BIG_DEALS[0])]
    room.decks["market"].pile = [{"type": "offer", "text": "시장 매수 제안"}]
    room.decks["spend"].pile = [{"name": "지출", "cost": 10}]
    cash = actor["cash"]
    room.act(actor["id"], {"type": "roll"})
    assert actor["pos"] == landing and room.card is None and room.phase == "drawCard"
    assert actor["cash"] == cash
    piles = {size: list(pile.pile) for size, pile in room.decks.items()}
    with pytest.raises(GameError):
        room.act(other["id"], {"type": "drawCard", "deck": deck})
    with pytest.raises(GameError):
        room.act(actor["id"], {"type": "drawCard", "deck": deck, "rollId": room.roll_id - 1})
    wrong = "spend" if deck == "market" else "market"
    with pytest.raises(GameError):
        room.act(actor["id"], {"type": "drawCard", "deck": wrong})
    with pytest.raises(GameError):
        room.act(actor["id"], {"type": "endTurn"})
    assert all(room.decks[size].pile == pile for size, pile in piles.items())

    draw = {"type": "drawCard", "deck": deck, "rollId": room.roll_id}
    room.act(actor["id"], draw)
    assert room.phase == new_phase and room.card["deck"] == deck
    assert actor["cash"] == cash - (10 if deck == "spend" else 0)
    with pytest.raises(GameError):
        room.act(actor["id"], draw)
    if deck == "small":
        room.act(actor["id"], {"type": "endTurn"})
        assert room.current is other and not actor["stocks"]


@pytest.mark.parametrize("deck,kind,can_end", [
    ("small", "land", True), ("small", "oneroom", True), ("small", "villa", True),
    ("small", "condo_2_1", True), ("small", "house_3_2", True), ("big", "multi", True),
    ("big", "shop", True), ("big", "parking", True),
    ("small", "gold", False), ("small", "vending", False), ("big", "cafe", False),
])
def test_ending_turn_from_asset_offer(deck, kind, can_end):
    room = make_room(n=2)
    player, other = room.players
    cards = D.SMALL_DEALS if deck == "small" else D.BIG_DEALS
    offer = next(card for card in cards if card.get("kind") == kind)
    room.decks[deck].pile = [dict(offer)]
    player["pos"] = 1
    room.phase = "drawCard"
    before = player["cash"], player["bankLoan"], list(player["assets"])

    room.act(player["id"], {"type": "drawCard", "deck": deck})
    assert room.phase == "deal" and room.card["kind"] == kind
    if not can_end:
        with pytest.raises(GameError):
            room.act(player["id"], {"type": "endTurn"})
        assert room.current is player and room.card["kind"] == kind
        return
    room.act(player["id"], {"type": "endTurn"})

    assert room.current is other and room.card is None
    assert (player["cash"], player["bankLoan"], player["assets"]) == before


def test_host_advancing_an_absent_player_applies_their_expense():
    room = make_room(n=2)
    actor = room.current
    actor["pos"] = 1
    room.rng.randint = lambda a, b: 1
    room.decks["spend"].pile = [{"name": "지출", "cost": 10}]
    cash = actor["cash"]
    room.act(actor["id"], {"type": "roll"})
    room.act(room.host_id, {"type": "forceSkip"})
    assert actor["cash"] == cash - 10 and room.current is not actor


def test_negative_cashflow_is_paid_on_payday():
    room = make_room(n=1)
    player = room.current
    player.update(pos=5, cash=100, living=player["living"] + monthly_cashflow(player) + 50)
    room.rng.randint = lambda a, b: 1
    room.act(player["id"], {"type": "roll"})
    assert player["cash"] == 50 and room.payday is None


def test_only_current_player_can_roll():
    room = make_room(n=2)
    other = room.players[1]
    with pytest.raises(GameError):
        room.act(other["id"], {"type": "roll"})


def test_buy_asset_with_auto_loan_and_escape_mode():
    room = make_room(n=2, mode="escape")
    p = room.current
    p["cash"] = 100
    room.phase = "deal"
    room.card = dict(D.BIG_DEALS[0], deck="big")
    room.act(p["id"], {"type": "buy"})
    card = D.BIG_DEALS[0]
    shortfall = card["down"] - 100
    assert p["bankLoan"] == 2_940  # 부족한 2,900만원을 140만원 단위로 올림
    assert p["cash"] == p["bankLoan"] - shortfall
    assert p["assets"][0]["mortgage"] == card["cost"] - card["down"]
    # 불로소득을 크게 만들면 탈출 → 승리
    p["assets"][0]["cf"] = total_expenses(p) + 1
    room.act(p["id"], {"type": "endTurn"})
    assert room.status == "ended" and room.winner_id == p["id"]


def test_escape_to_fast_track_and_win_by_dream():
    room = make_room(n=2, mode="full")
    p = room.current
    p["assets"].append({"id": 999, "kind": "multi", "name": "x", "cost": 1, "mortgage": 0, "cf": 10000})
    room.phase = "end"
    room.act(p["id"], {"type": "endTurn"})
    assert p["track"] == "fast"
    assert p["fast"]["cf"] == 994_000
    # 꿈 칸에 세워 놓고 사기
    idx = next(i for i, s in enumerate(D.FAST_BOARD) if s.get("dream") == p["dream"])
    room.turn = room.players.index(p)
    p["pos"] = (idx - 2) % len(D.FAST_BOARD)
    room.rng.randint = lambda a, b: 1  # 주사위 1+1
    room.phase = "roll"
    room.act(p["id"], {"type": "roll"})
    assert room.phase == "fastAction"
    p["cash"] = 10 ** 7
    price = next(d["cost"] for d in D.DREAMS if d["id"] == p["dream"])
    room.act(p["id"], {"type": "fastBuy"})
    assert room.status == "ended" and room.end_reason == "dream"
    assert p["cash"] == 10 ** 7 - price


def test_dream_options_match_fast_track_tiles():
    dreams = {dream["id"]: dream["cost"] for dream in D.DREAMS}
    dream_tiles = [tile["dream"] for tile in D.FAST_BOARD if tile["type"] == "dream"]
    assert len(dream_tiles) == len(set(dream_tiles)) == len(dreams) == 23
    assert len(D.FAST_BOARD) == 38
    assert set(dream_tiles) == dreams.keys()
    assert all(dream["cost"] > 0 and any("가" <= c <= "힣" for c in dream["name"]) for dream in D.DREAMS)
    assert all(dream["description"].strip() for dream in D.DREAMS)
    assert dreams["spa_trip"] == 21_000 and dreams["ocean"] == 35_000
    assert dreams["children_hospital"] == 70_000 and dreams["basketball_team"] == 38_500_000


def test_fast_track_pays_rounded_income_and_wins_at_exact_goal():
    room = make_room(n=1, mode="full")
    p = room.current
    p["assets"].append({"id": 999, "kind": "multi", "name": "x", "cost": 1, "mortgage": 0, "cf": 10_010})
    room.phase = "end"
    p["cash"] = 9_999
    room.act(p["id"], {"type": "endTurn"})
    fast = p["fast"]
    assert fast["start"] == fast["cf"] == 1_008_000
    assert p["cash"] == fast["start"]

    room.rng.randint = lambda a, b: 1
    p["pos"] = len(D.FAST_BOARD) - 1  # Pass the first payday.
    cash_before_move = p["cash"]
    room.act(p["id"], {"type": "roll"})
    assert p["cash"] - cash_before_move == fast["start"]
    room.act(p["id"], {"type": "endTurn"})

    hotel = next(i for i, tile in enumerate(D.FAST_BOARD) if tile.get("name") == "호텔 리모델링")
    p["pos"] = (hotel - 2) % len(D.FAST_BOARD)
    room.act(p["id"], {"type": "roll"})
    room.act(p["id"], {"type": "fastBuy"})
    assert room.status == "playing"
    assert fast["invests"][0] == {"name": "호텔 리모델링", "gain": 4_500, "total": 1_012_500}

    room.act(p["id"], {"type": "endTurn"})
    mall = next(i for i, tile in enumerate(D.FAST_BOARD) if tile.get("name") == "쇼핑몰 지분")
    p["pos"] = (mall - 2) % len(D.FAST_BOARD)
    room.act(p["id"], {"type": "roll"})
    room.act(p["id"], {"type": "fastBuy"})
    assert fast["cf"] - fast["start"] == 7_000
    assert fast["invests"][1] == {"name": "쇼핑몰 지분", "gain": 2_500, "total": 1_015_000}
    assert room.status == "ended" and room.end_reason == "cashflow"


def test_fast_venture_remains_open_until_first_success_and_crisis_costs_half():
    room = make_room(n=1)
    p = room.current
    p["assets"].append({"id": 999, "kind": "multi", "name": "x", "cost": 1, "mortgage": 0, "cf": 10_000})
    room.phase = "end"
    room.act(p["id"], {"type": "endTurn"})
    venture = next(i for i, tile in enumerate(D.FAST_BOARD) if tile["type"] == "venture")
    cash_before_venture = p["cash"]
    p["pos"] = venture - 1
    room._move_fast(p, 1)
    room.rng.randint = lambda a, b: 1
    room.act(p["id"], {"type": "fastBuy"})
    assert venture not in room.fast_owned
    assert p["cash"] == cash_before_venture - D.FAST_BOARD[venture]["cost"]

    p["pos"] = venture - 1
    room._move_fast(p, 1)
    room.rng.randint = lambda a, b: 6
    room.act(p["id"], {"type": "fastBuy"})
    assert room.fast_owned[venture] == p["id"]
    p["pos"] = venture - 1
    room._move_fast(p, 1)
    assert room.phase == "end"

    lawsuit = next(i for i, tile in enumerate(D.FAST_BOARD) if tile.get("name") == "소송")
    p["pos"] = lawsuit - 1
    p["cash"] = 100_000
    room._move_fast(p, 1)
    assert p["cash"] == 50_000


def test_fast_track_players_cannot_sell_rat_track_holdings():
    room = make_room(n=2)
    rat, fast = room.players
    fast["stocks"]["HB"] = 10
    fast["assets"].append({"id": 99, "kind": "land", "name": "x", "cost": 1, "mortgage": 0, "cf": 10_000})
    room.act(rat["id"], {"type": "borrow", "amount": D.BANK_UNIT})
    assert fast["track"] == "fast"
    cash = fast["cash"]

    room.card = {"type": "stock", "symbol": "HB", "price": 5, "deck": "small"}
    room.phase = "deal"
    with pytest.raises(GameError):
        room.act(fast["id"], {"type": "sellStock", "qty": 10})
    room.card = {"type": "offer", "kind": "land", "price": 8000, "deck": "market"}
    room.phase = "market"
    with pytest.raises(GameError):
        room.act(fast["id"], {"type": "sellAsset", "asset": 99})
    assert fast["cash"] == cash


def test_stock_sell_by_other_player_and_market_sale():
    room = make_room(n=2)
    a, b = room.players
    room.turn = 0
    room.phase = "deal"
    room.card = {"type": "stock", "symbol": "HB", "price": 5, "deck": "small"}
    b["stocks"]["HB"] = 100
    room.act(b["id"], {"type": "sellStock", "qty": 40})
    assert b["stocks"]["HB"] == 60
    with pytest.raises(GameError):
        room.act(b["id"], {"type": "sellStock", "qty": 61})
    # 시장 매수 제안
    b["assets"].append({"id": 77, "kind": "land", "name": "땅", "cost": 2000, "mortgage": 0, "cf": 0})
    room.phase = "market"
    room.card = {"type": "offer", "kind": "land", "price": 8000, "deck": "market"}
    cash = b["cash"]
    room.act(b["id"], {"type": "sellAsset", "asset": 77})
    assert b["cash"] == cash + 8000 and not b["assets"]


@pytest.mark.parametrize("pass_before_end", [True, False])
def test_stock_card_stays_open_until_other_connected_shareholders_respond(pass_before_end):
    room = make_room(n=4)
    buyer, seller, holder, offline = room.players
    for player in (buyer, seller, holder):
        player["connected"] = True
    for player in room.players:
        player["stocks"]["HB"] = 100
    room.decks["small"].pile = [{"type": "stock", "symbol": "HB", "price": 5}]
    buyer["pos"] = 1
    room.phase = "drawCard"
    room.act(buyer["id"], {"type": "chooseDeal", "size": "small"})
    trade = room.state()["stockTrade"]
    action = {"tradeId": trade["id"]}
    assert set(trade["waiting"]) == {seller["id"], holder["id"]}
    assert 0 < trade["remainingMs"] <= 20_000 and offline["id"] not in trade["waiting"]
    if pass_before_end:
        room.act(buyer["id"], {"type": "pass"})
    with pytest.raises(GameError, match="주식 매도 여부"):
        room.act(buyer["id"], {"type": "endTurn"})
    with pytest.raises(GameError):
        room.act(room.host_id, {"type": "forceSkip"})
    with pytest.raises(GameError):
        room.act(seller["id"], {"type": "sellStock", "qty": 1, "tradeId": trade["id"] - 1})

    cash = seller["cash"]
    room.act(seller["id"], {"type": "sellStock", "qty": 40, **action})
    assert seller["stocks"]["HB"] == 60 and seller["cash"] == cash + 200
    assert room.state()["stockTrade"]["waiting"] == [holder["id"]]
    with pytest.raises(GameError):
        room.act(buyer["id"], {"type": "endTurn"})
    room.act(holder["id"], {"type": "skipStockSale", **action})
    assert holder["stocks"]["HB"] == 100 and room.state()["stockTrade"]["waiting"] == []
    room.act(buyer["id"], {"type": "endTurn"})
    assert room.state()["stockTrade"] is None and room.current is seller


@pytest.mark.parametrize("respond", [True, False])
def test_npc_waits_for_stock_sale_response_or_timeout(monkeypatch, respond):
    import game.engine as engine
    import server

    monkeypatch.setattr(server, "NPC_MOVE_DELAY", 0.01)
    monkeypatch.setattr(engine, "STOCK_SALE_SECONDS", 20 if respond else 0.25)
    with TestClient(server.app) as client:
        host = client.post("/api/rooms", json={"name": "매도 검증"}).json()
        room = server.rooms[host["code"]]
        host_id = host["playerId"]
        room.act(host_id, {"type": "addNpc"})
        room.act(host_id, {"type": "start"})
        draw_job(room, host_id)
        room.act(*next_move(room))
        npc = next(p for p in room.players if p["isNpc"])
        room.turn = room.players.index(npc)
        npc["cash"] = 1_000
        npc["pos"] = 0
        room.rng.randint = lambda a, b: 1
        room.get(host_id)["stocks"]["HB"] = 10
        room.decks["small"].pile = [{"type": "stock", "symbol": "HB", "price": 4}]
        with client.websocket_connect(f"/ws/{room.code}?token={host['token']}") as ws:
            phases = [ws.receive_json()["state"] for _ in range(4)]
            assert [s["phase"] for s in phases] == ["roll", "drawCard", "deal", "dealDone"]
            trade = phases[-1]["stockTrade"]
            assert trade["waiting"] == [host_id]
            cash_before = room.get(host_id)["cash"]
            if respond:
                ws.send_json({"type": "sellStock", "qty": 5, "tradeId": trade["id"]})
            released = ws.receive_json()["state"]
            assert released["turn"] == npc["id"] and released["stockTrade"]["waiting"] == []
            moved = ws.receive_json()["state"]
            assert moved["phase"] == "roll" and moved["turn"] == host_id
            assert room.get(host_id)["cash"] == cash_before + (20 if respond else 0)


def test_repay_and_borrow():
    room = make_room(n=1)
    p = room.current
    p["cash"] = 100000
    before = total_expenses(p)
    pay = p["loans"]["car"]["pay"]
    room.act(p["id"], {"type": "repay", "loan": "car"})
    assert total_expenses(p) == before - pay
    room.act(p["id"], {"type": "borrow", "amount": 420})
    assert p["bankLoan"] == 420 and total_expenses(p) == before - pay + 42
    room.act(p["id"], {"type": "repay", "loan": "bank", "amount": 140})
    assert p["bankLoan"] == 280 and total_expenses(p) == before - pay + 28
    with pytest.raises(GameError):
        room.act(p["id"], {"type": "borrow", "amount": 150})


def test_lobby_rules():
    room = Room("LOBB")
    host = room.add_player("방장")
    guest = room.add_player("손님")
    with pytest.raises(GameError):
        room.add_player("손님")
    with pytest.raises(GameError):
        room.act(guest["id"], {"type": "start"})
    room.act(host["id"], {"type": "kick", "player": guest["id"]})
    assert len(room.players) == 1
    room.act(host["id"], {"type": "start"})
    with pytest.raises(GameError):
        room.add_player("늦은사람")


def test_large_room_can_join_deal_jobs_and_complete_a_turn():
    room = Room("MANY", seed=5)
    n = 2 * len(D.JOBS) + 1
    joined = [room.add_player(f"참가자 {i}") for i in range(n)]
    host = joined[0]
    removed = joined.pop(8)
    room.act(host["id"], {"type": "kick", "player": removed["id"]})
    joined.append(room.add_player("재참가자"))
    assert len({p["color"] for p in joined}) == n

    room.act(host["id"], {"type": "start"})
    for player in joined:
        draw_job(room, player["id"])
    assert room.status == "playing"
    assert len(room.state()["players"]) == n
    job_ids = {job["id"] for job in D.JOBS}
    assert {p["jobId"] for p in joined[:len(D.JOBS)]} == job_ids
    assert {p["jobId"] for p in joined[len(D.JOBS):2 * len(D.JOBS)]} == job_ids
    assert joined[-1]["jobId"] in job_ids

    first = room.current["id"]
    room.rng.randint = lambda a, b: 2  # From the start to a mandatory spending tile.
    room.act(first, {"type": "roll"})
    room.act(first, {"type": "drawCard", "deck": "spend"})
    room.act(first, {"type": "endTurn"})
    assert room.current["id"] != first and room.phase == "roll"


def test_only_a_solo_host_can_add_one_npc_and_remove_it_again():
    room = Room("SOLO", seed=4)
    host = room.add_player("방장")
    guest = room.add_player("손님")
    with pytest.raises(GameError):
        room.act(guest["id"], {"type": "addNpc"})
    with pytest.raises(GameError):
        room.act(host["id"], {"type": "addNpc"})
    room.act(host["id"], {"type": "kick", "player": guest["id"]})
    room.act(host["id"], {"type": "addNpc"})
    npc = room.players[1]
    assert npc["isNpc"] and npc["connected"] and npc["token"] is None
    assert room.by_token("") is None and npc["dream"] in D.DREAMS_BY_ID
    with pytest.raises(GameError):
        room.act(host["id"], {"type": "addNpc"})
    room.act(host["id"], {"type": "kick", "player": npc["id"]})
    assert room.players == [host]


@pytest.mark.parametrize("mode", ["full", "escape"])
def test_npc_uses_game_actions_in_both_modes(mode):
    rng = random.Random(10)
    room = Room("TEST", seed=10, mode=mode)
    host = room.add_player("방장")
    room.act(host["id"], {"type": "addNpc"})
    room.act(host["id"], {"type": "start"})
    draw_job(room, host["id"])
    room.act(*next_move(room))
    automated_turns = 0
    for _ in range(3000):
        if room.status != "playing":
            break
        player = room.current
        if not player["isNpc"]:
            play_turn(room, rng)
            continue
        automated_turns += 1
        for _ in range(15):
            if room.status != "playing" or room.current is not player:
                break
            move = next_move(room)
            assert move is not None and move[0] == player["id"]
            room.act(*move)
        assert room.status != "playing" or room.current is not player
    assert automated_turns > 0 and room.status == "ended"


def test_server_advances_npc_turn_without_commands_from_the_host(monkeypatch):
    import server

    monkeypatch.setattr(server, "NPC_MOVE_DELAY", 0.01)
    with TestClient(server.app) as client:
        host = client.post("/api/rooms", json={"name": "혼자 하는 참가자"}).json()
        room = server.rooms[host["code"]]
        shuffle = room.rng.shuffle
        room.rng.shuffle = lambda items: items.reverse() if items is room.players else shuffle(items)
        room.rng.randint = lambda a, b: 1
        with client.websocket_connect(f"/ws/{room.code}?token={host['token']}") as ws:
            assert ws.receive_json()["state"]["status"] == "lobby"
            ws.send_json({"type": "addNpc"})
            lobby = ws.receive_json()["state"]
            npc = next(p for p in lobby["players"] if p["isNpc"])
            assert len(lobby["players"]) == 2 and "token" not in npc
            ws.send_json({"type": "start"})
            drawing = ws.receive_json()["state"]
            assert drawing["status"] == "drawing"
            npc_prepared = ws.receive_json()["state"]
            assert next(p for p in npc_prepared["players"] if p["isNpc"])["jobReady"]
            ws.send_json({"type": "pickJob", "slot": 1})
            drawn = ws.receive_json()["state"]
            assert next(p for p in drawn["players"] if p["id"] == host["playerId"])["jobName"]
            ws.send_json({"type": "confirmJob"})
            playing = ws.receive_json()["state"]
            assert playing["status"] == "playing" and playing["turn"] == npc["id"]
            rolled = ws.receive_json()["state"]
            assert rolled["dice"] == [1] and rolled["phase"] == "drawCard" and rolled["card"] is None
            for _ in range(6):
                playing = ws.receive_json()["state"]
                if playing["turn"] == host["playerId"]:
                    break
            assert playing["phase"] == "roll" and playing["turn"] == host["playerId"]
            assert next(p for p in playing["players"] if p["isNpc"])["pos"] == 1


def test_room_setup_keeps_room_details_separate_and_requires_dream_before_join():
    import server

    with TestClient(server.app) as client:
        result = client.post("/api/rooms/setup", json={"roomName": "  경제 수업  ", "mode": "escape"})
        assert result.status_code == 200
        setup = result.json()
        code = setup["code"]
        url = f"/api/rooms/{code}"
        room = server.rooms[code]
        assert not room.players and room.host_id is None
        assert client.get(url).status_code == 409
        assert client.post(url + "/join", json={"name": "참가자", "dream": "ocean"}).status_code == 409
        assert client.post(url + "/join", json={"name": "참가자", "dream": "ocean", "hostSetupToken": "다른 방"}).status_code == 403

        host_body = {"name": "선생님", "hostSetupToken": setup["hostSetupToken"]}
        assert client.post(url + "/join", json=host_body).status_code == 400
        assert not room.players
        host_body["dream"] = "children_hospital"
        client_host = client.post(url + "/join", json=host_body)
        assert client_host.status_code == 200
        host = client_host.json()
        assert client.post(url + "/join", json=host_body).json() == host
        assert client.get(url).json() == {"code": code, "roomName": "경제 수업", "mode": "escape", "calc": "auto"}

        assert client.post(url + "/join", json={"name": "학생"}).status_code == 400
        guest = client.post(url + "/join", json={"name": "학생", "dream": "children_hospital"})
        assert guest.status_code == 200
        state = room.state()
        assert state["roomName"] == "경제 수업" and state["status"] == "lobby"
        assert [(p["name"], p["dream"]) for p in state["players"]] == [
            ("선생님", "children_hospital"), ("학생", "children_hospital"),
        ]
        assert setup["hostSetupToken"] not in str(state)
        with pytest.raises(GameError):
            room.act(host["playerId"], {"type": "setSettings", "mode": "full"})
        with pytest.raises(GameError):
            room.act(guest.json()["playerId"], {"type": "start"})
        room.act(host["playerId"], {"type": "start"})
        assert room.status == "drawing" and room.settings["mode"] == "escape"


def test_server_multiplayer_flow():
    import server
    client = TestClient(server.app)
    r = client.post("/api/rooms", json={"name": "선생님"}).json()
    code = r["code"]
    r2 = client.post(f"/api/rooms/{code}/join", json={"name": "학생"}).json()
    assert client.post("/api/rooms/ZZZZ/join", json={"name": "x"}).status_code == 404
    with client.websocket_connect(f"/ws/{code}?token={r['token']}") as host, \
            client.websocket_connect(f"/ws/{code}?token={r2['token']}") as guest:
        def latest(ws):
            m = ws.receive_json()
            while m["type"] != "state":
                m = ws.receive_json()
            return m
        latest(host)
        latest(host)
        latest(guest)
        guest.send_json({"type": "start"})
        assert guest.receive_json()["type"] == "error"
        host.send_json({"type": "start"})
        s = latest(host)["state"]
        assert s["status"] == "drawing"
        g = latest(guest)
        assert g["you"] == r2["playerId"] and g["state"]["status"] == "drawing"
        for ws, other, slot in ((host, guest, 0), (guest, host, 1)):
            ws.send_json({"type": "pickJob", "slot": slot})
            assert latest(ws)["state"]["status"] == "drawing"
            assert latest(other)["state"]["status"] == "drawing"
            ws.send_json({"type": "confirmJob"})
            s = latest(ws)["state"]
            latest(other)
        assert s["status"] == "playing"
        assert all("token" not in p for p in s["players"])
    with client.websocket_connect(f"/ws/{code}?token=wrong") as bad:
        assert bad.receive_json()["type"] == "gone"


def test_fast_preview_room_starts_on_fast_track_with_my_turn():
    import server

    with TestClient(server.app) as client:
        me = client.post("/api/rooms/fast-preview", json={}).json()
        room = server.rooms[me["code"]]
        player = room.get(me["playerId"])
        assert room.status == "playing"
        assert player["track"] == "fast" and player["pos"] == 0
        assert room.current is player and room.phase == "roll"
        room.act(player["id"], {"type": "roll"})
        assert room.get(player["id"])["track"] == "fast"


def test_dream_prices_for_jet_and_basketball_team():
    jet = next(d for d in D.DREAMS if d["id"] == "private_jet")
    team = next(d for d in D.DREAMS if d["id"] == "basketball_team")
    assert jet["cost"] == 11_200_000   # 1,120억원
    assert team["cost"] == 38_500_000  # 3,850억원


def test_ledger_records_what_changed_and_payday_shows_formula():
    room = Room("LDGR", seed=3)
    a = room.add_player("가")
    room.add_player("나")
    room.act(a["id"], {"type": "start"})
    for i, q in enumerate(room.players):
        room.act(q["id"], {"type": "pickJob", "slot": i})
    for q in room.players:
        room.act(q["id"], {"type": "confirmJob"})
    p = room.current
    assert p["ledger"] == []
    room.payday = {"count": 2, "amount": 2 * monthly_cashflow(p)}
    cash = p["cash"]
    room.act(p["id"], {"type": "claimPayday"})
    entry = p["ledger"][-1]
    assert entry["n"] == 1 and "총수입" in entry["title"] and "× 2번" in entry["title"]
    change = next(c for c in entry["changes"] if c["key"] == "cash")
    assert change["delta"] == p["cash"] - cash and change["after"] == p["cash"]
    room.act(p["id"], {"type": "borrow", "amount": D.BANK_UNIT})
    keys = {c["key"] for c in p["ledger"][-1]["changes"]}
    assert {"cash", "expenses", "cashflow", "debt"} <= keys and "passive" not in keys


def test_spectator_host_watches_without_playing():
    import server

    with TestClient(server.app) as client:
        setup = client.post("/api/rooms/setup", json={"roomName": "교실", "mode": "full"}).json()
        spec = client.post(f"/api/rooms/{setup['code']}/join",
                           json={"name": "관전", "spectate": True, "hostSetupToken": setup["hostSetupToken"]}).json()
        room = server.rooms[setup["code"]]
        assert room.host_id == spec["playerId"] and room.players == []
        # 같은 개설 정보로 다시 들어오면 같은 관전 자리로
        again = client.post(f"/api/rooms/{setup['code']}/join",
                            json={"name": "관전", "spectate": True, "hostSetupToken": setup["hostSetupToken"]}).json()
        assert again["playerId"] == spec["playerId"]
        with pytest.raises(GameError):
            room.act(spec["playerId"], {"type": "start"})  # 참가자가 없으면 시작 불가
        student = client.post(f"/api/rooms/{setup['code']}/join", json={"name": "학생", "dream": D.DREAMS[0]["id"]}).json()
        room.act(spec["playerId"], {"type": "addNpc"})
        room.act(spec["playerId"], {"type": "start"})
        assert room.status == "drawing" and len(room.players) == 2
        with pytest.raises(GameError):
            room.act(spec["playerId"], {"type": "roll"})
        assert room.state()["spectators"][0]["id"] == spec["playerId"]
        with client.websocket_connect(f"/ws/{setup['code']}?token={spec['token']}") as ws:
            msg = ws.receive_json()
            assert msg["type"] == "state" and msg["you"] == spec["playerId"]
        assert student["playerId"] in {p["id"] for p in room.players}


def test_spectator_host_can_watch_npcs_only_game():
    from game.npc import next_move

    room = Room("NPCW", seed=3)
    spec = room.add_spectator()
    for _ in range(4):
        room.act(spec["id"], {"type": "addNpc"})
    assert [p["name"] for p in room.players] == ["컴퓨터 1", "컴퓨터 2", "컴퓨터 3", "컴퓨터 4"]
    with pytest.raises(GameError):
        room.act(spec["id"], {"type": "addNpc"})
    room.act(spec["id"], {"type": "start"})
    movers = set()
    for _ in range(400):
        move = next_move(room)
        if move is None:
            break
        if room.status == "playing" and move[1]["type"] == "roll":
            movers.add(move[0])
        room.act(*move)
        if len(movers) == 4:
            break
    assert room.status == "playing" and len(movers) == 4


def test_fast_track_ledger_records_cash_and_free_cashflow():
    import server

    with TestClient(server.app) as client:
        me = client.post("/api/rooms/fast-preview", json={}).json()
        room = server.rooms[me["code"]]
        player = room.get(me["playerId"])
        before = room._ledger_snapshot()
        player["cash"] += 1_000
        player["fast"]["cf"] += 500
        room._record_ledger(before, room.log_count)
        last = player["ledger"][-1]
        assert {c["key"]: c["delta"] for c in last["changes"]} == {"cash": 1_000, "fastcf": 500}


def test_manual_calc_payday_needs_the_right_amount_and_hints():
    room = make_room(2)
    room.settings["calc"] = "manual"
    p = room.current
    room.payday = {"count": 1, "amount": monthly_cashflow(p)}
    cash = p["cash"]
    with pytest.raises(GameError):
        room.act(p["id"], {"type": "claimPayday", "answer": "많이"})
    room.act(p["id"], {"type": "claimPayday", "answer": 1})
    assert p["cash"] == cash and room.payday and "총수입" in room.state()["calcFeedback"][p["id"]]["text"]
    assert room.state()["paydayCount"] == 1 and "amount" not in str(room.state()["calcFeedback"])
    room.act(p["id"], {"type": "claimPayday", "answer": 2})
    assert "계산식" in room.state()["calcFeedback"][p["id"]]["text"]
    room.act(p["id"], {"type": "claimPayday", "answer": f"{monthly_cashflow(p):,}"})
    assert p["cash"] == cash + monthly_cashflow(p) and room.payday is None and p["id"] not in room.calc_feedback


def test_manual_calc_asks_passive_income_after_buying_asset():
    room = make_room(2)
    room.settings["calc"] = "manual"
    p = room.current
    p["cash"] = 100_000
    room.phase = "deal"
    room.card = {"type": "asset", "kind": "oneroom", "name": "원룸", "cost": 9000, "down": 900, "cf": 40}
    room.act(p["id"], {"type": "buy"})
    state = room.state()
    assert state["calcChecks"][p["id"]]["key"] == "passive" and "answer" not in state["calcChecks"][p["id"]]
    with pytest.raises(GameError):
        room.act(p["id"], {"type": "endTurn"})
    room.act(p["id"], {"type": "answerCalc", "answer": passive_income(p) + 1})
    assert p["id"] in room.calc_checks
    room.act(p["id"], {"type": "answerCalc", "answer": passive_income(p)})
    assert p["id"] not in room.calc_checks
    room.act(p["id"], {"type": "endTurn"})


def test_auto_calc_room_keeps_one_click_payday():
    room = make_room(2)
    p = room.current
    room.payday = {"count": 2, "amount": 2 * monthly_cashflow(p)}
    cash = p["cash"]
    room.act(p["id"], {"type": "claimPayday"})
    assert p["cash"] == cash + 2 * monthly_cashflow(p)


def test_host_pause_blocks_players_and_npcs_until_resume():
    room = Room("PAUS", seed=2)
    spec = room.add_spectator()
    for _ in range(2):
        room.act(spec["id"], {"type": "addNpc"})
    student = room.add_player("학생")
    room.act(spec["id"], {"type": "start"})
    while next_move(room):
        room.act(*next_move(room))
    draw_job(room, student["id"])
    room.act(spec["id"], {"type": "pause"})
    assert room.state()["paused"] and next_move(room) is None
    with pytest.raises(GameError):
        room.act(room.current["id"], {"type": "roll"})
    with pytest.raises(GameError):
        room.act(student["id"], {"type": "pause"})  # 방장만
    room.act(spec["id"], {"type": "resume"})
    assert not room.paused
    room.act(room.current["id"], {"type": "roll"})


def test_pause_freezes_stock_sale_timer():
    room = make_room(2)
    room.stock_sale_pending = {room.players[1]["id"]}
    room.stock_sale_deadline = __import__("time").monotonic() + 10
    room.act(room.host_id, {"type": "pause"})
    left = room.stock_sale_remaining()
    assert 9 < left <= 10 and room.stock_sale_remaining() == left
    room.act(room.host_id, {"type": "resume"})
    assert 9 < room.stock_sale_remaining() <= 10


def test_manual_calc_spend_card_asks_cash_left():
    room = make_room(2)
    room.settings["calc"] = "manual"
    p = room.current
    p["cash"] = 500
    room.decks["spend"].draw = lambda: {"type": "spend", "name": "새 운동화", "cost": 30}
    room._spend(p)
    check = room.state()["calcChecks"][p["id"]]
    assert check["key"] == "cash" and check["hide"] == ["cash"] and "answer" not in check
    with pytest.raises(GameError):
        room.act(p["id"], {"type": "endTurn"})
    room.act(p["id"], {"type": "answerCalc", "answer": 480})
    assert p["id"] in room.calc_checks  # 틀림
    room.act(p["id"], {"type": "answerCalc", "answer": 470})
    assert p["id"] not in room.calc_checks
    room.act(p["id"], {"type": "endTurn"})


def test_manual_calc_spend_card_with_auto_loan_counts_the_loan():
    room = make_room(2)
    room.settings["calc"] = "manual"
    p = room.current
    p["cash"] = 10
    room.decks["spend"].draw = lambda: {"type": "spend", "name": "가전제품", "cost": 100}
    room._spend(p)
    assert p["bankLoan"] > 0 and room.calc_checks[p["id"]]["answer"] == p["cash"]
    assert "은행 대출" in room.calc_checks[p["id"]]["formula"]


def test_manual_calc_remembers_payday_cashflow_until_it_changes():
    room = make_room(2)
    room.settings["calc"] = "manual"
    p = room.current
    room.payday = {"count": 1, "amount": monthly_cashflow(p)}
    assert p.get("knownCashflow") is None
    room.act(p["id"], {"type": "claimPayday", "answer": monthly_cashflow(p)})
    assert p["knownCashflow"] == monthly_cashflow(p)


def test_manual_calc_repaying_debt_asks_new_total_expenses_even_off_turn():
    room = make_room(2)
    room.settings["calc"] = "manual"
    other = next(q for q in room.players if q is not room.current)
    other["cash"] = 100_000
    key = next(iter(other["loans"]))
    before = total_expenses(other)
    room.act(other["id"], {"type": "repay", "loan": key})
    check = room.calc_checks[other["id"]]
    assert check["key"] == "expenses" and check["answer"] == total_expenses(other) < before
    assert room.state()["calcChecks"][other["id"]]["hide"] == ["expenses"]
    # 차례인 사람이 차례를 넘겨도 다른 사람의 문제는 남는다
    room.phase = "end"
    room.act(room.current["id"], {"type": "endTurn"})
    assert other["id"] in room.calc_checks
    room.act(other["id"], {"type": "answerCalc", "answer": total_expenses(other)})
    assert other["id"] not in room.calc_checks


def test_manual_calc_buying_gold_asks_cash_left():
    room = make_room(2)
    room.settings["calc"] = "manual"
    p = room.current
    p["cash"] = 1000
    room.phase = "deal"
    room.card = {"type": "asset", "kind": "gold", "name": "금 10돈", "cost": 300, "down": 300, "cf": 0}
    room.act(p["id"], {"type": "buy"})
    check = room.state()["calcChecks"][p["id"]]
    assert check["key"] == "cash" and "금 10돈" in check["question"]
    room.act(p["id"], {"type": "answerCalc", "answer": 700})
    assert p["id"] not in room.calc_checks and p["cash"] == 700


def test_ranking_tie_on_progress_breaks_by_net_worth_not_cash():
    room = make_room(2)
    a, b = room.players
    # 수입·지출(=탈출 진행률)은 똑같고, a는 현금이 더 많지만 빚 원금이 훨씬 크다
    for key in ("salary", "tax", "living", "children", "childCost"):
        a[key] = b[key]
    a["assets"], b["assets"] = [], []
    a["loans"] = {k: dict(v, debt=v["debt"] + 9000) for k, v in b["loans"].items()}
    a["cash"], b["cash"] = 5000, 1000
    assert room.net_worth(a) < room.net_worth(b)
    room._finish(None, "host")
    assert room.ranking() == [b["id"], a["id"]]
    calc = room.public_player(a)["calc"]
    assert calc["debt"] > 0 and calc["netWorth"] == room.net_worth(a)


def test_malformed_action_values_are_rejected_cleanly():
    room = make_room(2)
    p = room.current
    for msg in ({"type": "repay", "loan": [1]}, {"type": "borrow", "amount": float("inf")},
                {"type": "buyStock", "qty": float("inf")}):
        with pytest.raises(GameError):
            room.act(p["id"], msg)
    lobby = Room("LOBY")
    q = lobby.add_player("a")
    with pytest.raises(GameError):
        lobby.act(q["id"], {"type": "setDream", "dream": [1, 2]})


def test_open_room_list_only_shows_joinable_classrooms(monkeypatch):
    import server

    monkeypatch.setattr(server, "rooms", {})
    monkeypatch.setattr(server, "_hits", {})
    monkeypatch.setattr(server, "TEACHER_PASSWORD", "교사1234")
    with TestClient(server.app) as client:
        setup = client.post("/api/rooms/setup", json={
            "roomName": "경제 수업", "mode": "escape", "calc": "manual", "password": "교사1234",
        }).json()
        preview = client.post("/api/rooms/fast-preview").json()
        server.rooms[preview["code"]].status = "lobby"  # 미리 보기 게임을 끝내고 대기실로 돌아온 경우
        assert client.get("/api/rooms").json() == {"rooms": []}

        url = f"/api/rooms/{setup['code']}"
        host = client.post(url + "/join", json={
            "name": "선생님", "spectate": True, "hostSetupToken": setup["hostSetupToken"],
        })
        assert host.status_code == 200
        listing = client.get("/api/rooms")
        assert listing.headers["Cache-Control"] == "no-store"
        assert listing.json() == {"rooms": [{
            "code": setup["code"], "roomName": "경제 수업", "mode": "escape", "calc": "manual",
        }]}

        guest = {"name": "학생", "dream": D.DREAMS[0]["id"]}
        assert client.post(url + "/join", json=guest).status_code == 200
        room = server.rooms[setup["code"]]
        room.act(host.json()["playerId"], {"type": "addNpc"})
        room.act(host.json()["playerId"], {"type": "start"})
        assert client.get("/api/rooms").json() == {"rooms": []}
        assert client.post(url + "/join", json={**guest, "name": "늦게 온 학생"}).status_code == 409


def test_teacher_password_required_to_open_room(monkeypatch):
    import server

    monkeypatch.setattr(server, "TEACHER_PASSWORD", "교사1234")
    server._hits.clear()
    with TestClient(server.app) as client:
        assert client.get("/api/meta").json()["needPassword"] is True
        body = {"roomName": "수업", "mode": "full"}
        assert client.post("/api/rooms/setup", json=body).status_code == 403
        assert client.post("/api/rooms/setup", json={**body, "password": "틀림"}).status_code == 403
        assert client.post("/api/rooms", json={"name": "학생"}).status_code == 403
        ok = client.post("/api/rooms/setup", json={**body, "password": "교사1234"})
        assert ok.status_code == 200
        # 학생은 비밀번호 없이 방에 참가할 수 있다
        code = ok.json()["code"]
        host = client.post(f"/api/rooms/{code}/join", json={"name": "선생님", "dream": D.DREAMS[0]["id"],
                                                          "hostSetupToken": ok.json()["hostSetupToken"]})
        assert host.status_code == 200
        assert client.post(f"/api/rooms/{code}/join", json={"name": "민지", "dream": D.DREAMS[1]["id"]}).status_code == 200
        # 계속 틀리면 잠시 막힌다
        for _ in range(10):
            client.post("/api/rooms/setup", json={**body, "password": "x"})
        assert client.post("/api/rooms/setup", json={**body, "password": "교사1234"}).status_code == 429
    server._hits.clear()


def test_no_teacher_password_configured_keeps_room_creation_open(monkeypatch):
    import server

    monkeypatch.setattr(server, "TEACHER_PASSWORD", "")
    with TestClient(server.app) as client:
        assert client.get("/api/meta").json()["needPassword"] is False
        assert client.post("/api/rooms/setup", json={"roomName": "수업", "mode": "full"}).status_code == 200


def test_leaving_during_job_draw_does_not_block_others():
    room = Room("LEAV")
    a, b, c = (room.add_player(n) for n in ("a", "b", "c"))
    room.act(a["id"], {"type": "start"})
    for p in (a, b):
        draw_job(room, p["id"])
    assert room.status == "drawing"
    room.act(c["id"], {"type": "leave"})          # c가 직업을 고르다 나감
    assert room.status == "playing" and len(room.players) == 2


def test_host_leaving_lobby_hands_over_host_and_everyone_leaving_drawing_returns_to_lobby():
    room = Room("LEAV")
    a, b = room.add_player("a"), room.add_player("b")
    a["connected"] = b["connected"] = True
    room.act(a["id"], {"type": "leave"})
    assert room.host_id == b["id"] and [p["id"] for p in room.players] == [b["id"]]
    room.add_player("c")
    room.act(b["id"], {"type": "start"})
    for p in list(room.players):
        room.act(p["id"], {"type": "leave"})
    assert room.status == "lobby" and not room.players


def test_host_can_kick_idle_current_player_during_game():
    room = make_room(3)
    host = room.get(room.host_id)
    # 방장이 아닌 사람의 차례로 맞춘다
    while room.current is host:
        room.act(host["id"], {"type": "forceSkip"})
    idle = room.current
    order = [p["id"] for p in room.players]
    nxt = order[(order.index(idle["id"]) + 1) % 3]
    room.act(host["id"], {"type": "kick", "player": idle["id"]})
    assert idle["id"] not in [p["id"] for p in room.players]
    assert room.current["id"] == nxt and room.phase == "roll"
    with pytest.raises(GameError):
        room.act(host["id"], {"type": "kick", "player": host["id"]})


def test_kicking_player_before_current_keeps_the_turn():
    room = make_room(3)
    host = room.get(room.host_id)
    room.turn = 2
    cur = room.current
    victim = next(p for p in room.players[:2] if p is not host)
    room.act(host["id"], {"type": "kick", "player": victim["id"]})
    assert room.current is cur


def test_only_host_can_kick_during_game():
    room = make_room(3)
    other = next(p for p in room.players if p["id"] != room.host_id)
    with pytest.raises(GameError):
        room.act(other["id"], {"type": "kick", "player": room.players[0]["id"]})


def _draw_small_deal_for_test(room, card):
    player = room.current
    player["pos"] = D.RAT_BOARD.index("deal")
    room.phase = "drawCard"
    room.decks["small"].pile = [dict(card)]
    room.act(player["id"], {"type": "drawCard", "deck": "small", "rollId": room.roll_id})


def test_tesla_quotes_buy_or_sell_at_the_card_price():
    room = make_room(2)
    buyer = room.current
    seller = next(p for p in room.players if p is not buyer)
    buyer["cash"] = seller["cash"] = 200
    quotes = {c["price"]: c for c in D.SMALL_DEALS if c.get("symbol") == "TSLA" and c["type"] == "stock"}
    assert set(quotes) == {0.7, 5.6, 11.2}

    _draw_small_deal_for_test(room, quotes[0.7])
    room.act(buyer["id"], {"type": "buy", "qty": 3})
    assert buyer["cash"] == 197.9
    assert buyer["stocks"]["TSLA"] == 3

    seller["stocks"]["TSLA"] = 2
    _draw_small_deal_for_test(room, quotes[11.2])
    assert room.phase == "dealDone"
    with pytest.raises(GameError):
        room.act(buyer["id"], {"type": "buy", "qty": 1})
    room.act(seller["id"], {"type": "sellStock", "qty": 2, "tradeId": room.stock_trade_id})
    assert seller["cash"] == 222.4
    assert "TSLA" not in seller["stocks"]


def test_tesla_share_events_apply_without_a_trade():
    room = make_room(2)
    player = room.current
    other = next(p for p in room.players if p is not player)
    player["stocks"] = {"TSLA": 3, "HB": 10}
    other["stocks"] = {"TSLA": 1}
    room.stock_prices["TSLA"] = 0.7
    events = {c["type"]: c for c in D.SMALL_DEALS if c.get("symbol") == "TSLA"}

    before = room.net_worth(player)
    _draw_small_deal_for_test(room, events["split"])
    assert room.phase == "end"
    assert room.net_worth(player) == before
    assert player["stocks"] == {"TSLA": 6, "HB": 10}
    assert other["stocks"]["TSLA"] == 2

    player["stocks"]["TSLA"] = 5
    other["stocks"]["TSLA"] = 1
    _draw_small_deal_for_test(room, events["capitalReduction"])
    assert room.phase == "end"
    assert player["stocks"] == {"TSLA": 2, "HB": 10}
    assert "TSLA" not in other["stocks"]
    with pytest.raises(GameError):
        room.act(player["id"], {"type": "sellStock", "qty": 1})


def test_reference_properties_keep_exact_cashflow_and_match_market_offers():
    room = make_room(1)
    player = room.current
    room.settings["calc"] = "manual"
    player["cash"] = 1_000
    homes = [c for c in D.SMALL_DEALS if c.get("kind") in ("house_3_2", "condo_2_1")]
    assert {(c["cost"], c["down"], c["cf"]) for c in homes} == {
        (5600, 700, 30.8), (7000, 560, 18.2), (6300, 280, 35), (7000, 0, -14),
    }
    condo = next(c for c in homes if c["kind"] == "condo_2_1")
    _draw_small_deal_for_test(room, condo)
    room.act(player["id"], {"type": "buy"})
    assert player["cash"] == 300
    assert player["assets"][0]["mortgage"] == 4900
    assert passive_income(player) == 30.8
    room.act(player["id"], {"type": "answerCalc", "answer": "30.8"})
    assert player["id"] not in room.calc_checks

    player["pos"] = D.RAT_BOARD.index("market")
    offer = next(c for c in D.MARKET_CARDS if c.get("kind") == "condo_2_1")
    room.phase = "drawCard"
    room.decks["market"].pile = [dict(offer)]
    room.act(player["id"], {"type": "drawCard", "deck": "market", "rollId": room.roll_id})
    room.act(player["id"], {"type": "sellAsset", "asset": player["assets"][0]["id"]})
    assert player["cash"] == 1700
    assert passive_income(player) == 0
