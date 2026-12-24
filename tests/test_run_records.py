"""실행 기록 파일의 분리와 충돌 방지를 확인합니다."""

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import date

from bid_mate.run_records import append_record, create_run_file


def test_run_file_keeps_questions_together_and_preserves_existing(tmp_path):
    first = create_run_file(tmp_path)
    append_record(first, {"question": "첫 질문"})
    append_record(first, {"question": "둘째 질문"})
    second = create_run_file(tmp_path)

    assert first == tmp_path / date.today().isoformat() / "run_01.jsonl"
    assert second.name == "run_02.jsonl"
    assert [
        json.loads(line)["question"] for line in first.read_text().splitlines()
    ] == [
        "첫 질문",
        "둘째 질문",
    ]
    assert second.read_text() == ""


def test_concurrent_runs_get_distinct_files(tmp_path):
    with ThreadPoolExecutor(max_workers=4) as pool:
        paths = list(pool.map(lambda _: create_run_file(tmp_path), range(8)))
    assert len(set(paths)) == 8
