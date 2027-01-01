"""두 평가 결과를 같은 문항끼리 비교해 실험 채택 판단에 쓸 표를 만듭니다.

실험 계획서(Retrieval·Generation V3) 4.3절 채택 기준을 계산합니다.
- 좋아진 문항이 나빠진 문항보다 `MIN_NET_GAIN`개 이상 많은지
- 어느 질문 유형에서든 `MAX_WORSE_PER_TYPE`문항 이상 나빠졌는지
기준을 넘는지만 표시하고, 채택 여부는 정성 분석과 함께 사람이 정합니다.
"""

import argparse
import math
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import pandas as pd

from bid_mate.evaluation.dataset import load_dataset, prepare_evaluation_rows
from bid_mate.evaluation.results import evaluate_records
from bid_mate.evaluation.run import load_evaluation_config
from bid_mate.evaluation.score import (
    ALL_SUBSETS,
    get_strip_markup,
    group_by_subset,
    parse_evidence_quotes,
    parse_source_files,
)

# Retrieval 주 지표·보조 지표. Generation 비교에는 key_field_recall 등을 넘깁니다.
DEFAULT_METRICS = ("evidence_recall", "evidence_mrr", "source_recall", "mrr")
MIN_NET_GAIN = 3
MAX_WORSE_PER_TYPE = 2

# 청킹 실험 노트북(02_chunking_experiment.ipynb)의 SCOPE_BY_TYPE과 같은 기준입니다.
# 정답 문서 목록이 있으면 단일·다중 문서는 문서 수로 정합니다(question_scope).
SCOPE_BY_TYPE = {
    "사실 추출형": "단일 문서",
    "조건 확인형": "단일 문서",
    "목록 추출형": "단일 문서",
    "정보 종합형": "단일 문서",
    "요약형": "단일 문서",
    "조건 검색형": "다중 문서",
    "비교·종합형": "다중 문서",
    "다중 턴형": "대화 맥락",
    "답변 불가형": "답변 가능 여부",
}
SINGLE_SCOPE, MULTI_SCOPE = "단일 문서", "다중 문서"
UNKNOWN_SCOPE = "미분류"

IMPROVED = "좋아짐"
WORSENED = "나빠짐"
SAME = "같음"
UNSCORED = "채점 안 됨"

# 결과마다 같아야 공정한 비교가 되는 값입니다.
CHECKED_FIELDS = ("mode", "evaluation_settings", "config_file", "parsed_dbs")
SETTING_SECTIONS = ("chunking", "embedding", "retrieval", "generation")

# 출력할 제목과 내용(표 또는 여러 줄)입니다.
Section = tuple[str, pd.DataFrame | list[str]]


def question_scope(question_type: Any, source_files: Any = None) -> str:
    """질문 범위(단일 문서·다중 문서·대화 맥락)를 정합니다.

    단일·다중 문서는 정답 문서 수로 나눕니다. 추가 문항의 비교·종합형처럼 유형은
    다중 문서인데 정답 문서가 1개인 문항이 있기 때문입니다. 정답 문서를 모르면
    질문 유형으로 정합니다.
    """
    scope = SCOPE_BY_TYPE.get(str(question_type or "").strip(), UNKNOWN_SCOPE)
    names = set(parse_source_files(source_files)) if source_files else set()
    if scope in (SINGLE_SCOPE, MULTI_SCOPE) and names:
        return MULTI_SCOPE if len(names) > 1 else SINGLE_SCOPE
    return scope


def is_follow_up(row: dict[str, Any]) -> bool:
    """다중 턴의 두 번째 이후 질문인지 확인합니다."""
    return str(row.get("turn") or "").startswith("다중 턴")


def _value(row: dict[str, Any], metric: str) -> float | None:
    """지표 값을 숫자로 읽습니다. 채점하지 않은 값(None·NaN)은 None입니다."""
    value = row.get(metric)
    if value is None:
        return None
    value = float(value)  # evidence_hit처럼 True/False인 지표는 1.0/0.0이 됩니다.
    return None if math.isnan(value) else value


def _change(base: float | None, new: float | None) -> str:
    if base is None or new is None:
        return UNSCORED
    if math.isclose(base, new, abs_tol=1e-9):
        return SAME
    return IMPROVED if new > base else WORSENED


