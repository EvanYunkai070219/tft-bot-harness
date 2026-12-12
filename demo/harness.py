"""Harness：模型外面的那层程序。

每个回合：看（read）→ 想（planner 出一份本回合指令）→ 做（代码按指令点击，每点一下都核对）→ 记（日志）。
harness 只用 sim.screen() / sim.click() / sim.wait()，不读 sim 内部的任何数据。
"""
import json
from sim import UNITS, COST, unit_power, MAX_LEVEL


# ---------------- 感知：屏幕文字 -> 状态 ----------------
def parse(frame):
    lines = frame.split("\n")
    if lines[0].startswith("游戏结束"):
        parts = lines[0].split(" | ")
        return {"over": True, "round": int(parts[1].split()[1]), "hp": int(parts[2].split()[1])}
    kv = lambda line: dict(part.split(" ", 1) for part in line.split(" | "))
    slots = lambda line: [None if v == "-" else v for v in (p.split(":", 1)[1] for p in line.split(" | ")[1:])]
    unit = lambda v: None if v is None else (v.split("*")[0], int(v.split("*")[1]))
    a, b = kv(lines[0]), kv(lines[1])
    xp, need = b["经验"].split("/")
    return {"over": False, "round": int(a["回合"].split("/")[0]), "timer": float(a["倒计时"]), "hp": int(a["血量"]),
            "gold": int(b["金币"]), "level": int(b["等级"]), "xp": int(xp), "xp_need": int(need),
            "shop": slots(lines[2]),
            "bench": [unit(v) for v in slots(lines[3])],
            "board": [unit(v) for v in slots(lines[4])]}


# ---------------- 护栏：模型给的指令先检查 ----------------
def validate(order, s):
    """指令不合法就抛异常，由 harness 换成备用规划器。"""
    if not isinstance(order, dict):
        raise ValueError("指令不是 JSON 对象")
    wanted = order.get("wanted", [])
    if not isinstance(wanted, list) or any(n not in UNITS for n in wanted):
        raise ValueError("wanted 里有资料中不存在的棋子")
    level_to = order.get("level_to", s["level"])
    floor = order.get("gold_floor", 0)
    max_refresh = order.get("max_refresh", 0)
    for name, v, lo, hi in (("level_to", level_to, s["level"], MAX_LEVEL), ("gold_floor", floor, 0, 50),
                            ("max_refresh", max_refresh, 0, 10)):
        if not isinstance(v, int) or isinstance(v, bool) or not lo <= v <= hi:
            raise ValueError(f"{name}={v!r} 不在 {lo}~{hi} 之间")
    return {"intent": str(order.get("intent", "")), "wanted": list(wanted), "level_to": level_to,
            "gold_floor": floor, "max_refresh": max_refresh, "fill_board": bool(order.get("fill_board", True))}


def owned(s):
    return [u for u in s["board"] + s["bench"] if u]


def has_room(s, name):
    """备战席有空位，或者买了能触发三合一。"""
    return None in s["bench"] or sum(1 for u in owned(s) if u == (name, 1)) >= 2


