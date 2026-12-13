<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/img/tft-logo-dark.svg">
    <img src="docs/img/tft-logo-light.svg" width="300" alt="Teamfight Tactics">
  </picture>
</p>

<h1 align="center">tft-bot-harness</h1>

<p align="center">
  <img src="docs/img/shop.png" width="620" alt="商店里的五张牌：阿狸、亚索、金克丝、永恩、提莫">
</p>

让 VLM 像玩家一样打 TFT（云顶之弈 / 金铲铲）的 harness 设计。输入只有截图，输出只有鼠标操作，不读内存，不接引擎。

现在是设计稿加伪代码，还没接真实客户端。

## Harness

![harness](docs/harness_overview.png)

一个回合跑一遍：Perception 把截图读成 state，Planner 调一次 VLM 得到这回合的 order，Executor 照着 order 点鼠标，每点一下 Verifier 重读屏幕确认，全程写 log。

VLM 一回合只调一次。备战阶段大概 30 秒，一次调用就要几秒，D 牌的时候一秒要点一下，每步都问模型来不及。所以模型只管这回合干什么，怎么点是代码的事。

order 是一个小 JSON：

```json
{"level_to": 7, "wanted": ["亚索", "永恩"], "gold_floor": 30, "max_refresh": 6}
```

升到 7 级，商店里出现 <img src="docs/img/yasuo.png" width="22" align="top" alt=""> 亚索或 <img src="docs/img/yone.png" width="22" align="top" alt=""> 永恩就买，金币不低于 30，最多刷新 6 次。

Planner 的输入除了当前 state，还有本局的阵容计划和当前赛季的棋子、羁绊资料。资料放在文件里，版本更新时改文件，不改代码。模型给出的 order 先过一遍检查（棋子名存不存在，数值有没有越界），不过就退回一套固定规则。

主循环见 [`pseudocode/harness.py`](pseudocode/harness.py)。

## 交互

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

## 结果读取和失败检测

没有引擎数据，一个动作成没成功只能靠再读一次屏幕。所以每个动作带一个 expected，做完重读，和 expected 比：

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

---

<sub>个人学习项目，与 Riot Games 无关，也未获其认可。Teamfight Tactics 标志和棋子图标来自 Riot 官网与 Data Dragon，版权和商标归 Riot Games, Inc. 所有。</sub>
