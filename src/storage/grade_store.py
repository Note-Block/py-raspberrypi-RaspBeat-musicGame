"""成绩存储：grade.json 加载、验证、best_score/status/grade 独立比较、last_play 写入。"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Optional, Tuple

from config import CONFIG
from content.models import GameResult
from gameplay.grade import compare_grade
from gameplay.status import compare_status
from .atomic_json import atomic_read_json, atomic_write_json


class GradeStore:
    def __init__(self, path: Optional[Path] = None) -> None:
        self.path = Path(path) if path else CONFIG.PATHS.GRADE_FILE
        self.data: dict = {}

    def load(self) -> None:
        if not self.path.exists():
            self.data = {}
            return
        try:
            data = atomic_read_json(self.path)
            self.data = data if isinstance(data, dict) else {}
        except (json.JSONDecodeError, UnicodeDecodeError, OSError):
            self.data = {}

    def get_best(self, song_id: str) -> Optional[Tuple[int, str, str]]:
        """返回 (best_score, best_status, best_grade)，无记录返回 None。"""
        rec = self.data.get(song_id)
        if not isinstance(rec, dict):
            return None
        return (
            rec.get("best_score", 0),
            rec.get("best_status", "C"),
            rec.get("best_grade", "D"),
        )

    def record(self, result: GameResult) -> dict:
        """写入本次结果，三项最高值独立比较。"""
        song_id = result.song_id
        now = result.completed_at
        rec = self.data.get(song_id)
        if not isinstance(rec, dict):
            rec = {}
            self.data[song_id] = rec

        # best_score
        if result.score > rec.get("best_score", -1):
            rec["best_score"] = result.score
            rec["best_score_time"] = now
        # best_status：P > F > C > L
        cur_status = rec.get("best_status")
        if cur_status is None or compare_status_string(result.status.value, cur_status) > 0:
            rec["best_status"] = result.status.value
            rec["best_status_time"] = now
        # best_grade：S > A > B > C > D
        cur_grade = rec.get("best_grade")
        if cur_grade is None or compare_grade_string(result.grade.value, cur_grade) > 0:
            rec["best_grade"] = result.grade.value
            rec["best_grade_time"] = now

        rec["last_play"] = {
            "time": now,
            "score": result.score,
            "grade": result.grade.value,
            "status": result.status.value,
            "pure": result.pure,
            "far": result.far,
            "lost": result.lost,
            "accuracy": result.accuracy,
            "max_combo": result.max_combo,
        }
        return rec

    def save(self) -> None:
        atomic_write_json(self.path, self.data)


_STATUS_RANK = {"L": 0, "C": 1, "F": 2, "P": 3}
_GRADE_RANK = {"D": 0, "C": 1, "B": 2, "A": 3, "S": 4}


def compare_status_string(a: str, b: str) -> int:
    return _STATUS_RANK.get(a, -1) - _STATUS_RANK.get(b, -1)


def compare_grade_string(a: str, b: str) -> int:
    return _GRADE_RANK.get(a, -1) - _GRADE_RANK.get(b, -1)
