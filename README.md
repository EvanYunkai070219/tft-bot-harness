![TFT Bot Harness](docs/hero.png)

**每回合规划一次，每次操作都验证。**

让 VLM 像玩家一样打 TFT（云顶之弈 / 金铲铲）的 harness 设计。这一版先只读截图、只用鼠标，之后会接引擎。现在是设计稿加伪代码，还没接真实客户端。

[回合示例](#回合示例) · [系统架构](#系统架构) · [读屏与操作](#读屏与操作) · [验证与异常恢复](#验证与异常恢复) · [伪代码](#伪代码)

## 回合示例

![4-1 回合的商店：42 金币，7 级，保留 30 金币。五张牌依次是阿狸、亚索、金克丝、永恩、提莫，1 号格的亚索和 3 号格的永恩被选中](docs/round_example.png)

4-1 回合，42 金币，7 级。Planner 这回合给出的 order 是：

```json
{"level_to": 7, "wanted": ["亚索", "永恩"], "gold_floor": 30, "max_refresh": 6}
```

升到 7 级，商店里出现亚索或永恩就买，金币不低于 30，最多刷新 6 次。

已经 7 级，Executor 不用买经验，直接扫商店。1 号格是亚索，3 号格是永恩（格子从 0 数），各买一张。每买一张都重读屏幕，确认金币少了 4、那一格空了，再做下一步：

```
buy(1)   亚索   42 → 38 G   ok
buy(3)   永恩   38 → 34 G   ok
```

买完剩 34。刷新一次花 2 金币，刷完还在 30 以上，所以 Executor 接着刷新找牌，直到金币降到 30、刷满 6 次或者时间快到。

这一段是示意，不是真实对局的记录。

## 系统架构

![harness](docs/harness_overview.png)

一个回合跑一遍：Perception 把截图读成 state，Planner 调一次 VLM 得到这回合的 order，Executor 照着 order 点鼠标，每点一下 Verifier 重读屏幕确认，全程写 log。

VLM 一回合只调一次。备战阶段大概 30 秒，一次调用就要几秒，D 牌的时候一秒要点一下，每步都问模型来不及。所以模型只管这回合干什么，怎么点是代码的事。

order 是一个小 JSON，就是上面回合示例里的那一条。

Planner 的输入除了当前 state，还有本局的阵容计划和当前赛季的棋子、羁绊资料。资料放在文件里，版本更新时改文件，不改代码。模型给出的 order 先过一遍检查（棋子名存不存在，数值有没有越界），不过就退回一套固定规则。

截图和鼠标只出现在最底下两个函数里：`read_state()` 产出 state，`do(action)` 把动作发出去。之后接引擎，换的是这两个函数的实现，state、order、动作集合和核对流程都不变。

主循环见 [`pseudocode/harness.py`](pseudocode/harness.py)。

## 读屏与操作

### 读屏

![screen](docs/ui_zones.png)

TFT 的界面布局是固定的，所以按区域裁图分开处理，不把整屏丢给 VLM：

- 回合、血量、金币、等级、商店卡片、羁绊栏都是文字，直接 OCR。
- 棋盘和备战席上是 3D 模型，有皮肤，会互相遮挡，识别不稳。这部分 harness 自己记账：买了什么、放在哪格、几星，都是自己操作出来的，本来就知道。只有账和屏幕对不上的时候才让 VLM 看一次整屏来校正。
- 截图前等画面稳定（同一区域连续两帧一致），否则会读到动画的中间帧。

### 操作

模型和 Executor 都不碰像素坐标，只用下面这几个动作，坐标由 harness 查表：

```
buy(slot)   sell(unit)   refresh()   buy_xp()
move(src, dst)   equip(item, unit)   pick_augment(i)
```

Executor 拿到 order 后先升级，再扫商店买 wanted 里的牌，钱够就刷新接着扫，直到金币到 gold_floor 或者时间快到：

```python
def execute(order):
    s = read_state()
    while s.level < order.level_to and s.gold - 4 >= order.gold_floor:
        s = act(buy_xp())
    refreshed = 0
    while s.timer > 1.5:
        for slot, unit in enumerate(s.shop):
            if unit in order.wanted and s.gold >= cost(unit) and has_room(s, unit):
                s = act(buy(slot))
        if s.gold - 2 < order.gold_floor or refreshed == order.max_refresh:
            break
        s = act(refresh())
        refreshed += 1
    field_strongest(s)
```

见 [`pseudocode/interact.py`](pseudocode/interact.py)。

## 验证与异常恢复

这一版拿不到引擎数据，一个动作成没成功只能靠再读一次屏幕。所以每个动作带一个 expected，做完重读，和 expected 比：

| 动作 | expected |
| --- | --- |
| buy | 金币减少对应费用，该商店格变空，棋子出现在备战席或触发合成 |
| refresh | 金币 -2，商店内容变化 |
| buy_xp | 金币 -4，经验条前进或等级 +1 |
| move | 两个格子的内容互换 |
| sell | 棋子消失，金币增加 |

buy 的 expected 要懂规则：买到第三张同名牌会触发合成，备战席反而少一个棋子。

对不上的时候：

![verify](docs/verify_flow.png)

先等一下重读，多半是动画没播完。再重试一次，多半是没点上。还不行就跳过这个动作，以屏幕为准更新账本。连续 3 次失败这回合就停手，下回合让 Planner 重新来。

每个动作写一行 log：

```json
{"round": "4-1", "t": 23.5, "action": "buy(1)", "intent": "亚索", "gold": [42, 38], "status": "ok", "shot": "0412.png"}
```

`status` 取 `ok` / `fixed_by_reread` / `fixed_by_retry` / `failed`。

出问题时按 log 定位是哪一层：

- 截图和读出来的 state 不一致：Perception。
- state 没错但 order 不合理，比如 20 血还在存钱：Planner。
- order 合理，动作也发了，expected 没满足：Executor，或者输入没生效。
- 倒计时结束 order 没做完：超时。

线上对局没法整局重放，对手和商店都是随机的。但 log 里存了截图和 state，把截图重新喂给 Perception、把 state 重新喂给 Planner，前两类问题可以离线复现，改完用同一批数据回归。

见 [`pseudocode/verify.py`](pseudocode/verify.py)。

## 伪代码

| 文件 | 内容 |
| --- | --- |
| [`pseudocode/harness.py`](pseudocode/harness.py) | 主循环，Planner 的调用和 order 检查 |
| [`pseudocode/interact.py`](pseudocode/interact.py) | 读屏、动作到坐标的翻译、按 order 买牌和升级 |
| [`pseudocode/verify.py`](pseudocode/verify.py) | 每个动作的 expected、核对和重试、失败归类 |

都是伪代码，不能直接运行。

---

<sub>个人学习项目，与 Riot Games 无关，也未获其认可。横幅里的棋盘图和商店里的棋子图来自 Riot 官网与 Data Dragon，版权和商标归 Riot Games, Inc. 所有。</sub>