def found_evidence(row: dict[str, Any]) -> int | None:
    """찾은 정답 근거 문장 수입니다. 근거 Recall × 근거 수로 계산합니다."""
    recall = _value(row, "evidence_recall")
    total = row.get("evidence_total")
    if recall is None or not total:
        return None
    return round(recall * total)


def compare_runs(
    base_rows: list[dict[str, Any]],
    new_rows: list[dict[str, Any]],
    metrics: tuple[str, ...] = DEFAULT_METRICS,
    *,
    exclude_follow_ups: bool = False,
) -> list[dict[str, Any]]:
    """채점된 두 결과를 question_id로 맞춰 문항별 변화를 반환합니다.

    두 결과에 모두 있는 문항만 비교합니다. 문항 집합 차이는 `check_comparable`로
    확인합니다. `exclude_follow_ups`가 True이면 다중 턴 후속 질문을 뺍니다
    (청킹 실험 보고서처럼 37문항으로 볼 때).
    """
    base_by_id = _index_rows(base_rows, "기준")
    new_by_id = _index_rows(new_rows, "비교")
    compared = []
    for question_id, base in base_by_id.items():
        new = new_by_id.get(question_id)
        if new is None or (exclude_follow_ups and is_follow_up(base)):
            continue
        row = {
            "question_id": question_id,
            "question_type": base.get("question_type", ""),
            "scope": question_scope(
                base.get("question_type"), base.get("source_files")
            ),
            "subset": base.get("subset"),
            "follow_up": is_follow_up(base),
            "found_base": found_evidence(base),
            "found_new": found_evidence(new),
        }
        for metric in metrics:
            before, after = _value(base, metric), _value(new, metric)
            row[f"{metric}_base"] = before
            row[f"{metric}_new"] = after
            row[f"{metric}_change"] = _change(before, after)
        compared.append(row)
    return compared


def _index_rows(rows: list[dict[str, Any]], label: str) -> dict[str, dict[str, Any]]:
    indexed: dict[str, dict[str, Any]] = {}
    for row in rows:
        question_id = row["question_id"]
        if question_id in indexed:
            raise ValueError(
                f"{label} 결과에 중복된 question_id가 있습니다: {question_id}"
            )
        indexed[question_id] = row
    return indexed


def summarize_comparison(
    compared: list[dict[str, Any]], metrics: tuple[str, ...] = DEFAULT_METRICS
) -> pd.DataFrame:
    """지표마다 좋아짐·나빠짐 문항 수와 채택 기준을 넘는지 정리합니다."""
    rows = []
    for metric in metrics:
        changes = [row[f"{metric}_change"] for row in compared]
        improved, worsened = changes.count(IMPROVED), changes.count(WORSENED)
        worse_by_type: dict[str, int] = {}
        for row in compared:
            if row[f"{metric}_change"] == WORSENED:
                name = row["question_type"] or UNKNOWN_SCOPE
                worse_by_type[name] = worse_by_type.get(name, 0) + 1
        flagged = sorted(
            name for name, count in worse_by_type.items() if count >= MAX_WORSE_PER_TYPE
        )
        net = improved - worsened
        rows.append(
            {
                "지표": metric,
                IMPROVED: improved,
                WORSENED: worsened,
                SAME: changes.count(SAME),
                UNSCORED: changes.count(UNSCORED),
                "차이": net,
                f"차이 {MIN_NET_GAIN} 이상": net >= MIN_NET_GAIN,
                f"{MAX_WORSE_PER_TYPE}문항 이상 나빠진 유형": ", ".join(flagged)
                or "없음",
            }
        )
    return pd.DataFrame(rows).set_index("지표")


def found_evidence_total(compared: list[dict[str, Any]]) -> dict[str, int]:
    """찾은 정답 근거 문장 수의 합계입니다. 근거가 많은 문항의 영향을 함께 봅니다."""
    pairs = [
        (row["found_base"], row["found_new"])
        for row in compared
        if row["found_base"] is not None and row["found_new"] is not None
    ]
    return {
        "기준": sum(base for base, _ in pairs),
        "비교": sum(new for _, new in pairs),
        "문항 수": len(pairs),
    }


