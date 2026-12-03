"""Published road attributes shared by the editor, simulation and renderer."""

MODES = {
    'ordinary': '普通双向',
    'passing': '双向减速会车',
    'single': '单车道交替放行',
}


def policy(road):
    values = road.get('traffic', {})
    if not isinstance(values, dict):
        raise ValueError('道路通行属性应为对象')
    mode = values.get('mode', 'ordinary')
    width = values.get('width_m')
    start = values.get('start_fraction', 0)
    end = values.get('end_fraction', 1)
    limit = values.get('passing_speed_kmh')
    if not isinstance(mode,str) or mode not in MODES:
        raise ValueError('请选择有效的会车方式')
    if width is not None and (type(width) not in (int, float) or not .1 <= width <= 200):
        raise ValueError('有效宽度应为 0.1–200 m，未知可留空')
    if (type(start) not in (int, float) or type(end) not in (int, float)
            or not 0 <= start < end <= 1):
        raise ValueError('受限区间需满足 0% ≤ 起点 < 终点 ≤ 100%')
    if mode != 'ordinary' and road.get('direction', 'both') != 'both':
        raise ValueError('减速会车和交替放行仅适用于双向道路')
    if mode == 'passing' and (type(limit) not in (int, float) or not 1 <= limit <= 45):
        raise ValueError('双向减速会车需填写 1–45 km/h 的会车限速')
    if mode == 'ordinary':
        start, end = 0, 1
    return dict(mode=mode, width_m=width, start_fraction=start, end_fraction=end,
                passing_speed_kmh=limit if mode == 'passing' else None)
