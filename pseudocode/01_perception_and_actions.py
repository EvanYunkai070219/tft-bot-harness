"""第 3 节：读屏幕，把动作名翻译成鼠标操作

伪代码：用来说明逻辑，不能直接运行。可运行的版本在 demo/ 里。
"""

SLOT = {"shop": [...], "bench": [...], "board": [...]}   # 每个格子的屏幕坐标，事先量好

def read_state():
    img = wait_until_stable(screenshot)              # 连续两帧相同才算稳定
    scene = classify_scene(img)                      # 备战 / 战斗 / 选秀 / 选强化 / 结算
    s = State(scene)
    s.gold, s.level, s.hp, s.timer = ocr_numbers(crop(img, HUD))
    s.shop = ocr_card_names(crop(img, SHOP))
    s.bench, s.board = ledger.bench, ledger.board    # 棋子以账本为准
    if ledger.gold != s.gold:                        # 账本和屏幕对不上
        s = vlm_read_full_screen(img)                # 让 VLM 看整屏，以屏幕为准
        ledger.sync(s)
    return s

def do(action):                                      # 例：do(("buy", 3))
    kind, *args = action
    if kind == "buy":  click(SLOT["shop"][args[0]])
    if kind == "move": drag(SLOT[args[0]], SLOT[args[1]])
    ...