def summarize_by_group(
    rows: list[dict[str, Any]],
    metrics: tuple[str, ...] = DEFAULT_METRICS,
    *,
    exclude_follow_ups: bool = False,
) -> pd.DataFrame:
    """전체·묶음(subset)별·범위별·유형별 지표 평균과 채점 문항 수를 반환합니다."""
    selected = [
        {
            **{metric: _value(row, metric) for metric in metrics},
            "scope": question_scope(row.get("question_type"), row.get("source_files")),
            "subset": row.get("subset"),
            "question_type": row.get("question_type") or UNKNOWN_SCOPE,
        }
        for row in rows
        if not (exclude_follow_ups and is_follow_up(row))
    ]
    frame = pd.DataFrame(
        selected, columns=[*metrics, "scope", "question_type", "subset"]
    )
    frame[list(metrics)] = frame[list(metrics)].astype(float)
    groups = [("전체", "전체", frame)]
    # 평가셋에 subset이 없으면 묶음 줄은 생기지 않습니다.
    groups += [("묶음", name, group) for name, group in frame.groupby("subset")]
    groups += [("범위", name, group) for name, group in frame.groupby("scope")]
    groups += [("유형", name, group) for name, group in frame.groupby("question_type")]
    table = []
    for kind, name, group in groups:
        row = {"구분": kind, "이름": name, "문항": len(group)}
        for metric in metrics:
            row[metric] = group[metric].mean()
            row[f"{metric} 채점 수"] = int(group[metric].count())
        table.append(row)
    return pd.DataFrame(table).set_index(["구분", "이름"])


def check_comparable(
    base_results: list[dict[str, Any]], new_results: list[dict[str, Any]]
) -> tuple[list[str], list[str]]:
    """두 결과를 공정하게 비교할 수 있는지 확인합니다.

    (경고 목록, 바뀐 설정 목록)을 반환합니다. 경고는 문항 집합·평가셋·채점 조건이
    다를 때 나오고, 바뀐 설정은 실험에서 일부러 바꾼 값을 확인하는 용도입니다.
    """
    warnings = []
    base_ids = {row["question_id"] for row in base_results}
    new_ids = {row["question_id"] for row in new_results}
    if base_ids != new_ids:
        warnings.append(
            "문항 집합이 다릅니다: "
            f"기준에만 {len(base_ids - new_ids)}개, 비교에만 {len(new_ids - base_ids)}개. "
            "두 결과에 모두 있는 문항만 비교합니다."
        )
    failed = [
        row["question_id"]
        for row in (*base_results, *new_results)
        if row.get("status") != "completed"
    ]
    if failed:
        warnings.append(f"완료되지 않은 문항이 있습니다: {len(failed)}개")

    base_info, new_info = _run_info(base_results), _run_info(new_results)
    if base_info["dataset"] != new_info["dataset"]:
        warnings.append("평가셋(파일 해시)이 다릅니다.")
    evaluation_before = base_info.get("evaluation_settings") or {}
    evaluation_after = new_info.get("evaluation_settings") or {}
    if evaluation_before.get("strip_markup", False) != evaluation_after.get(
        "strip_markup", False
    ):
        warnings.append(
            "채점 설정 strip_markup이 다릅니다. 근거 지표를 비교할 수 없습니다."
        )
    if base_info.get("mode") != new_info.get("mode"):
        warnings.append(
            "평가 방식(검색 단독/생성)이 다릅니다. 답변 지표는 비교되지 않습니다."
        )

    changed = []
    for field in ("config_file", "parsed_dbs", "selected_files"):
        if base_info.get(field) != new_info.get(field):
            changed.append(f"{field}: {base_info.get(field)} → {new_info.get(field)}")
    for field in ("index", "code_version"):
        # 이 값을 남기기 전에 만든 결과에는 없으므로, 둘 다 있을 때만 비교합니다.
        before, after = base_info[field], new_info[field]
        if before and after and before != after:
            changed.append(f"{field}: {before} → {after}")
    for section in SETTING_SECTIONS:
        before = (base_info.get("settings") or {}).get(section) or {}
        after = (new_info.get("settings") or {}).get(section) or {}
        for key in sorted(set(before) | set(after)):
            if before.get(key) != after.get(key):
                changed.append(f"{section}.{key}: {before.get(key)} → {after.get(key)}")
    return warnings, changed


