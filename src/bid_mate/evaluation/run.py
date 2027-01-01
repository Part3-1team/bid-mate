"""베이스라인으로 평가 문항을 실행하고 결과를 저장합니다."""

import argparse
import hashlib
import json
import re
import subprocess
from pathlib import Path
from typing import Any

from bid_mate.config import ROOT, display_path, load_config, should_save_results
from bid_mate.evaluation.dataset import load_dataset, prepare_evaluation_rows
from bid_mate.evaluation.oracle import build_oracle_hits
from bid_mate.generation.cost import estimate_cost
from bid_mate.pipeline import answer_question, prepare_index, retrieve_for_evaluation
from bid_mate.retrieval.index import get_index_dir
from bid_mate.run_records import append_record, create_run_file

EVALUATION_CONFIG = ROOT / "configs" / "evaluation.yaml"
# 결과의 mode 값입니다. 검색과 생성을 모두 한 결과에는 mode가 없습니다.
RETRIEVAL_ONLY_MODE = "retrieval_only"
ORACLE_CONTEXT_MODE = "oracle_context"


def load_evaluation_config(path: Path = EVALUATION_CONFIG) -> dict[str, Any]:
    """평가 설정을 읽고 평가셋·결과 경로를 저장소 루트 기준으로 바꿉니다."""
    config = load_config(path)
    evaluation = config.get("evaluation")
    if not evaluation or not evaluation.get("dataset_path"):
        raise ValueError("설정에 evaluation.dataset_path가 없습니다.")
    for name, default in (("dataset_path", None), ("output_dir", "outputs")):
        value = Path(evaluation.get(name) or default)
        evaluation[name] = value if value.is_absolute() else ROOT / value
    return config


def get_retrieval_only(config: dict[str, Any]) -> bool:
    """`evaluation.retrieval_only`를 읽습니다. 없으면 생성까지 하는 기존 평가입니다."""
    value = config["evaluation"].get("retrieval_only", False)
    if not isinstance(value, bool):
        raise TypeError("evaluation.retrieval_only는 true 또는 false여야 합니다.")
    return value


def get_oracle_context(config: dict[str, Any]) -> bool:
    """`evaluation.oracle_context`를 읽습니다. 없으면 검색한 문서로 답합니다."""
    value = config["evaluation"].get("oracle_context", False)
    if not isinstance(value, bool):
        raise TypeError("evaluation.oracle_context는 true 또는 false여야 합니다.")
    return value


def get_code_version() -> str | None:
    """실행한 코드의 커밋입니다. 커밋하지 않은 수정이 있으면 `-dirty`가 붙습니다."""
    command = ["git", "describe", "--always", "--dirty", "--exclude=*"]
    try:
        done = subprocess.run(
            command, cwd=ROOT, capture_output=True, text=True, check=True
        )
    except (OSError, subprocess.CalledProcessError):
        return None  # Git이 없거나 저장소가 아닌 곳에서 실행한 경우입니다.
    return done.stdout.strip() or None


