![TFT Bot Harness](docs/hero.png)

**每个备战回合做一次规划，每次操作后核对结果。**

以 TFT（云顶之弈 / 金铲铲）的备战回合为例，设计一个游戏 agent 的控制与测试框架。仓库包含架构图、回合示例和三份不可直接运行的 Python 伪代码。目前还没有客户端接入、真实对局日志或性能评测。下面用同一个买牌例子说明哪些流程已经写成伪代码，以及接入测试环境后可以怎样扩展。

[回合示例](#回合示例) · [系统架构](#系统架构) · [读屏与操作](#读屏与操作) · [验证与异常恢复](#验证与异常恢复) · [测试环境设计](#测试环境设计) · [日志与回放](#日志与回放) · [伪代码](#伪代码)

## 回合示例

![4-1 回合的商店：42 金币，7 级，保留 30 金币。五张牌依次是阿狸、亚索、金克丝、永恩、提莫，1 号格的亚索和 3 号格的永恩被选中](docs/round_example.png)

4-1 回合，42 金币，7 级。Planner 这回合给出的 order 是：

```json
{"level_to": 7, "wanted": ["亚索", "永恩"], "gold_floor": 30, "max_refresh": 6}
```

升到 7 级，商店里出现亚索或永恩就买，金币不低于 30，最多刷新 6 次。

按图中设定，两张目标牌都值 4 金币。已经 7 级，Executor 不用买经验，直接扫商店。1 号格是亚索，3 号格是永恩（格子从 0 数），各买一张。每买一张都重读屏幕，确认金币少了 4、那一格空了，再做下一步：

```
buy(1)   亚索   42 → 38 G   ok
buy(3)   永恩   38 → 34 G   ok
```

买完剩 34。刷新一次花 2 金币，刷完还在 30 以上，所以 Executor 接着刷新找牌，刷完剩 32。即使此时又刷出一张 4 费目标牌，买完只剩 28，也要跳过。此时还可以再刷新一次，刚好留下 30。

这一段是示意，不是真实对局的记录。

## 系统架构

**伪代码中的三个决策层级**

```mermaid
flowchart TD
M["整局记忆 · GamePlan<br/>目标阵容与缺牌"] --> P
    K["长期知识 · 赛季文件<br/>按目标阵容检索资料"] --> P
    S["备战开始<br/>读取当前 state"] --> P
    P["回合规划 · Planner<br/>调用一次 VLM，检查 order"] -->|有效订单| E
    P -->|无效订单| F["规则兜底"]
    F --> E
    E["单步执行 · Executor<br/>按等级、目标牌和预算选动作"] -->|一个动作| V["执行后重读 · Verifier<br/>核对预期，记录结果"]
    V -->|用新状态继续| E
    E -->|本回合执行结束| U["用 order 和最新 state 更新 GamePlan"]
    classDef state fill:#edf5f7,stroke:#40747d,color:#192b35
    class M,K,S,U state
    classDef plan fill:#fff4d9,stroke:#977026,color:#192b35
    class P,F plan
    classDef act fill:#edf1fc,stroke:#566c9c,color:#192b35
    class E,V act
```

规划分三层，时间跨度和输出各不相同。

| 层级 | 输入与决策 | 输出 |
| --- | --- | --- |
| 整局策略 | `GamePlan` 记录目标阵容、缺牌和同行，每回合结束后更新。如何选定或转向阵容仍是设计项 | 跨回合沿用的阵容计划 |
| 回合规划 | Planner 读取当前 state、阵容计划和相关赛季资料，每个备战回合调用一次 VLM。订单里的棋子名或数值无效时，走规则兜底 | 带等级目标、目标牌、金币底线和刷新上限的 order |
| 单步执行 | Executor 按固定规则决定下一步，Verifier 比较动作前后的 state | 一个动作及其核对结果，随后用新状态继续 |

这里的“确定性”指同一个 order 和同一串观测会让执行规则作出相同选择；商店随机性、输入是否生效、读屏误差仍会改变结果。每回合一次是**规划调用**的预算，感知层在账本漂移时另有一次整屏识别的路径。

### 阵容选择与记忆

伪代码里的 `retrieve(season_files, game_plan.target_comp)` 已经以目标阵容为检索条件。赛季文件是长期知识的接口，适合存放棋子、费用、羁绊和带版本号的候选阵容；仓库目前只画出了检索流程。短期记忆有两种用途：`GamePlan` 在本局内保留策略，账本则维护棋盘和备战席的估计。金币、商店和倒计时取自当下观测。

**拟议的动态选阵容。** 开局先保留几个与来牌、装备相容的候选。例如两套阵容共用前排，可以先买这张共用牌。到升级或大搜前，再根据已有对子、关键装备、血量和搜牌预算重排候选；若能观测对手，再计入同行数。只有新阵容的收益足以覆盖卖牌、换装受限和重建棋盘的代价，才更新目标，让下一回合的 `wanted` 随之改变。候选库、评分和转阵阈值都待实现。

主循环见 [`pseudocode/harness.py`](pseudocode/harness.py)。

## 读屏与操作

### 读屏

**一次读屏如何得到 state（伪代码）**

```mermaid
flowchart TD
I["等待画面稳定 · 获取截图"] --> H["HUD 局部 OCR<br/>金币、等级、血量、倒计时"]
    I --> C["商店局部 OCR<br/>五个槽位的牌名"]
    B["内部账本<br/>棋盘与备战席的估计"] --> D{"账本与 HUD 的金币一致？"}
    H --> D
    D -->|一致| S["返回局部读数与账本组成的 state"]
    C --> S
    D -->|不一致| V["VLM 重读整屏<br/>用校正状态同步账本并返回"]
    classDef state fill:#edf5f7,stroke:#40747d,color:#192b35
    class I,H,C,B,S state
    classDef plan fill:#fff4d9,stroke:#977026,color:#192b35
    class D,V plan
```

伪代码以固定分辨率下量好的区域为起点：

- 裁出 HUD 读金币、等级、血量和倒计时，裁出商店读牌名。
- 棋盘和备战席上是 3D 模型，有皮肤，会互相遮挡，识别不稳。这部分 harness 自己记账：买了什么、放在哪格、几星，都是自己操作出来的，本来就知道。伪代码用金币不一致触发整屏 VLM 校正；只摆错位置而金币一致时，这个条件抓不到。
- 截图前等画面稳定（同一区域连续两帧一致），否则会读到动画的中间帧。

**拟议的 OCR 优化。** 同一窗口布局下缓存区域坐标和未变化区域的识别结果。买牌后优先重读金币和目标商店格，刷新后重读整个商店；场景或分辨率改变时让缓存失效。可在带标注的截图上一起测字段准确率和从点击到核对完成的 P95 延迟，判断省下的时间是否牺牲了核对质量。

### 操作

模型和 Executor 都不碰像素坐标，只用下面这几个动作，坐标由 harness 查表：

```
buy(slot)   sell(unit)   refresh()   buy_xp()
move(src, dst)   equip(item, unit)   pick_augment(i)
```

买牌、卖牌、刷新、买经验和移动在 `do(action)` 里有点击或拖动示意；装备和强化选择只列为动作接口。

Executor 拿到 order 后先升级，再扫商店买 wanted 里的牌，钱够就刷新接着扫，直到金币到 gold_floor 或者时间快到：

```python
def execute(order):
    s = read_state()
    while s.level < order.level_to and s.gold - 4 >= order.gold_floor:
        s = act(buy_xp())
    refreshed = 0
    while s.timer > 1.5:
        for slot, unit in enumerate(s.shop):
            if (unit in order.wanted and has_room(s, unit)
                    and s.gold - cost(unit) >= order.gold_floor):
                s = act(buy(slot))
        if s.gold - 2 < order.gold_floor or refreshed == order.max_refresh:
            break
        s = act(refresh())
        refreshed += 1
    field_strongest(s)
```

见 [`pseudocode/interact.py`](pseudocode/interact.py)。

## 验证与异常恢复

发出鼠标事件后，`act` 用动作前后的状态核对结果。不同观测源能证明的事情不同：

| 动作 | 当前伪代码检查 | 接入测试环境后可补的证据 |
| --- | --- | --- |
| buy | 金币减少对应费用，目标商店格变空 | 棋子进入备战席或触发合成。买到第三张时，单看备战席数量容易误判 |
| refresh | 金币减少 2 | 商店刷新事件。新旧商店可能恰好长得一样 |
| buy_xp | 金币减少 4 | 经验增加或升级 |
| move / sell | 两格内容互换 / 原格变空且金币增加 | 棋子位置或出售事件。账本里自己写入的位置缺少独立的确认 |

**一次买牌最多重发一次（当前伪代码）**

```mermaid
flowchart TD
A["发出 buy，读取新状态"] --> C{"扣款正确且目标格变空？"}
    C -->|是| OK["成功 · 连续失败数清零"]
    C -->|否| R["等待 0.3 秒，只重读"]
    R -->|符合预期| OK
    R -->|仍不符| T["重发一次 buy，再读状态"]
    T -->|符合预期| OK
    T -->|仍不符| F["记录失败，同步账本<br/>连续失败数加一"]
    F -->|少于 3 次| N["返回最新状态"]
    F -->|达到 3 次| X["停止本回合"]
    OK --> N
    classDef act fill:#edf1fc,stroke:#566c9c,color:#192b35
    class A,R,T act
    classDef plan fill:#fff4d9,stroke:#977026,color:#192b35
    class C plan
    classDef state fill:#edf5f7,stroke:#40747d,color:#192b35
    class OK,N state
    classDef stop fill:#faece7,stroke:#a35b45,color:#192b35
    class F,X stop
```

伪代码先等 0.3 秒重读，仍不符合预期就重发一次；最后仍失败则同步账本并记录失败。连续失败 3 次就停下本回合，成功则清零计数。

**待补的重试条件。** 假设买牌后已经扣钱，但商店动画还没结束，此时直接再点可能买错牌。实际接入时应先确认仍在备战阶段、目标格仍是原牌、金币未扣且预算和时间仍够，再允许重发。结果不明时跳过并重新观测。次数上限约束重试成本，重发前检查约束重复操作的副作用。

## 测试环境设计

**拟议接口 · 两种动作入口，两条观测路径**

```mermaid
flowchart TD
G["Gameplay Planner<br/>按阵容与预算选动作"] --> E["共用执行接口<br/>例：购买指定槽位"]
    T["Test Planner<br/>从指定初态执行用例"] --> E
    E -->|鼠标输入| UI["自有 UE 测试环境 · 玩家界面"]
    E -->|测试桥命令| ENG["游戏逻辑"]
    UI -->|处理玩家输入| ENG
    UI -->|截图| O["玩家可见状态 · OCR"]
    ENG -->|测试桥快照| S["引擎状态 · 帧号与动作回执"]
    O -->|画面证据| V["按动作和帧对齐<br/>核对扣款、商店格和最终余额"]
    S -->|独立参照| V
    classDef plan fill:#fff4d9,stroke:#977026,color:#192b35
    class G,T plan
    classDef act fill:#edf1fc,stroke:#566c9c,color:#192b35
    class E,UI,ENG act
    classDef state fill:#edf5f7,stroke:#40747d,color:#192b35
    class O,S,V state
```

**拟议的 UE 测试桥。** 在团队有权修改的 Unreal Engine 测试项目里，可以加一个仅在测试构建启用的适配层。`read_state()` 从游戏线程发布的快照取回合、金币、商店槽位和棋子 ID；`do(action)` 把语义动作交给游戏自身的输入或命令处理流程。为快照附上帧号，为动作附上请求 ID，Verifier 就能等到该动作处理后的快照再核对。这是面向自有测试环境的接口草案，仓库与 TFT 客户端之间没有引擎连接。

两条观测路径可以同时保留。测玩法规则时，Planner 可以读引擎快照；测玩家视角时，Planner 只读截图识别结果，鼠标走 UI，引擎快照单独作为测试断言的参照。例如引擎已记录买牌、画面仍显示旧商店时，对齐帧号再比对，就能区分一次输入失败和一次画面更新延迟。

| 拟议的 Planner 用法 | 目标 | 同一次买牌如何判定 |
| --- | --- | --- |
| Gameplay Planner | 在经济和血量约束下补强阵容 | 只在预算允许时买目标牌，核对后更新本局计划 |
| Test Planner | 从指定初态覆盖一个测试场景 | 设金币 34、底线 30、商店有两张 4 费目标牌；断言只买一张，余额为 30，第二格保留 |

两种模式可以共用动作和观察接口。测试模式还需要可控的初始棋盘、商店和断言；目前没有可执行的测试桥或场景运行器。

## 日志与回放

伪代码在每步结束时调用 `log(action, before, after, status)`。下面是预期的日志格式示例：

```json
{"round": "4-1", "t": 23.5, "action": "buy(1)", "intent": "亚索", "gold": [42, 38], "status": "ok", "shot": "0412.png"}
```

`status` 取 `ok` / `fixed_by_reread` / `fixed_by_retry` / `failed`。排查时从截图往后看：读错金币查感知，读对金币却下错预算查规划，订单合理但状态未按预期变化则查输入、核对条件和剩余时间。

离线回放还需实际保存截图、解析后的 state、order 和版本信息。保留截图可回归 OCR，固定 state 和 order 可复查执行器的选择；重新调用 VLM 可能得到另一份 order。整局复现还需要可重置的环境及受控的商店和对手行为。仓库没有回放样本或跑分，无法据此估计胜率、识别延迟或恢复成功率。

## 伪代码

| 文件 | 内容 |
| --- | --- |
| [`pseudocode/harness.py`](pseudocode/harness.py) | 主循环，Planner 的调用和 order 检查 |
| [`pseudocode/interact.py`](pseudocode/interact.py) | 读屏、动作到坐标的翻译、按 order 买牌和升级 |
| [`pseudocode/verify.py`](pseudocode/verify.py) | 每个动作的 expected、核对和重试、失败归类 |

都是伪代码，不能直接运行。

---

<sub>个人学习项目，与 Riot Games 无关，也未获其认可。横幅里的棋盘图和商店里的棋子图来自 Riot 官网与 Data Dragon，版权和商标归 Riot Games, Inc. 所有。</sub>
