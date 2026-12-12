"""规划器：输入当前状态，输出一份本回合指令。

指令格式：
  {"intent": "一句话说明", "wanted": ["想买的棋子", ...], "level_to": 升到几级,
   "gold_floor": 至少留多少金币, "max_refresh": 最多刷新几次, "fill_board": 人口没满时是否买便宜牌凑数}
"""
import json
import random
import re
from sim import UNITS, COST, TRAIT, unit_power, MAX_LEVEL


class RandomPlanner:
    """基线 1：随机指令。"""
    def __init__(self, seed=0):
        self.rng = random.Random(seed)

    def plan(self, s):
        return {"intent": "随机", "wanted": self.rng.sample(list(UNITS), 4),
                "level_to": min(MAX_LEVEL, s["level"] + self.rng.choice([0, 0, 1])),
                "gold_floor": self.rng.choice([0, 10, 30]), "max_refresh": self.rng.randint(0, 5)}


class RulePlanner:
    """基线 2：纯规则。固定玩剑士，固定的升级节奏，第 4 回合起留 30 金币，血量低于 40 就不留。"""
    def plan(self, s):
        r = s["round"]
        level = 3 if r < 3 else 4 if r < 6 else 5 if r < 9 else 6 if r < 12 else 7 if r < 16 else 8
        floor = 0 if r < 4 or s["hp"] < 40 else 30
        return {"intent": "固定剑士阵容", "wanted": [n for n in UNITS if TRAIT[n] == "剑士"],
                "level_to": max(level, s["level"]), "gold_floor": floor, "max_refresh": 4}


class AdaptivePlanner:
    """代替模型的启发式规划器（不是真的模型）。
    和纯规则的区别：看手里哪个羁绊最强就玩哪个；钱够才升级；血量低时不再存钱。"""
    def plan(self, s):
        units = [u for u in s["board"] + s["bench"] if u]
        score = {t: 0 for t in ("剑士", "法师", "护卫")}
        for n, star in units:
            score[TRAIT[n]] += unit_power(n, star)
        trait = max(score, key=score.get)
        wanted = [n for n in UNITS if TRAIT[n] == trait or COST[n] == 4]
        r, hp = s["round"], s["hp"]
        floor = 0 if r < 4 or hp < 45 else 20 if r < 8 else 30
        clicks = -(-(s["xp_need"] - s["xp"]) // 4) if s["level"] < MAX_LEVEL else 0   # 升一级要买几次经验
        full = len(units) >= s["level"]                                                 # 人口没满就先买棋子，不急着升级
        level_to = s["level"] + 1 if full and s["level"] < MAX_LEVEL and s["gold"] - 4 * clicks >= floor else s["level"]
        return {"intent": f"主玩{trait}，留 {floor} 金币", "wanted": wanted, "level_to": level_to,
                "gold_floor": floor, "max_refresh": 6}


PROMPT = """你在玩一个自走棋游戏。根据当前状态，输出本回合的指令。
规则：买经验 4 金币，刷新商店 2 金币；每 10 金币每回合 1 利息，最多 5；3 个同名同星棋子自动合成高一星；
同羁绊上场 2 种棋子战力 +15%，4 种 +40%；上场人数不超过等级。
棋子资料（名字: 费用, 羁绊）：{units}
当前状态：{state}
只输出一个 JSON：{{"intent": "一句话", "wanted": [棋子名], "level_to": 整数, "gold_floor": 整数, "max_refresh": 整数}}"""


class LLMPlanner:
    """真模型的接口。call_llm 是一个函数：输入提示词字符串，返回模型的文字回答。
    返回内容解析失败或不合法时会抛异常，harness 会改用备用规划器。"""
    def __init__(self, call_llm):
        self.call_llm = call_llm

    def plan(self, s):
        state = {k: s[k] for k in ("round", "hp", "gold", "level", "xp", "xp_need", "shop", "bench", "board")}
        text = self.call_llm(PROMPT.format(units=json.dumps(UNITS, ensure_ascii=False),
                                           state=json.dumps(state, ensure_ascii=False)))
        match = re.search(r"\{.*\}", text, re.S)
        if not match:
            raise ValueError("模型的回答里没有 JSON")
        return json.loads(match.group(0))