def _run_info(results: list[dict[str, Any]]) -> dict[str, Any]:
    """결과 파일 첫 완료 문항에서 실행 조건을 읽습니다. 한 실행은 조건이 같습니다."""
    first = next((row for row in results if row.get("status") == "completed"), {})
    return {
        "dataset": (first.get("dataset") or {}).get("sha256"),
        "settings": first.get("settings"),
        "selected_files": first.get("selected_files"),
        "index": first.get("index"),
        "code_version": first.get("code_version"),
        **{field: first.get(field) for field in CHECKED_FIELDS},
    }


def describe_run(path: Path, results: list[dict[str, Any]]) -> dict[str, str]:
    """실험 기록표에 옮겨 적을 실행 정보입니다. 기록이 없는 값은 `-`로 둡니다."""
    completed = [row for row in results if row.get("status") == "completed"]
    first = completed[0] if completed else {}
    dataset = first.get("dataset") or {}
    seconds = pd.Series([row.get("latency") for row in completed], dtype=float)
    generation = pd.Series(
        [row.get("generation_seconds") for row in completed], dtype=float
    )
    usages = [row.get("usage") or {} for row in completed]
    # 답변 비용에 질문 재작성(R5) 비용을 더합니다.
    costs = [
        cost
        for row in completed
        for cost in (row.get("cost_usd"), (row.get("rewrite") or {}).get("cost_usd"))
        if cost is not None
    ]
    return {
        # 파일 이름은 날짜마다 run_01부터라 날짜 폴더를 함께 적습니다.
        "결과 파일": f"{path.parent.name}/{path.name}",
        "설정 파일": Path(first.get("config_file") or "-").name,
        "평가셋": f"{dataset.get('name', '-')} ({(dataset.get('sha256') or '-')[:8]})",
        "인덱스": first.get("index") or "-",
        "코드 버전": first.get("code_version") or "-",
        "완료 문항": str(len(completed)),
        "질문당 시간(중앙값)": f"{seconds.median():.2f}초" if seconds.count() else "-",
        "질문당 시간(평균 / 최대)": (
            f"{seconds.mean():.2f}초 / {seconds.max():.2f}초"
            if seconds.count()
            else "-"
        ),
        "답변 생성 시간(평균)": (
            f"{generation.mean():.2f}초" if generation.count() else "-"
        ),
        # 로컬 모델은 입력과 답변의 합이 한도(8,192)에 닿으면 답변이 잘립니다.
        "답변 토큰(최대)": _max_tokens(usages, "output_tokens"),
        "입력+답변 토큰(최대)": _max_tokens(usages, "total_tokens"),
        "LLM 비용 합계": f"${sum(costs):.4f}" if costs else "-",
    }


def _max_tokens(usages: list[dict[str, Any]], name: str) -> str:
    counts = [usage[name] for usage in usages if usage.get(name) is not None]
    return f"{max(counts):,}" if counts else "-"


