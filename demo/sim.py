"""文字版迷你自走棋（环境）。

它对外只有两样东西，和真游戏一样是黑盒：
  screen()  -> 一段「屏幕文字」
  click(cmd) -> 一次点击
另外可以故意制造两种故障，用来检验 harness 的核对：
  p_drop  : 点击没生效的概率
  p_stale : 截图拿到旧画面（动画还没播完）的概率
truth 里的数字是「真实情况」，只给评估脚本用，harness 不许读。
"""
import random

# 棋子：名字 -> (费用, 羁绊)。名字和数值都是自拟的。
UNITS = {
    "新兵": (1, "剑士"), "学徒": (1, "法师"), "盾卫": (1, "护卫"),
    "剑客": (2, "剑士"), "术士": (2, "法师"), "骑士": (2, "护卫"),
    "剑豪": (3, "剑士"), "巫师": (3, "法师"), "守护者": (3, "护卫"),
    "剑圣": (4, "剑士"), "大法师": (4, "法师"), "圣骑": (4, "护卫"),
}
COST = {n: c for n, (c, t) in UNITS.items()}
TRAIT = {n: t for n, (c, t) in UNITS.items()}
BY_COST = {c: [n for n in UNITS if COST[n] == c] for c in (1, 2, 3, 4)}
# 各等级刷出 1~4 费牌的概率（百分比）
ODDS = {2: [100, 0, 0, 0], 3: [75, 25, 0, 0], 4: [55, 30, 15, 0], 5: [45, 33, 20, 2],
        6: [30, 40, 25, 5], 7: [19, 35, 35, 11], 8: [15, 25, 35, 25]}
XP_NEED = {2: 2, 3: 6, 4: 10, 5: 20, 6: 36, 7: 56}   # 升到下一级需要的经验
MAX_LEVEL, BENCH, ROUNDS, ROUND_SECONDS = 8, 9, 20, 30.0


def unit_power(name, star):
    """一个棋子的战力：费用 × 星级系数。"""
    return COST[name] * (1, 2, 4)[star - 1]


def board_power(board):
    """棋盘总战力：棋子战力之和 ×（1 + 羁绊加成）。同羁绊 2 种棋子 +15%，4 种 +40%。"""
    units = [u for u in board if u]
    base = sum(unit_power(n, s) for n, s in units)
    bonus = 0.0
    for t in set(TRAIT.values()):
        kinds = len({n for n, s in units if TRAIT[n] == t})
        bonus += 0.40 if kinds >= 4 else 0.15 if kinds >= 2 else 0.0
    return base * (1 + bonus)


def opponent_power(r):
    """第 r 回合对手的战力，越往后越强。"""
    return 1 + 0.6 * r + 0.11 * r * r