class Harness:
    def __init__(self, sim, planner, fallback, mode="per_round", verify=True, stable=True,
                 latency=5.0, reserve=1.5, log_path=None):
        self.sim, self.planner, self.fallback = sim, planner, fallback
        self.mode = mode          # per_round：每回合问一次模型；per_action：每个动作前都问一次
        self.verify = verify      # 每个动作后是否核对
        self.stable = stable      # 是否等画面稳定（连续两帧相同）再读
        self.latency = latency    # 假设的一次模型调用耗时（秒）
        self.reserve = reserve    # 倒计时最后这几秒不再开始新动作
        self.log = open(log_path, "w", encoding="utf-8") if log_path else None
        self.m = {"rounds": 0, "planner_calls": 0, "invalid_orders": 0, "actions": 0, "timeout_rounds": 0,
                  "stuck_rounds": 0, "verify_fail": 0, "fixed_by_reread": 0, "fixed_by_retry": 0, "unfixed": 0}

    # ---------- 看 ----------
    def read(self):
        if not self.stable:
            return parse(self.sim.screen())
        a = self.sim.screen()
        for _ in range(5):                      # 连续两帧相同才算稳定
            b = self.sim.screen()
            if a == b:
                break
            a = b
        return parse(a)

    # ---------- 想 ----------
    def get_order(self, s):
        if self.mode == "per_round":            # 调用模型期间倒计时在走
            self.sim.wait(self.latency)
            self.m["planner_calls"] += 1
        try:
            order = validate(self.planner.plan(s), s)
        except Exception as e:                   # 护栏：指令不合法，用备用规划器
            self.m["invalid_orders"] += 1
            order = validate(self.fallback.plan(s), s)
            order["intent"] = f"[指令不合法：{e}] " + order["intent"]
        self._write({"type": "order", "round": s["round"], "state": self._brief(s), "order": order})
        return order

    # ---------- 做一个动作并核对 ----------
    def act(self, s, kind, cmd, ok, intent=None):
        """返回 (新状态, 结果)。结果：True 成功，False 失败，None 时间不够没做。"""
        cost = 0.5 + (self.latency if self.mode == "per_action" else 0)
        if s["timer"] - cost < self.reserve:     # 护栏：最后几秒不开始新动作
            self.out_of_time = True
            return s, None
        if self.mode == "per_action":
            self.sim.wait(self.latency)
            self.m["planner_calls"] += 1
        self.sim.click(cmd, intent)
        self.m["actions"] += 1
        t = self.read()
        status = "ok" if self.verify else "unchecked"
        if self.verify and not ok(s, t):
            self.m["verify_fail"] += 1
            t = self.read()                      # 第 1 级：重读一次，可能是画面没刷新
            if ok(s, t):
                status = "fixed_by_reread"
            else:
                if t["timer"] - 0.5 >= self.reserve:
                    self.sim.click(cmd, intent)  # 第 2 级：重做一次，可能是没点上
                    self.m["actions"] += 1
                    t = self.read()
                status = "fixed_by_retry" if ok(s, t) else "unfixed"   # 第 3 级：跳过，以屏幕为准
            self.m[status] += 1
        if status == "unfixed":
            self.fail_streak += 1
            if self.fail_streak >= 3:            # 第 4 级：连续 3 次失败，本回合停手
                self.stuck = True
        else:
            self.fail_streak = 0
        self._write({"type": "action", "round": s["round"], "timer": s["timer"], "kind": kind, "cmd": cmd,
                     "intent": intent, "gold_before": s["gold"], "gold_after": t.get("gold"), "status": status})
        return t, status != "unfixed"

    # ---------- 按指令执行：升级、买牌、刷新 ----------
    def run_order(self, s, o):
        while s["level"] < o["level_to"] and s["gold"] - 4 >= o["gold_floor"]:
            s, good = self.act(s, "buy_xp", "xp", lambda a, b: b["gold"] == a["gold"] - 4)
            if good is None or self.stuck:
                return s
        refreshed = 0
        while True:
            for i in range(5):
                u = s["shop"][i]
                if u is None:
                    continue
                fill = o["fill_board"] and len(owned(s)) < s["level"] and COST[u] <= 2   # 人口没满，先买便宜的凑数
                if not (u in o["wanted"] or fill) or s["gold"] < COST[u] or not has_room(s, u):
                    continue
                s, good = self.act(s, "buy", f"shop:{i + 1}",
                                   lambda a, b, i=i, u=u: b["gold"] == a["gold"] - COST[u] and b["shop"][i] is None,
                                   intent=u)
                if good is None or self.stuck:
                    return s
            if refreshed >= o["max_refresh"] or s["gold"] - 2 < o["gold_floor"]:
                return s
            s, good = self.act(s, "refresh", "refresh", lambda a, b: b["gold"] == a["gold"] - 2)
            if good is None or self.stuck:
                return s
            refreshed += 1

    # ---------- 整理：最强的棋子上场，多余的卖掉 ----------
    def tidy(self, s, o):
        for _ in range(40):
            units = [(u, "board", i) for i, u in enumerate(s["board"]) if u] + \
                    [(u, "bench", i) for i, u in enumerate(s["bench"]) if u]
            units.sort(key=lambda x: (-unit_power(*x[0]), x[0][0] not in o["wanted"]))
            chosen = units[:s["level"]]
            chosen_board = {i for u, where, i in chosen if where == "board"}
            to_field = [(u, i) for u, where, i in chosen if where == "bench"]
            if to_field:
                u, i = to_field[0]
                weak = [j for j, v in enumerate(s["board"]) if v and j not in chosen_board]
                j = weak[0] if weak else s["board"].index(None)
                old = s["board"][j]
                s, good = self.act(s, "move", f"move:bench:{i + 1}:board:{j + 1}",
                                   lambda a, b, i=i, j=j, u=u, old=old: b["board"][j] == u and b["bench"][i] == old)
            else:
                extra = [i for i, u in enumerate(s["bench"]) if u and u[0] not in o["wanted"]]
                if not extra:
                    return s
                i = extra[0]
                s, good = self.act(s, "sell", f"sell:bench:{i + 1}",
                                   lambda a, b, i=i: b["bench"][i] is None and b["gold"] > a["gold"])
            if good is None or self.stuck:
                return s
        return s

    # ---------- 打完一局 ----------
    def play(self):
        s = self.read()
        while not s["over"]:
            self.out_of_time, self.stuck, self.fail_streak = False, False, 0
            order = self.get_order(s)
            s = self.read()
            s = self.run_order(s, order)
            if not self.out_of_time and not self.stuck:
                s = self.tidy(s, order)
            self.m["rounds"] += 1
            self.m["timeout_rounds"] += self.out_of_time
            self.m["stuck_rounds"] += self.stuck
            self.sim.wait_for_combat()
            s = self.read()
        self.m["final_round"], self.m["final_hp"] = s["round"], s["hp"]
        if self.log:
            self.log.close()
        return self.m

    # ---------- 记 ----------
    def _brief(self, s):
        return {k: s[k] for k in ("round", "hp", "gold", "level", "shop")}

    def _write(self, row):
        if self.log:
            self.log.write(json.dumps(row, ensure_ascii=False) + "\n")
