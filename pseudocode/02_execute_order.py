"""第 4 节：按本回合指令升级、买牌、刷新

伪代码：用来说明逻辑，不能直接运行。可运行的版本在 demo/ 里。
"""

def execute(order):
    s = read_state()
    # 第一段：升级
    while s.level < order.level_to and s.gold - 4 >= order.gold_floor:
        act("buy_xp"); s = read_state()
    # 第二、三段：买牌，刷新，再买牌
    while s.timer > 1.5:                                  # 最后 1.5 秒不再操作
        for slot, unit in enumerate(s.shop):
            if unit in order.wanted and s.gold >= cost(unit) and has_room(s, unit):
                act("buy", slot); s = read_state()
        if s.gold - 2 < order.gold_floor:                 # 再刷新就低于留底了，停
            break
        act("refresh"); s = read_state()
    tidy_board(s, order)                                  # 最强的上场，多余的卖掉
