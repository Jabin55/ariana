"""Choose a legal move for the computer opponent using the same room actions as players."""

from . import data as D
from .engine import Room, total_expenses, total_income


def _sale(room: Room, player: dict) -> dict | None:
    card = room.card
    if player["track"] != "rat" or not card:
        return None
    if room.phase in ("deal", "dealDone") and card["type"] == "stock":
        shares = player["stocks"].get(card["symbol"], 0)
        if room.phase == "dealDone" and card["price"] >= 4 and shares:
            return {"type": "sellStock", "qty": shares, "tradeId": room.stock_trade_id}
        if card["price"] < 4 and player["id"] in room.stock_sale_pending and room.stock_sale_remaining():
            return {"type": "skipStockSale", "tradeId": room.stock_trade_id}
    if room.phase == "market" and card["type"] == "offer":
        for asset in player["assets"]:
            profit = card["price"] - asset["cost"]
            if asset["kind"] == card["kind"] and profit > max(0, asset["cf"] * 12):
                return {"type": "sellAsset", "asset": asset["id"]}
    return None


def next_move(room: Room) -> tuple[str, dict] | None:
    if room.paused:  # 선생님이 멈춘 동안은 NPC도 기다린다
        return None
    npcs = [p for p in room.players if p["isNpc"]]
    if room.status == "drawing":
        for player in npcs:
            if player["id"] not in room.job_picks:
                return player["id"], {"type": "pickJob", "slot": room.available_job_cards(player["id"])[0]}
        return None
    if room.status != "playing":
        return None
    for player in npcs:
        action = _sale(room, player)
        if action is not None:
            return player["id"], action
    player = room.current
    if player in npcs:
        action = _turn_move(room, player)
        if action is not None:
            return player["id"], action
    return None


def _turn_move(room: Room, player: dict) -> dict | None:
    if room.payday:
        return {"type": "claimPayday"}
    card = room.card
    cash = player["cash"]
    match room.phase:
        case "roll":
            return {"type": "roll", "dice": 2 if player["charityTurns"] else 1}
        case "drawCard":
            decks = D.RAT_CARD_DECKS[D.RAT_BOARD[player["pos"]]]
            deck = decks[-1] if cash >= 2_000 else decks[0]
            return {"type": "drawCard", "deck": deck, "rollId": room.roll_id}
        case "deal":
            if card["type"] == "stock" and card["price"] <= 2 and not card.get("sellOnly"):
                shares = min(100, round((cash - 100) * 10_000) // round(card["price"] * 10_000))
                if shares > 0:
                    return {"type": "buy", "qty": shares}
            if card["type"] == "asset":
                shortfall = max(0, card["down"] - cash)
                interest = ((shortfall + D.BANK_UNIT - 1) // D.BANK_UNIT) * D.BANK_RATE
                if card["cf"] > interest:
                    return {"type": "buy"}
            return {"type": "pass"}
        case "charity":
            enough_cash = cash >= round(total_income(player) * 0.1) + total_expenses(player)
            return {"type": "donate" if enough_cash else "skipCharity"}
        case "fastAction":
            return {"type": "fastBuy" if cash >= card["cost"] else "endTurn"}
        case "end" | "dealDone" | "market":
            if player["track"] == "rat" and player["bankLoan"] and cash >= player["bankLoan"] + total_expenses(player):
                return {"type": "repay", "loan": "bank", "amount": player["bankLoan"]}
            if room.stock_sale_remaining():
                return None
            return {"type": "endTurn"}
    return None


def human_can_sell_market_asset(room: Room) -> bool:
    card = room.card
    if room.phase != "market" or not card or card["type"] != "offer":
        return False
    for p in room.players:
        if p["isNpc"] or p["track"] != "rat" or not p["connected"]:
            continue
        if any(a["kind"] == card["kind"] for a in p["assets"]):
            return True
    return False
