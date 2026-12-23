"""검수본과 대상 문서 간 불일치를 확인합니다."""

import zipfile

from bid_mate.evaluation.audit import audit_dataset


def test_audit_reports_document_and_schema_gaps(tmp_path):
    archive = tmp_path / "files.zip"
    with zipfile.ZipFile(archive, "w") as file:
        file.writestr("folder/a.pdf", "a")
        file.writestr("other/a.pdf", "b")
    rows = [
        {
            "case_id": "Q1",
            "turn_id": "1",
            "source_files": '["a.pdf", "b.hwp"]',
            "reviewed_answer": "",
            "review_status": "확인 필요",
        },
        {"case_id": "Q1", "turn_id": "1", "source_files": "invalid"},
    ]

    result = audit_dataset(rows, ["a.pdf", "a.pdf", "c.hwp"], archive)

    assert result["row_count"] == 2
    assert result["missing_from_selection"] == ["b.hwp"]
    assert result["unreferenced_selection"] == ["c.hwp"]
    assert result["missing_from_zip"] == ["c.hwp"]
    assert result["duplicate_selected"] == ["a.pdf"]
    assert result["duplicate_zip_names"] == ["a.pdf"]
    assert result["duplicate_case_turn"] == [["Q1", "1"]]
    assert result["invalid_source_rows"] == [2]
    assert result["empty_reviewed_answer_count"] == 2
    assert result["runtime_fields_missing_count"] == 2
