# TFT 类游戏 bot 的 harness demo

一个文字版迷你自走棋，加上一套「每回合规划一次、代码执行并逐步核对」的 harness。
只用 Python 标准库，不需要 API key。

## 文件

| 文件 | 内容 |
| --- | --- |
| `sim.py` | 环境：迷你自走棋。只输出屏幕文字（`screen()`），只接受点击（`click()`）。可以故意制造两种故障：点击不生效、截图是旧画面 |
| `harness.py` | harness：感知（解析屏幕）、指令合法性检查、执行、每个动作的核对和四级处理、整理棋盘、日志 |
| `planners.py` | 规划器：随机、纯规则、启发式（代替模型）、真模型接口 `LLMPlanner` |
| `run_eval.py` | 批量评估：5 种配置各打 N 局，输出 `results.md` 和一局的完整日志 `sample_log.jsonl` |
| `test_all.py` | 自测 |

## 运行

```
python test_all.py        # 自测，应输出「全部通过」
python run_eval.py 1000   # 每种配置 1000 局，约半分钟
```

## 结果（每种配置 1000 局，5% 的点击不生效，10% 的截图是旧画面）

| 配置 | 平均存活回合 | 打满 20 回合 | 每回合模型调用 | 超时回合占比 | 每局买错牌 |
| --- | --- | --- | --- | --- | --- |
| A 随机指令 | 17.1 | 2% | 1.0 | 0% | 0 |
| B 纯规则 | 17.0 | 8% | 1.0 | 0% | 0 |
| C 启发式规划，每回合问一次 | 18.5 | 22% | 1.0 | 0% | 0 |
| D 同 C，但每个动作都问一次 | 16.9 | 7% | 3.9 | 43.0% | 0.004 |
| E 同 C，但关掉核对和稳定读屏 | 18.2 | 17% | 1.0 | 0% | 0.11 |

完整的列（胜场、利息、核对发现和解决的异常数）见 `results.md`。

- C 对 D：每个动作都问模型，43% 的回合做不完。
- C 对 E：C 每局平均发现 5.9 次异常，重读解决 1.6 次，重做解决 3.9 次，0.36 次未解决。关掉核对后每局平均买错 0.11 张牌。
- C 对 B：会根据手牌调整的规划，比固定阵容的规则好。

## 这些数字说明什么，不说明什么

- 模拟器的战力公式和对手强度是自拟的，不是真实游戏。
- 「一次模型调用 5 秒、一次点击 0.5 秒」是假设，在 `harness.py` 的 `latency` 和 `sim.py` 的 `click` 里可以改。
- 配置 C 的规划器是一段启发式规则，不是真实模型。
- 所以结果说明的是 harness 结构的作用，不代表在真实游戏里的表现。

## 换成真实模型

`LLMPlanner(call_llm)` 里的 `call_llm` 是一个函数：输入提示词字符串，返回模型的文字回答。
用你手上的模型 SDK 包一层传进去即可。模型的回答解析失败或不合法时，harness 会自动改用纯规则规划器，并在日志里记下原因。
这条路径只用假模型测过（见 `test_all.py`），没有用真实模型跑过。

```python
from sim import MiniTFT
from harness import Harness
from planners import LLMPlanner, RulePlanner

def call_llm(prompt: str) -> str:
    ...  # 在这里调用你的模型，返回它的文字回答

game = MiniTFT(seed=0, p_drop=0.05, p_stale=0.10)
print(Harness(game, LLMPlanner(call_llm), RulePlanner(), log_path="game.jsonl").play())
```