def _resume_fingerprint(
    config: dict[str, Any], dataset_sha256: str, mode: str | None
) -> str:
    """재개에 필요한 데이터·인덱스·검색·생성 설정의 식별값을 만듭니다."""
    identity = {
        "version": 1,
        "dataset_sha256": dataset_sha256,
        "mode": mode,
        # Oracle은 검색과 인덱스를 사용하지 않습니다.
        "index": None if mode == ORACLE_CONTEXT_MODE else get_index_dir(config).name,
        "selected_files": sorted(config["data"].get("selected_files") or []),
        "settings": {
            name: config[name]
            for name in ("chunking", "embedding", "retrieval", "generation")
        },
        "strip_markup": config["evaluation"].get("strip_markup", False),
    }
    encoded = json.dumps(identity, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _validate_resume(
    completed: dict[str, dict[str, Any]],
    rows: list[dict[str, Any]],
    dataset_sha256: str,
    fingerprint: str,
) -> None:
    """완료된 모든 문항이 현재 데이터와 실험 조건을 따르는지 확인합니다."""
    items = {item["question_id"]: item for item in rows}
    for question_id, result in completed.items():
        if (
            question_id not in items
            or result.get("question") != items[question_id]["question"]
        ):
            raise ValueError(
                f"--resume 결과의 문항 ID 또는 질문이 현재 평가셋과 다릅니다: {question_id}"
            )
        if (result.get("dataset") or {}).get("sha256") != dataset_sha256:
            raise ValueError(
                f"--resume 결과의 평가셋 해시가 없거나 다릅니다: {question_id}"
            )
        if result.get("resume_fingerprint") != fingerprint:
            raise ValueError(
                f"--resume 결과의 데이터·인덱스·실험 설정 식별값이 없거나 다릅니다: {question_id}. 기존 결과를 재사용하지 말고 새로 실행하세요."
            )


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="베이스라인 평가를 실행합니다.")
    parser.add_argument(
        "--resume", type=Path, help="완료 문항을 재사용할 기존 평가 결과"
    )
    parser.add_argument("--config", type=Path, help="평가 설정 대신 쓸 설정 파일")
    parser.add_argument("--dataset", type=Path, help="설정 대신 쓸 평가셋 JSONL 파일")
    args = parser.parse_args(argv)
    previous_results = load_dataset(args.resume) if args.resume else []
    completed = {}
    for result in previous_results:
        if result["status"] == "completed":
            question_id = result["question_id"]
            if question_id in completed:
                raise ValueError(
                    f"--resume 결과에 중복된 완료 문항이 있습니다: {question_id}"
                )
            completed[question_id] = result
    config = (
        load_evaluation_config(args.config) if args.config else load_evaluation_config()
    )
    save_results = should_save_results(config)
    retrieval_only = get_retrieval_only(config)
    if retrieval_only and not save_results:
        # 검색 단독 평가는 저장한 검색 청크로 채점하므로 결과 저장이 필요합니다.
        raise ValueError(
            "evaluation.retrieval_only는 logging.save_results: true와 함께 써야 합니다."
        )
    oracle_context = get_oracle_context(config)
    if retrieval_only and oracle_context:
        raise ValueError(
            "evaluation.retrieval_only와 evaluation.oracle_context는 "
            "함께 켤 수 없습니다."
        )
    if retrieval_only:
        mode = RETRIEVAL_ONLY_MODE
    elif oracle_context:
        mode = ORACLE_CONTEXT_MODE
    else:
        mode = None
    mixed = {result.get("mode") for result in completed.values()} - {mode}
    if mixed:
        raise ValueError(
            "--resume 결과와 평가 방식(검색 단독/정답 근거/생성)이 다릅니다. "
            "같은 방식의 결과만 이어서 실행할 수 있습니다."
        )
    evaluation = config["evaluation"]
    dataset_path = args.dataset or evaluation["dataset_path"]
    if not dataset_path.is_file():
        raise FileNotFoundError(
            f"평가셋을 찾을 수 없습니다: {display_path(dataset_path)}"
        )

    rows = prepare_evaluation_rows(load_dataset(dataset_path))
    """평가셋 원본 함수 사용 가능하도록 내용 변경"""
    dataset_sha256 = hashlib.sha256(dataset_path.read_bytes()).hexdigest()
    fingerprint = None
    if save_results or completed:
        fingerprint = _resume_fingerprint(config, dataset_sha256, mode)
    if completed:
        _validate_resume(completed, rows, dataset_sha256, fingerprint)
    print("설정 파일:", config["config_file"])
    print("평가셋:", display_path(dataset_path))
    if retrieval_only:
        print("평가 방식: 검색 단독 (답변 생성 없음)")
    oracle_hits = {}
    if oracle_context:
        print("평가 방식: 정답 근거로 생성 (검색 없음)")
        # 근거가 빠진 문항은 API를 호출하기 전에 오류로 알립니다.
        oracle_hits = {row["question_id"]: build_oracle_hits(row) for row in rows}
    # 정답 근거 평가는 검색하지 않으므로 인덱스가 필요 없습니다.
    store = None if oracle_context else prepare_index(config)
    run_path = (
        create_run_file(evaluation["output_dir"] / "runs") if save_results else None
    )
    code_version = get_code_version() if run_path else None
    # 정답 근거 평가는 인덱스를 쓰지 않아 None입니다.
    index_dir = getattr(store, "index_dir", None)
    if run_path:
        print("결과 저장:", display_path(run_path))

    for item in rows:
        question_id = item["question_id"]
        question = item["question"]

        if question_id in completed:
            if run_path:
                append_record(run_path, completed[question_id])
            continue

        try:
            previous = re.search(r"\(([^)]+)\)", item["turn"])
            history = None
            if previous:
                prior_id = previous.group(1)
                prior = completed.get(prior_id)
                if prior is None:
                    raise ValueError(f"이전 대화 결과가 없습니다: {prior_id}")
                # 검색 단독 결과에는 답변이 없습니다. 검색 질문은 앞 질문만 씁니다.
                history = (prior["question"], prior["response"] or "")
            if retrieval_only:
                answer = retrieve_for_evaluation(
                    question, store, config, history=history
                )
            else:
                answer = answer_question(
                    question,
                    store,
                    config,
                    history=history,
                    # 정답 근거 평가일 때만 근거를 넘깁니다. 아니면 평소처럼 검색합니다.
                    **({"hits": oracle_hits[question_id]} if oracle_context else {}),
                    include_details=save_results,
                    record=False,
                )
        except Exception as error:
            if run_path:
                append_record(
                    run_path,
                    {
                        "question_id": question_id,
                        "question": question,
                        "status": "failed",
                        "error_type": type(error).__name__,
                    },
                )
            raise

        result = {
            "question_id": question_id,
            "question": question,
            "reference": item["answer"],
            "response": None if retrieval_only else answer["answer"],
            "sources": answer["sources"],
            "status": "completed",
        }
        if mode:
            result["mode"] = mode

        if save_results:
            if retrieval_only:
                timing = {
                    "latency": answer["retrieval_seconds"],
                    "retrieval_seconds": answer["retrieval_seconds"],
                }
            else:
                timing = {
                    "latency": answer["latency"],
                    "generation_seconds": answer["seconds"],
                    "usage": answer["usage"],
                    "cost_usd": estimate_cost(answer["usage"], config["generation"]),
                }
            result.update(
                {
                    "contexts": answer["contexts"],
                    "ranked_sources": answer["ranked_sources"],
                    **timing,
                    # 채점 조건이 같은 결과끼리 비교할 수 있도록 함께 남깁니다.
                    "evaluation_settings": {
                        "retrieval_only": retrieval_only,
                        "strip_markup": evaluation.get("strip_markup", False),
                    },
                    "parsed_dbs": [
                        Path(path).name
                        for path in config["data"].get("parsed_dbs") or []
                    ],
                    "settings": {
                        name: config[name]
                        for name in ("chunking", "embedding", "retrieval", "generation")
                    },
                    "selected_files": config["data"].get("selected_files") or [],
                    "config_file": config["config_file"],
                    "dataset": {"name": dataset_path.name, "sha256": dataset_sha256},
                    "index": index_dir.name if index_dir else None,
                    "code_version": code_version,
                    "resume_fingerprint": fingerprint,
                }
            )

            for name in ("rewrite", "citations", "refused", "missing"):
                if name in answer:
                    result[name] = answer[name]

        completed[question_id] = result
        if run_path:
            append_record(run_path, result)

        print(f"\n[{question_id}] {question}")
        if not retrieval_only:
            print("모범 답안:", item["answer"])
            print("생성 답변:", answer["answer"])
        print("검색된 출처:", *answer["sources"], sep="\n")

    if not save_results:
        print("\n실행 결과를 저장하지 않았습니다.")
        return

    print("\n결과 저장:", display_path(run_path))


if __name__ == "__main__":
    main()
