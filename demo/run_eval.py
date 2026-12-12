"""批量评估：python run_eval.py [局数]
每种配置用相同的一批随机种子各打 N 局，输出一张对比表（results.md）和一局的完整日志（sample_log.jsonl）。
故障设置：5% 的点击不生效，10% 的截图是旧画面。
"""
import json
import sys
from sim import MiniTFT
from harness import Harness
from planners import RandomPlanner, RulePlanner, AdaptivePlanner

N = int(sys.argv[1]) if len(sys.argv) > 1 else 300
FAULTS = dict(p_drop=0.05, p_stale=0.10)

CONFIGS = [  # 名字, 规划器, harness 参数
    ("A 随机指令", lambda seed: RandomPlanner(seed), {}),
    ("B 纯规则", lambda seed: RulePlanner(), {}),
    ("C 启发式规划，每回合问一次", lambda seed: AdaptivePlanner(), {}),
    ("D 同 C，但每个动作都问一次", lambda seed: AdaptivePlanner(), {"mode": "per_action"}),
    ("E 同 C，但关掉核对和稳定读屏", lambda seed: AdaptivePlanner(), {"verify": False, "stable": False}),
]


def run(make_planner, kwargs, seed, log_path=None):
    game = MiniTFT(seed=seed, **FAULTS)
    m = Harness(game, make_planner(seed), RulePlanner(), log_path=log_path, **kwargs).play()
    m.update(game.truth)
    return m


def mean(rows, key):
    return sum(r[key] for r in rows) / len(rows)


rows_out = []
for name, make_planner, kwargs in CONFIGS:
    rows = [run(make_planner, kwargs, seed) for seed in range(N)]
    rounds = sum(r["rounds"] for r in rows)
    rows_out.append({
        "配置": name,
        "平均存活回合": round(mean(rows, "final_round"), 1),
        "打满 20 回合的比例": f"{100 * sum(r['final_hp'] > 0 for r in rows) / N:.0f}%",
        "平均胜场": round(mean(rows, "wins"), 1),
        "平均利息": round(mean(rows, "interest"), 1),
        "每回合模型调用": round(sum(r["planner_calls"] for r in rows) / rounds, 1),
        "超时回合占比": f"{100 * sum(r['timeout_rounds'] for r in rows) / rounds:.1f}%",
        "每局核对发现异常": round(mean(rows, "verify_fail"), 1),
        "其中重读解决": round(mean(rows, "fixed_by_reread"), 1),
        "其中重做解决": round(mean(rows, "fixed_by_retry"), 1),
        "未解决": round(mean(rows, "unfixed"), 2),
        "每局实际丢失的点击": round(mean(rows, "dropped"), 1),
        "每局买错牌": round(mean(rows, "wrong_buys"), 3),
    })

keys = list(rows_out[0])
table = ["| " + " | ".join(keys) + " |", "|" + " --- |" * len(keys)]
table += ["| " + " | ".join(str(r[k]) for k in keys) + " |" for r in rows_out]
text = f"每种配置 {N} 局，故障：{FAULTS}\n\n" + "\n".join(table) + "\n"
print(text)
open("results.md", "w", encoding="utf-8").write(text)
json.dump(rows_out, open("results.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
run(CONFIGS[2][1], CONFIGS[2][2], seed=7, log_path="sample_log.jsonl")
