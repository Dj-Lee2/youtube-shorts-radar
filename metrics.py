"""채널 기준선과 시점별 조회 변화를 계산하는 순수 함수."""
import statistics

DAY = 86400
HOUR = 3600
REL_MIN_N = 5  # 평소 대비를 내려면 채널 쇼츠가 이만큼은 모여야 한다


def channel_medians(per_ch):
    """채널별 (쇼츠 조회수 중앙값, 조회수를 아는 쇼츠 수). 하나도 없으면 (None, 0)."""
    out = {}
    for ch, lst in per_ch.items():
        views = [v for v, _, _ in lst if v is not None]
        out[ch] = (int(statistics.median(views)) if views else None, len(views))
    return out


def rel_of(views, med, n):
    """평소 대비 = 조회수 ÷ 그 채널 쇼츠 조회수 중앙값. 표본이 REL_MIN_N개 미만이면 None."""
    if views is None or not med or n < REL_MIN_N:
        return None
    return round(views / med, 3)


def growth(points, window, published):
    """points: [(ts, views)] 오름차순. window 동안 늘어난 조회수(없으면 None)."""
    if not points:
        return None
    t1, v1 = points[-1]
    older = [p for p in points if p[0] <= t1 - window * 0.75]
    if older:
        target = t1 - window
        t0, v0 = min(older, key=lambda p: abs(p[0] - target))
        if t1 > t0:
            # 정수 관측값을 먼저 곱해 실수 연산 후 절삭할 때 생기는 1회 손실을 막는다.
            return max(0, (v1 - v0) * window // (t1 - t0))
    if published and t1 > published and t1 - published <= window * 1.3:
        age = t1 - published
        return v1 if age <= window else int(v1 * window / age)
    return None


def velocity(points):
    """최근 조회수 속도(시간당). 2시간 이상 떨어진 마지막 두 점."""
    if len(points) < 2:
        return None
    t1, v1 = points[-1]
    for t0, v0 in reversed(points[:-1]):
        if t1 - t0 >= 2 * HOUR:
            return max(0.0, (v1 - v0) / ((t1 - t0) / HOUR))
    return None