class MiniTFT:
    def __init__(self, seed=0, p_drop=0.0, p_stale=0.0):
        self.rng = random.Random(seed)             # 游戏本身的随机：商店、战斗
        self.noise = random.Random(seed + 10**6)   # 故障的随机
        self.p_drop, self.p_stale = p_drop, p_stale
        self.round, self.hp, self.gold, self.level, self.xp = 1, 100, 4, 2, 0
        self.shop = [None] * 5
        self.bench = [None] * BENCH
        self.board = [None] * MAX_LEVEL
        self.extra = None                          # 备战席满时买牌触发合成用的临时位置
        self.timer, self.over = ROUND_SECONDS, False
        self.truth = {"interest": 0, "wins": 0, "buys": 0, "wrong_buys": 0, "dropped": 0, "late_clicks": 0}
        self._prev = None
        self._roll()

    # ---------- 对外接口 ----------
    def screen(self):
        cur = self._frame()
        if not self.over and self._prev is not None and self.noise.random() < self.p_stale:
            return self._prev                      # 故障：拿到上一个画面
        return cur

    def click(self, cmd, intent=None):
        """一次点击，花 0.5 秒。intent 只用于评估：harness 本来想买的是哪个棋子。"""
        if self.over:
            return
        self._prev = self._frame()
        if self.timer <= 0:                        # 倒计时结束后的点击无效
            self.truth["late_clicks"] += 1
            return
        self.timer = round(self.timer - 0.5, 1)
        if self.noise.random() < self.p_drop:      # 故障：点击没生效
            self.truth["dropped"] += 1
            return
        p = cmd.split(":")
        if p[0] == "shop":                         # shop:3 = 买商店第 3 格
            i = int(p[1]) - 1
            name = self.shop[i]
            if name and self.gold >= COST[name] and (None in self.bench or self._would_merge(name)):
                self.gold -= COST[name]
                self.shop[i] = None
                self._add(name)
                self.truth["buys"] += 1
                if intent and intent != name:
                    self.truth["wrong_buys"] += 1
        elif p[0] == "xp":                         # 买经验：4 金币换 4 经验
            if self.gold >= 4 and self.level < MAX_LEVEL:
                self.gold -= 4
                self._gain_xp(4)
        elif p[0] == "refresh":                    # 刷新商店：2 金币
            if self.gold >= 2:
                self.gold -= 2
                self._roll()
        elif p[0] == "move":                       # move:bench:2:board:5 = 交换两个位置
            src, dst = (p[1], int(p[2]) - 1), (p[3], int(p[4]) - 1)
            a, b = self._get(src), self._get(dst)
            if a is None:
                return
            if src[0] == "bench" and dst[0] == "board" and b is None and self._on_board() >= self.level:
                return                             # 人口满了，不能再上
            self._set(src, b)
            self._set(dst, a)
        elif p[0] == "sell":                       # sell:bench:2
            loc = (p[1], int(p[2]) - 1)
            u = self._get(loc)
            if u:
                self.gold += COST[u[0]] * 3 ** (u[1] - 1)
                self._set(loc, None)

    def wait(self, seconds):
        """什么都不做，等一会儿（harness 调用模型时时间在流逝）。"""
        if self.over:
            return
        self._prev = self._frame()
        self.timer = round(max(0.0, self.timer - seconds), 1)

    def wait_for_combat(self):
        """等倒计时走完：战斗、结算、进入下一回合。"""
        if self.over:
            return
        self._prev = self._frame()
        r = self.round
        win = board_power(self.board) * self.rng.uniform(0.85, 1.15) >= opponent_power(r)
        if win:
            self.truth["wins"] += 1
        else:
            self.hp -= 3 + r
        interest = min(self.gold // 10, 5)          # 每 10 金币 1 利息，最多 5
        self.truth["interest"] += interest
        self.gold += 5 + interest + (1 if win else 0)
        self._gain_xp(2)
        if self.hp <= 0 or r >= ROUNDS:
            self.over = True
            return
        self.round += 1
        self.timer = ROUND_SECONDS
        self._roll()

    # ---------- 内部 ----------
    def _frame(self):
        if self.over:
            return f"游戏结束 | 回合 {self.round} | 血量 {max(self.hp, 0)}"
        fmt = lambda u: "-" if u is None else f"{u[0]}*{u[1]}"
        return "\n".join([
            f"回合 {self.round}/{ROUNDS} | 倒计时 {self.timer:.1f} | 血量 {self.hp}",
            f"金币 {self.gold} | 等级 {self.level} | 经验 {self.xp}/{XP_NEED.get(self.level, 0)}",
            "商店 | " + " | ".join(f"{i + 1}:{u or '-'}" for i, u in enumerate(self.shop)),
            "备战 | " + " | ".join(f"{i + 1}:{fmt(u)}" for i, u in enumerate(self.bench)),
            "棋盘 | " + " | ".join(f"{i + 1}:{fmt(u)}" for i, u in enumerate(self.board)),
        ])

    def _roll(self):
        odds = ODDS[self.level]
        self.shop = [self.rng.choice(BY_COST[self.rng.choices((1, 2, 3, 4), weights=odds)[0]]) for _ in range(5)]

    def _gain_xp(self, n):
        self.xp += n
        while self.level < MAX_LEVEL and self.xp >= XP_NEED[self.level]:
            self.xp -= XP_NEED[self.level]
            self.level += 1
        if self.level == MAX_LEVEL:
            self.xp = 0

    def _on_board(self):
        return sum(1 for u in self.board if u)

    def _get(self, loc):
        return self.extra if loc[0] == "extra" else getattr(self, loc[0])[loc[1]]

    def _set(self, loc, u):
        if loc[0] == "extra":
            self.extra = u
        else:
            getattr(self, loc[0])[loc[1]] = u

    def _would_merge(self, name):
        return sum(1 for u in self.bench + self.board if u == (name, 1)) >= 2

    def _add(self, name):
        if None in self.bench:
            self.bench[self.bench.index(None)] = (name, 1)
        else:
            self.extra = (name, 1)
        self._merge()

    def _merge(self):
        """三合一：3 个同名同星的棋子合成 1 个高一星的，留在最靠前的位置（棋盘优先）。"""
        locs = [("board", i) for i in range(MAX_LEVEL)] + [("bench", i) for i in range(BENCH)] + [("extra", 0)]
        changed = True
        while changed:
            changed = False
            groups = {}
            for loc in locs:
                u = self._get(loc)
                if u and u[1] < 3:
                    groups.setdefault(u, []).append(loc)
            for u, where in groups.items():
                if len(where) >= 3:
                    for loc in where[:3]:
                        self._set(loc, None)
                    self._set(where[0], (u[0], u[1] + 1))
                    changed = True
                    break
