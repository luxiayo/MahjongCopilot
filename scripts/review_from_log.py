""" Offline game review: replay liqi msgs from a MahjongCopilot log through
GameState + the current 3p model, and compare the model's top choice with the
tile that was actually played (randomization cost + divergence report).

Usage: ./venv/bin/python scripts/review_from_log.py <logfile> [game_index]
    game_index: which FastTest.authGame in the log to review (1-based, default: last)
"""
import ast
import re
import sys
import json
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from bot.local.bot_local import BotMortalLocal
from bot.bot import GameMode
from game.game_state import GameState
from common.utils import UiState
from liqi import MsgType

ACCOUNT_ID = 189441  # 卤虾油


def extract_games(logfile):
    """ yield [msgs...] per game: authGame REQ first, then all Game msgs up to GameEnd"""
    games = []
    current = None
    with open(logfile, encoding="utf-8") as f:
        for line in f:
            if "authGame msg: " in line:
                raw = line.split("authGame msg: ", 1)[1].strip()
                raw = re.sub(r"\b(NOTIFY|REQ|RES)\((\d+)\)", r"\2", raw)
                try:
                    req = ast.literal_eval(raw)
                    req["type"] = MsgType(req["type"])
                except (ValueError, SyntaxError):
                    continue
                games.append([req])          # stage a new game, wait for its RES
                continue
            if "Game msg: " not in line:
                continue
            raw = line.split("Game msg: ", 1)[1].strip()
            raw = re.sub(r"\b(NOTIFY|REQ|RES)\((\d+)\)", r"\2", raw)
            try:
                msg = ast.literal_eval(raw)
                msg["type"] = MsgType(msg["type"])
            except (ValueError, SyntaxError):
                continue
            if not isinstance(msg, dict) or "method" not in msg:
                continue
            if msg["method"] == ".lq.FastTest.authGame" and isinstance(msg.get("data"), dict) \
                    and "seatList" in msg["data"]:
                if games and len(games[-1]) == 1:   # attach RES to the staged REQ
                    games[-1].append(msg)
                else:
                    games.append([msg])
            elif games and len(games[-1]) >= 2:
                games[-1].append(msg)
                if msg["method"] == ".lq.NotifyGameEndResult":
                    pass
    # drop staged-but-unconfirmed games (no RES seen)
    return [g for g in games if len(g) >= 2 and g[-1]["method"] == ".lq.NotifyGameEndResult"]


def main():
    logfile = sys.argv[1] if len(sys.argv) > 1 else None
    idx = int(sys.argv[2]) if len(sys.argv) > 2 else None
    games = extract_games(logfile)
    if not games:
        print("未找到完整对局")
        return
    if idx is None:
        idx = len(games)
    msgs = games[idx - 1]
    auth_res = next(m for m in msgs if m["method"] == ".lq.FastTest.authGame"
                    and "seatList" in m.get("data", {}))
    account_id = msgs[0]["data"].get("accountId", ACCOUNT_ID)
    seat_list = auth_res["data"]["seatList"]
    seat = seat_list.index(account_id)
    players = {p["accountId"]: p["nickname"] for p in auth_res["data"]["players"]}
    names = [players.get(a, str(a)) for a in seat_list]
    print(f"对局 {idx}/{len(games)}: 座次 {seat} ({account_id}) | 玩家: {names}")

    bot = BotMortalLocal({GameMode.MJ3P: "models/mortal_3p.pth"})
    bot.seat = seat
    gs = GameState(bot)
    gs.ui_state = UiState.IN_GAME

    # capture the ACTUAL game events: GameState feeds them to mjai_bot via
    # react_batch and clears its pending list, so record them at the wrapper
    actual_stream = []
    orig_react_batch = bot.react_batch
    def wrapped_react_batch(input_list):
        actual_stream.extend(input_list)
        return orig_react_batch(input_list)
    bot.react_batch = wrapped_react_batch

    reactions = []      # (msg_no, reaction) at our decision points
    for n, msg in enumerate(msgs):
        try:
            reaction = gs.input(msg)
        except Exception as e:  # noqa
            print(f"[warn] msg#{n} {msg.get('method')} 处理异常: {type(e).__name__}: {e}")
            continue
        if reaction is not None and isinstance(reaction, dict):
            reactions.append((n, reaction))

    stream = actual_stream
    print(f"实际 mjai 事件流: {len(stream)} 条, 决策反应: {len(reactions)} 个")

    # align reactions with the actually executed events
    report = []
    cursor = 0
    for msg_no, r in reactions:
        rtype = r.get("type")
        if rtype not in ("dahai", "reach", "chi", "pon", "daiminkan", "ankan", "kakan"):
            continue
        executed = None
        for j in range(cursor, len(stream)):
            e = stream[j]
            if e.get("type") == rtype and e.get("actor") == seat:
                executed = e
                cursor = j + 1
                break
        if executed is None:
            continue
        entry = {
            "type": rtype,
            "model_pai": r.get("pai"),
            "actual_pai": executed.get("pai"),
            "meta": r.get("meta_options") or r.get("meta", {}).get("meta_options"),
            "consumed": executed.get("consumed"),
        }
        report.append(entry)

    def meta_dict(meta):
        if isinstance(meta, dict):
            return meta
        if isinstance(meta, list):
            return {k: float(v) for k, v in meta}
        return {}
    for e in report:
        e["meta"] = meta_dict(e["meta"])
    dahais = [e for e in report if e["type"] == "dahai" and e["meta"]]
    agree1 = agree3 = 0
    worst = []
    for e in dahais:
        meta = e["meta"]
        actual = e["actual_pai"]
        ranked = sorted(meta.items(), key=lambda kv: kv[1], reverse=True)
        top3 = [k for k, _ in ranked[:3]]
        prob = meta.get(actual, 0.0)
        e["prob"] = prob
        if actual == ranked[0][0]:
            agree1 += 1
        if actual in top3:
            agree3 += 1
        worst.append((prob, e))
    worst.sort(key=lambda x: x[0])

    total = len(dahais)
    print(f"\n==== 打牌决策复盘 (共 {total} 次打牌) ====")
    if total == 0:
        print("(没有可评估的打牌决策)")
        return
    print(f"模型 top-1 一致率: {agree1}/{total} = {agree1/total:.0%}")
    print(f"模型 top-3 一致率: {agree3}/{total} = {agree3/total:.0%}")
    probs_sorted = sorted(e["prob"] for e in dahais)
    print(f"实际出牌的模型概率中位数: {probs_sorted[total//2]:.1%}")
    print("\n==== 分歧最大的决策 (模型概率最低的实际出牌) ====")
    for prob, e in worst[:8]:
        mark = " ⚠️" if prob < 0.05 else ""
        print(f"  实际: {e['actual_pai']:>4} (p={prob:.1%}) | 模型首选: {e['model_pai']:>4} "
              f"(p={meta_prob(e['meta'], e['model_pai']):.1%}){mark}")
    print("\n==== 决策明细 ====")
    for e in report:
        if e["type"] == "dahai" and e["meta"]:
            ranked = sorted(e["meta"].items(), key=lambda kv: kv[1], reverse=True)
            top = " ".join(f"{k}:{v:.0%}" for k, v in ranked[:3])
            print(f"  打牌 {e['actual_pai']:>4} (p={e['prob']:.1%}) | top3: {top}")
        else:
            print(f"  {e['type']}: model={e['model_pai']} actual={e['actual_pai']}")


def meta_prob(meta, pai):
    if not meta:
        return 0.0
    return meta.get(pai, 0.0)


if __name__ == "__main__":
    main()
