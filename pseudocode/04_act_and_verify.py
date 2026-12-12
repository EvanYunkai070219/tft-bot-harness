"""第 6 节：做一个动作并核对，没对上就逐级处理

伪代码：用来说明逻辑，不能直接运行。可运行的版本在 demo/ 里。
"""

def act(action, expected):                 # expected：做完后屏幕应该变成什么样
    before = read_state()
    do(action)
    after = read_state()
    if expected(before, after): return OK
    after = read_state()                   # ① 再读一次
    if expected(before, after): return OK
    do(action); after = read_state()       # ② 重做一次
    if expected(before, after): return OK
    ledger.sync(after)                     # ③ 跳过，以屏幕为准
    fail_streak += 1
    if fail_streak >= 3: stop_this_round() # ④ 停手
    return FAILED
