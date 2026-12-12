"""自测：python test_all.py"""
from sim import MiniTFT, board_power
from harness import Harness, parse, validate
from planners import RulePlanner, AdaptivePlanner, LLMPlanner


def test_merge_and_parse():
    g = MiniTFT(seed=1)
    g.gold = 50
    g.shop = ["新兵", "新兵", "新兵", "学徒", "盾卫"]
    for i in (1, 2, 3):
        g.click(f"shop:{i}")
    s = parse(g.screen())
    assert s["gold"] == 47 and s["bench"][0] == ("新兵", 2) and s["bench"][1] is None, s   # 三合一
    assert s["shop"][:3] == [None, None, None] and s["timer"] == 28.5
    g.click("move:bench:1:board:1")
    assert parse(g.screen())["board"][0] == ("新兵", 2)
    assert board_power(g.board) == 2.0


def test_board_cap_and_buy_when_bench_full():
    g = MiniTFT(seed=1)
    g.bench = [("学徒", 1)] * 2 + [("盾卫", 1)] * 2 + [("骑士", 1)] * 2 + [("术士", 1)] * 2 + [("剑客", 1)]
    g.gold = 10
    g.shop = ["剑豪", "学徒", None, None, None]
    g.click("shop:1")                       # 备战席满且不能合成：买不了
    assert g.gold == 10
    g.click("shop:2")                       # 备战席满但能三合一：可以买
    assert g.gold == 9 and g.bench[0] == ("学徒", 2) and g.bench[1] is None
    g.click("move:bench:1:board:1"); g.click("move:bench:3:board:2")
    g.click("move:bench:4:board:3")         # 等级 2，人口已满，第 3 个上不去
    assert g.board[2] is None and g.bench[3] == ("盾卫", 1)


def test_verify_catches_dropped_click():
    g = MiniTFT(seed=3, p_drop=1.0)          # 所有点击都不生效
    h = Harness(g, RulePlanner(), RulePlanner())
    h.out_of_time, h.stuck, h.fail_streak = False, False, 0
    s = h.read()
    t, good = h.act(s, "buy_xp", "xp", lambda a, b: b["gold"] == a["gold"] - 4)
    assert good is False and h.m["verify_fail"] == 1 and h.m["unfixed"] == 1 and h.m["actions"] == 2   # 重做过一次
    assert t["gold"] == s["gold"]            # 以屏幕为准：金币没变


def test_validate_and_fallback():
    s = parse(MiniTFT(seed=1).screen())
    ok = validate({"wanted": ["新兵"], "level_to": 3, "gold_floor": 10, "max_refresh": 2}, s)
    assert ok["wanted"] == ["新兵"] and ok["fill_board"] is True
    for bad in ({"wanted": ["亚索"]}, {"level_to": 1}, {"gold_floor": 999}, {"max_refresh": "3"}, "不是字典"):
        try:
            validate(bad, s)
            raise AssertionError(f"应该拒绝 {bad}")
        except ValueError:
            pass
    # 假模型：第一次回答正常，之后回答乱码 -> harness 应改用备用规划器，并且照常打完
    answers = iter(['好的 {"intent":"x","wanted":["新兵","剑客"],"level_to":2,"gold_floor":0,"max_refresh":1}'])
    fake = lambda prompt: next(answers, "我不知道")
    g = MiniTFT(seed=5)
    m = Harness(g, LLMPlanner(fake), RulePlanner()).play()
    assert g.over and m["invalid_orders"] == m["rounds"] - 1, m


def test_full_game_runs_with_faults():
    for seed in range(20):
        g = MiniTFT(seed=seed, p_drop=0.1, p_stale=0.2)
        m = Harness(g, AdaptivePlanner(), RulePlanner()).play()
        assert g.over and m["final_round"] == g.round and g.truth["wrong_buys"] == 0, (seed, m, g.truth)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("通过", name)
    print("全部通过")
