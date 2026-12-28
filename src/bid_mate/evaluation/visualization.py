"""저장된 평가 결과를 표와 그래프로 표시합니다."""

import json
import math
from pathlib import Path
from typing import Any

import matplotlib.pyplot as plt
import pandas as pd
import seaborn as sns
from matplotlib import font_manager

from bid_mate.evaluation.score import group_by_subset, summarize_abstention

METRICS = (
    "source_recall",
    "mrr",
    "evidence_recall",
    "evidence_hit",
    "evidence_mrr",
    "key_field_match",
    "key_field_recall",
    "factual_correctness",
    "faithfulness",
)


def configure_korean_font() -> str | None:
    """설치된 한글 글꼴을 선택합니다. 설치된 글꼴이 없으면 None을 반환합니다."""
    available = {font.name for font in font_manager.fontManager.ttflist}
    for font in (
        "AppleGothic",
        "Apple SD Gothic Neo",
        "Malgun Gothic",
        "NanumGothic",
        "Noto Sans CJK KR",
        "Noto Sans KR",
    ):
        if font in available:
            plt.rcParams["font.family"] = font
            plt.rcParams["axes.unicode_minus"] = False
            return font
    plt.rcParams["axes.unicode_minus"] = False
    return None


def results_frame(rows: list[dict[str, Any]]) -> pd.DataFrame:
    """누락된 지표를 결측값으로 유지한 평가 결과 표를 만듭니다."""
    if not rows:
        raise ValueError("평가할 실행 결과가 없습니다.")
    frame = pd.DataFrame(rows)
    for name in (*METRICS, "latency", "input_tokens", "output_tokens"):
        if name not in frame:
            frame[name] = None
        frame[name] = pd.to_numeric(frame[name], errors="coerce")
    return frame


def make_report(frame: pd.DataFrame) -> pd.DataFrame:
    """지표 평균과 실제 채점된 문항 수를 반환합니다."""
    return pd.DataFrame(
        {
            "지표": METRICS,
            "평균": [frame[name].mean() for name in METRICS],
            "채점 문항 수": [frame[name].count() for name in METRICS],
        }
    )


def make_subset_report(frame: pd.DataFrame) -> pd.DataFrame:
    """평가셋 묶음(subset)별과 전체의 지표 평균·채점 문항 수를 나란히 반환합니다.

    열 이름의 문항 수는 묶음에 속한 전체 문항 수이고, 채점 문항 수는 지표마다 다릅니다.
    subset이 없는 평가셋은 전체 열만 나옵니다.
    """
    groups = group_by_subset(frame.to_dict("records"))
    return pd.concat(
        {
            f"{name} ({len(rows)}문항)": make_report(
                pd.DataFrame(rows, columns=frame.columns)
            ).set_index("지표")
            for name, rows in groups.items()
        },
        axis=1,
    )


def subset_abstention_summary(rows: list[dict[str, Any]]) -> dict[str, dict]:
    """답변·거절 집계를 평가셋 묶음(subset)별과 전체로 반환합니다."""
    return {
        name: summarize_abstention(group)
        for name, group in group_by_subset(rows).items()
    }


