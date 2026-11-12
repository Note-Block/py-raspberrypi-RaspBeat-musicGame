"""Milestone 04 测试：判定核心（judge / input_matcher / health / score / combo / grade / status）。"""
from config import CONFIG, ms_to_tick
from content.models import ChartNote, InputEvent, InputType, JudgmentKind, JudgmentType, Key, NoteType
from gameplay.combo import Combo
from gameplay.grade import compare_grade, grade_for_accuracy, Grade
from gameplay.health import Health, apply_health
from gameplay.input_matcher import InputMatcher, build_units
from gameplay.judge import judge_down, judge_tail, is_overdue
from gameplay.result import compute_accuracy
from gameplay.score import final_score
from gameplay.status import compare_status, status_for, Status

T = ms_to_tick
# 判定窗口直接取 CONFIG，跟随用户调参
PURE = CONFIG.JUDGE.PURE_WINDOW_MS
FAR = CONFIG.JUDGE.FAR_WINDOW_MS
IGNORE = CONFIG.JUDGE.TOO_EARLY_IGNORE_MS


def test_judge_down_boundaries():
    assert judge_down(T(-IGNORE - 1), 0) is None  # 过早忽略
    assert judge_down(T(-IGNORE), 0) == JudgmentType.LOST
    assert judge_down(T(-FAR), 0) == JudgmentType.FAR
    assert judge_down(T(-PURE), 0) == JudgmentType.PURE
    assert judge_down(T(PURE), 0) == JudgmentType.PURE
    assert judge_down(T(PURE + 1), 0) == JudgmentType.FAR
    assert judge_down(T(FAR), 0) == JudgmentType.FAR
    assert judge_down(T(FAR + 1), 0) is None      # 过晚，等待自动 LOST


def test_judge_tail_boundaries():
    assert judge_tail(T(-FAR), 0) == JudgmentType.PURE
    assert judge_tail(T(-FAR - 1), 0) == JudgmentType.LOST
    assert judge_tail(T(FAR), 0) == JudgmentType.PURE
    assert judge_tail(T(FAR + 1), 0) == JudgmentType.LOST


def test_is_overdue():
    from content.models import JudgmentUnit
    unit = JudgmentUnit(unit_id=0, note_id=0, lane=1, kind=JudgmentKind.SINGLE, target_time=T(1000))
    assert not is_overdue(unit, T(1000) + T(FAR))
    assert is_overdue(unit, T(1000) + T(FAR + 1))


# ---- input matcher ----

def _single(lane, head, note_id=0):
    return ChartNote(note_id=note_id, lane=lane, type=NoteType.SINGLE, head_time=head)


def _long(lane, head, tail, note_id=0):
    return ChartNote(note_id=note_id, lane=lane, type=NoteType.LONG, head_time=head, tail_time=tail)


def test_build_units():
    units = build_units([_single(1, T(1000)), _long(2, T(2000), T(3000))])
    assert len(units) == 3
    kinds = [u.kind for u in units]
    assert kinds.count(JudgmentKind.SINGLE) == 1
    assert kinds.count(JudgmentKind.HEAD) == 1
    assert kinds.count(JudgmentKind.TAIL) == 1


def test_matcher_no_note_ignores_down():
    m = InputMatcher(build_units([]))
    assert m.match_down(1, T(1000)) is None
    assert m.match_up(1, T(1000)) is None


def test_matcher_down_early_ignore():
    m = InputMatcher(build_units([_single(1, T(1000))]))
    assert m.match_down(1, T(1000 - IGNORE - 1)) is None   # 过早 -> 忽略
    assert m.match_down(1, T(1000 - IGNORE)) is not None   # 边界 -> 匹配（judge 判 LOST）


def test_matcher_long_flow():
    m = InputMatcher(build_units([_long(1, T(1000), T(2000))]))
    head = m.match_down(1, T(1000))
    assert head is not None and head.kind is JudgmentKind.HEAD
    tail = m.resolve_head(head, JudgmentType.PURE)
    assert tail is not None and tail.kind is JudgmentKind.TAIL
    assert m.is_holding(1)
    # HOLDING 中重新按下不匹配新 Head
    assert m.match_down(1, T(1500)) is None
    # UP 匹配 tail
    assert m.match_up(1, T(2000)) is tail


