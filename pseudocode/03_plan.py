"""第 5 节：每回合调用一次模型，得到本回合指令

伪代码：用来说明逻辑，不能直接运行。可运行的版本在 demo/ 里。
"""

def plan(state, game_plan):
    docs    = retrieve(season_files, query=game_plan.target_comp)   # 只取相关的几条资料
    lessons = load(lessons_file)[-5:]                               # 最近几条跨局教训
    prompt  = render(DEFAULT_RULES, state, game_plan, docs, lessons)
    order   = parse_json(call_model(prompt))                        # 整个回合只有这一次模型调用
    if not valid(order, state):                                     # 棋子名不存在、数值越界
        order = rule_planner(state)                                 # 改用备用规则，并记入日志
    game_plan.update(order)                                         # 本局计划只保留最新版
    return order