def _replace_nan(value: Any) -> Any:
    """중첩된 결과의 NaN을 JSON의 null로 보존합니다."""
    if isinstance(value, float) and math.isnan(value):
        return None
    if isinstance(value, dict):
        return {key: _replace_nan(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_replace_nan(item) for item in value]
    return value


def save_scores(rows: list[dict[str, Any]], path: Path) -> None:
    """문항별 결과를 JSONL로 기록하며 기존 파일을 덮어쓰지 않습니다."""
    lines = [
        json.dumps(_replace_nan(row), ensure_ascii=False, allow_nan=False) + "\n"
        for row in rows
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as file:
        file.writelines(lines)


def abstention_summary(rows: list[dict[str, Any]]) -> dict:
    """최신 공통 채점 모듈의 답변·거절 집계를 사용합니다."""
    return summarize_abstention(rows)


def plot_summary(frame: pd.DataFrame) -> None:
    """전체 평균과 문항별 점수를 표시합니다."""
    report = make_report(frame).dropna(subset=["평균"])
    if not report.empty:
        _fig, ax = plt.subplots(figsize=(10, 5))
        sns.barplot(data=report, x="평균", y="지표", ax=ax)
        ax.set_xlim(0, 1)
        ax.set_title("평가 지표 평균")
        plt.tight_layout()
        plt.show()
    else:
        print("채점된 지표가 없습니다.")
    scores = frame.set_index("question_id")[list(METRICS)].dropna(axis=1, how="all")
    if scores.empty:
        print("문항별로 표시할 점수가 없습니다.")
        return
    plt.figure(figsize=(12, max(4, len(scores) * 0.35)))
    sns.heatmap(scores, annot=True, fmt=".2f", vmin=0, vmax=1, cmap="RdYlGn")
    plt.title("문항별 평가 결과")
    plt.tight_layout()
    plt.show()


def plot_subset_summary(frame: pd.DataFrame) -> None:
    """평가셋 묶음(subset)별과 전체의 지표 평균을 나란히 표시합니다.

    범례의 문항 수는 묶음에 속한 전체 문항 수입니다.
    채점된 문항이 없는 묶음은 막대를 그리지 않습니다.
    """
    if len(group_by_subset(frame.to_dict("records"))) == 1:
        print("subset이 있는 문항이 없어 묶음별 그래프를 생략합니다.")
        return
    means = make_subset_report(frame).xs("평균", axis=1, level=1).dropna(how="all")
    if means.empty:
        print("묶음별로 채점된 지표가 없습니다.")
        return
    # barh는 아래부터 그리므로 뒤집어 성적표와 같은 순서로 보이게 합니다.
    ax = means.plot.barh(figsize=(10, max(4, len(means) * 0.8)), width=0.8)
    ax.invert_yaxis()
    ax.set_xlim(0, 1)
    ax.set_xlabel("평균")
    ax.set_ylabel("지표")
    ax.set_title("묶음별 평가 지표 평균")
    ax.legend(title="묶음", loc="upper left", bbox_to_anchor=(1.01, 1))
    plt.tight_layout()
    plt.show()


def plot_types_and_latency(frame: pd.DataFrame) -> None:
    """질문 유형별 지표와 응답 시간 분포를 표시합니다."""
    types = frame[frame["question_type"].fillna("") != ""]
    if not types.empty:
        scores = (
            types.groupby("question_type")[list(METRICS)]
            .mean()
            .dropna(axis=1, how="all")
        )
        if not scores.empty:
            plt.figure(figsize=(12, 5))
            sns.heatmap(scores, annot=True, fmt=".2f", vmin=0, vmax=1, cmap="RdYlGn")
            plt.tight_layout()
            plt.show()
    else:
        print("질문 유형 정보가 없습니다.")
    latency = frame["latency"].dropna()
    if latency.empty:
        print("응답 시간 정보가 없습니다.")
    else:
        plt.figure(figsize=(8, 4))
        sns.histplot(latency, bins=15)
        plt.xlabel("응답 시간(초)")
        plt.tight_layout()
        plt.show()


def plot_diagnostics(frame: pd.DataFrame) -> None:
    """검색·답변 관계, 답변·거절, 다중 턴을 비교합니다."""
    for metric in ("factual_correctness", "faithfulness"):
        paired = frame[["source_recall", metric]].dropna()
        if paired.empty:
            print(f"검색 점수와 {metric}을 함께 평가한 문항이 없습니다.")
            continue
        plt.figure(figsize=(6, 5))
        sns.scatterplot(data=paired, x="source_recall", y=metric)
        plt.title(f"검색과 {metric} (n={len(paired)})")
        plt.tight_layout()
        plt.show()

    completed = frame[frame["status"] == "completed"]
    behavior = completed.dropna(subset=["expected_behavior", "actual_behavior"])
    if behavior.empty:
        print("답변·거절을 비교할 문항이 없습니다.")
    else:
        matrix = pd.crosstab(behavior["expected_behavior"], behavior["actual_behavior"])
        matrix = matrix.reindex(
            index=["답변", "거절"],
            columns=["답변", "부분 답변", "거절"],
            fill_value=0,
        )
        plt.figure(figsize=(6, 5))
        sns.heatmap(matrix, annot=True, fmt="d", cmap="Blues")
        plt.xlabel("실제 행동")
        plt.ylabel("기대 행동")
        plt.tight_layout()
        plt.show()

    followup = completed[completed["turn"].fillna("").str.contains("다중 턴")]
    prior_ids = followup["turn"].str.extract(r"\(([^)]+)\)")[0]
    paired = followup[prior_ids.isin(completed["question_id"])]
    first = completed[completed["question_id"].isin(prior_ids.dropna())]
    if first.empty or paired.empty:
        print("비교할 다중 턴 질문 쌍이 없습니다.")
        return
    comparison = pd.DataFrame(
        {
            "첫 질문": first[list(METRICS)].mean(),
            "후속 질문": paired[list(METRICS)].mean(),
        }
    ).dropna(how="all")
    if comparison.empty:
        print("채점된 다중 턴 지표가 없습니다.")
        return
    comparison.plot.bar(figsize=(10, 5), ylim=(0, 1))
    plt.ylabel("평균 점수")
    plt.tight_layout()
    plt.show()