def score_results(
    dataset: list[dict[str, Any]],
    results: list[dict[str, Any]],
    *,
    strip_markup: bool = False,
) -> list[dict[str, Any]]:
    """결과를 공식 채점 코드로 채점하고, 문항별 정답 근거 수를 붙입니다."""
    evidence_total = {
        item["question_id"]: len(parse_evidence_quotes(item, strip_markup))
        for item in dataset
    }
    return [
        {**row, "evidence_total": evidence_total.get(row["question_id"], 0)}
        for row in evaluate_records(dataset, results, strip_markup=strip_markup)
    ]


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="두 평가 결과를 문항별로 비교합니다.")
    parser.add_argument("base", type=Path, help="기준 결과 JSONL")
    parser.add_argument("new", type=Path, help="비교 결과 JSONL")
    parser.add_argument("--config", type=Path, help="평가셋 경로를 읽을 설정 파일")
    parser.add_argument("--dataset", type=Path, help="설정 대신 쓸 평가셋 JSONL")
    parser.add_argument(
        "--metrics", nargs="+", default=list(DEFAULT_METRICS), help="비교할 지표"
    )
    parser.add_argument(
        "--exclude-follow-ups",
        action="store_true",
        help="다중 턴 후속 질문을 빼고 비교합니다 (청킹 보고서의 37문항 기준)",
    )
    parser.add_argument(
        "--output", type=Path, help="비교 결과를 저장할 Markdown 파일 (예: 비교.md)"
    )
    args = parser.parse_args(argv)
    if args.output and args.output.exists():
        parser.error(f"이미 있는 파일입니다. 다른 이름을 쓰세요: {args.output}")
    metrics = tuple(args.metrics)

    config = (
        load_evaluation_config(args.config) if args.config else load_evaluation_config()
    )
    dataset_path = args.dataset or config["evaluation"]["dataset_path"]
    strip_markup = get_strip_markup(config)
    dataset = prepare_evaluation_rows(load_dataset(dataset_path))
    base_results, new_results = load_dataset(args.base), load_dataset(args.new)

    warnings, changed = check_comparable(base_results, new_results)
    base_rows = score_results(dataset, base_results, strip_markup=strip_markup)
    new_rows = score_results(dataset, new_results, strip_markup=strip_markup)
    compared = compare_runs(
        base_rows, new_rows, metrics, exclude_follow_ups=args.exclude_follow_ups
    )

    runs = pd.DataFrame(
        {
            "기준": describe_run(args.base, base_results),
            "비교": describe_run(args.new, new_results),
        }
    ).rename_axis("항목")
    sections: list[Section] = [
        ("실행 정보", runs),
        ("바뀐 설정", changed or ["없음"]),
        ("채택 기준 (문항별 비교)", summarize_comparison(compared, metrics)),
    ]
    if warnings:
        sections.insert(0, ("경고", [f"[경고] {warning}" for warning in warnings]))
    # 기존 문항과 추가 문항의 결과가 서로 반대인지 볼 수 있도록 나눠서도 셉니다.
    sections += [
        (f"채택 기준: {name} ({len(group)}문항)", summarize_comparison(group, metrics))
        for name, group in group_by_subset(compared).items()
        if name != ALL_SUBSETS
    ]
    sections.append(("찾은 근거 문장 수", [str(found_evidence_total(compared))]))
    for label, rows in (("기준", base_rows), ("비교", new_rows)):
        table = summarize_by_group(
            rows, metrics, exclude_follow_ups=args.exclude_follow_ups
        )
        sections.append((f"{label} 지표 (전체·범위별·유형별)", table.round(3)))
    sections.append(_changed_questions(compared, metrics))

    with pd.option_context("display.width", 200, "display.max_columns", None):
        for title, body in sections:
            print(f"\n## {title}")
            print(
                body.to_string() if isinstance(body, pd.DataFrame) else "\n".join(body)
            )
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(to_markdown(sections), encoding="utf-8")
        print("\n비교 결과 저장:", args.output)


def _changed_questions(
    compared: list[dict[str, Any]], metrics: tuple[str, ...]
) -> Section:
    rows = [
        row
        for row in compared
        if any(row[f"{metric}_change"] in (IMPROVED, WORSENED) for metric in metrics)
    ]
    title = f"달라진 문항 ({len(rows)}개)"
    if not rows:
        return title, ["없음"]
    columns = ["question_id", "question_type", "scope"] + [
        f"{metric}_{part}" for metric in metrics for part in ("base", "new")
    ]
    return title, pd.DataFrame(rows)[columns].round(3).set_index("question_id")


def to_markdown(sections: Iterable[Section]) -> str:
    """비교 결과를 노션에 붙여 넣을 수 있는 Markdown으로 바꿉니다. 원문은 없습니다."""
    lines = ["# 실험 비교 결과"]
    for title, body in sections:
        lines += ["", f"## {title}", ""]
        if not isinstance(body, pd.DataFrame):
            lines += [f"- {line}" for line in body]
            continue
        table = body.reset_index()
        rows = [list(table.columns), ["---"] * len(table.columns), *table.to_numpy()]
        lines += ["| " + " | ".join(map(_cell, row)) + " |" for row in rows]
    return "\n".join(lines) + "\n"


def _cell(value: Any) -> str:
    if isinstance(value, bool):
        return "예" if value else "아니요"
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return "-"
    return str(value).replace("|", "\\|")


if __name__ == "__main__":
    main()
