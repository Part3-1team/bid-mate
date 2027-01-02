"""최종 청킹에서 G0·G4를 비교하는 설정이 의도한 값만 다른지 확인합니다."""

from bid_mate.config import ROOT
from bid_mate.evaluation.run import load_evaluation_config

EXPERIMENTS = ROOT / "configs" / "experiments"


def _load(name: str) -> dict:
    return load_evaluation_config(EXPERIMENTS / f"{name}.yaml")


def test_final_configs_keep_generation_settings() -> None:
    # 임시 청킹 실험과 생성 설정이 같아야 청킹만 바뀐 결과가 됩니다.
    assert _load("final_g0")["generation"] == _load("v2_parsed_800")["generation"]
    assert _load("final_g4")["generation"] == _load("gen_citations")["generation"]


def test_final_configs_use_adopted_retrieval() -> None:
    # 검색 단독 실험에서 채택한 설정과 어긋나지 않게 합니다.
    adopted = _load("ret_r7_both_names")["retrieval"]
    assert adopted["document_match"] == "all"
    assert adopted["top_k"] == 10
    assert adopted["document_name"] == "both"
    for name in ("final_g0", "final_g4"):
        # R8·R9는 답변과 업무 시나리오까지 확인한 뒤 최종 설정에만 더했습니다.
        assert _load(name)["retrieval"] == {
            **adopted,
            "short_names": True,
            "query_route": "llm",
        }


def test_final_configs_share_data_with_retrieval_baseline() -> None:
    # 문서·청킹·임베딩이 같아야 Retrieval 실험의 인덱스를 함께 씁니다.
    baseline = _load("ret_r0_baseline")
    for name in ("final_g0", "final_g4"):
        config = _load(name)
        for section in ("data", "chunking", "embedding"):
            assert config[section] == baseline[section]
        for key in ("dataset_path", "strip_markup"):
            assert config["evaluation"][key] == baseline["evaluation"][key]
        assert not config["evaluation"].get("retrieval_only", False)