def test_matcher_head_lost_forces_tail_lost():
    m = InputMatcher(build_units([_long(1, T(1000), T(2000))]))
    head = m.match_down(1, T(1000))
    m.resolve_head(head, JudgmentType.FAR)
    # 模拟 Head LOST 场景：直接对另一个长键
    m2 = InputMatcher(build_units([_long(2, T(1000), T(2000))]))
    h2 = m2.match_down(2, T(1000))
    m2.resolve_head(h2, JudgmentType.LOST)
    tail = m2.force_lost_tail(h2.note_id)
    assert tail is not None and tail.judgment_state is JudgmentType.LOST
    assert not m2.is_holding(2)


def test_matcher_up_without_holding_ignored():
    m = InputMatcher(build_units([_single(1, T(1000))]))
    assert m.match_up(1, T(1000)) is None


# ---- health / combo / score / grade / status ----

def test_health():
    h = Health()
    assert h.value == CONFIG.JUDGE.START_HEALTH
    h.apply(JudgmentType.PURE)
    assert h.value == CONFIG.JUDGE.START_HEALTH + CONFIG.JUDGE.PURE_HEALTH
    h.apply(JudgmentType.FAR)
    assert h.value == CONFIG.JUDGE.START_HEALTH + CONFIG.JUDGE.PURE_HEALTH + CONFIG.JUDGE.FAR_HEALTH
    for _ in range(100):
        h.apply(JudgmentType.LOST)
        if h.value == 0:
            break
    assert h.value == 0  # 下限 0
    assert apply_health(99, JudgmentType.PURE) == 100  # 上限 100


def test_combo():
    c = Combo()
    c.on_result(JudgmentType.PURE)
    c.on_result(JudgmentType.FAR)
    assert c.current == 2
    c.on_result(JudgmentType.LOST)
    assert c.current == 0
    c.on_result(JudgmentType.PURE)
    assert c.max == 2


def test_score_full_pure():
    # 全 PURE：weight_sum = 2 * total
    assert final_score(2 * 100, 100, False) == 1000


def test_score_not_1000_with_far():
    # 99 PURE + 1 FAR: weight = 2*99 + 1 = 199；raw = 199*1000/(2*100)=995
    assert final_score(199, 100, True) == 995


def test_score_round_half_up():
    # weight=1, total=2 -> 1*1000/4 = 250
    assert final_score(1, 2, True) == 250


def test_grade():
    # 等级按准确率（精确值判定）：S≥98 A≥90 B≥80 C≥60 D<60
    assert grade_for_accuracy(100.0) == Grade.S
    assert grade_for_accuracy(98.0) == Grade.S
    assert grade_for_accuracy(97.9) == Grade.A
    assert grade_for_accuracy(90.0) == Grade.A
    assert grade_for_accuracy(89.9) == Grade.B
    assert grade_for_accuracy(80.0) == Grade.B
    assert grade_for_accuracy(79.9) == Grade.C
    assert grade_for_accuracy(60.0) == Grade.C
    assert grade_for_accuracy(59.9) == Grade.D
    assert grade_for_accuracy(0.0) == Grade.D
    assert compare_grade(Grade.S, Grade.A) > 0
    assert compare_grade(Grade.D, Grade.C) < 0


def test_status():
    # P
    assert status_for(80, 1000, 10, 0, 0, 10, 10) == Status.P
    # F（一个 FAR）
    assert status_for(80, 995, 9, 1, 0, 10, 10) == Status.F
    # C（一个 LOST，血量仍 >0）
    assert status_for(80, 900, 8, 1, 1, 9, 10) == Status.C
    # L
    assert status_for(0, 500, 5, 0, 5, 5, 10) == Status.L
    assert compare_status(Status.P, Status.F) > 0
    assert compare_status(Status.L, Status.C) < 0


def test_accuracy_floor_one_decimal():
    # 公式 = PURE / 已判定 key（含 FAR/LOST）× 100%，向下截取一位小数
    assert compute_accuracy(10, 10) == 100.0      # 全 PURE
    assert compute_accuracy(9, 10) == 90.0        # 一个 LOST/FAR：FAR 不算分
    assert compute_accuracy(0, 10) == 0.0
    # 截取不四舍五入：599/1000 -> 59.9
    assert compute_accuracy(599, 1000) == 59.9
    # 5999/10000 -> 59.9
    assert compute_accuracy(5999, 10000) == 59.9
    assert compute_accuracy(1, 0) == 0.0          # 无判定
