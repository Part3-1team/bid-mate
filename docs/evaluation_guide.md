# 베이스라인 평가 실행 안내

모든 명령은 저장소 루트(`bid-mate/`)의 터미널에서 실행합니다.
환경 설정과 원본 ZIP 준비는 [베이스라인 사용 가이드](baseline_guide.md)의 A·B를 먼저 마칩니다.

## 설정: 베이스라인과 같은 조건

평가는 `configs/evaluation.yaml`을 씁니다. 이 파일은 `base: baseline.yaml`로
`configs/baseline.yaml`을 상속하고, 다른 값만 적습니다.

| 항목 | 평가에서 쓰는 값 |
| --- | --- |
| 원본 ZIP, 파싱 | 베이스라인과 같음 (`data/raw/files.zip`, 같은 파싱 코드) |
| 청킹, 임베딩, 검색(`top_k`), 생성 모델 | 베이스라인과 같음 (`baseline.yaml` 값을 그대로 사용) |
| **대상 문서(`data.selected_files`)** | 검수 평가셋의 대상 문서 10개를 읽습니다. |
| 평가셋·결과 경로(`evaluation`) | 평가에만 있음 |

청킹·모델 등을 바꿔 실험할 때는 `baseline.yaml`을 바꾸면 평가에도 그대로 반영됩니다.
평가에서만 다르게 쓰려면 `evaluation.yaml`에 그 항목만 적고, 이유를 주석으로 남깁니다.

## 준비

1. 팀에서 공유한 평가셋을 아래 경로에 둡니다. `data/`는 Git에 올라가지 않습니다.

   ```sh
   mkdir -p data/raw/evaluation
   ```

   ```text
   data/raw/evaluation/eval_43_questions.jsonl
   ```

   다른 평가셋을 쓰려면 `configs/evaluation.yaml`의 `evaluation.dataset_path`를 바꿉니다.

2. 원본 ZIP이 `data/raw/files.zip`에 있고, `.env`에 `OPENAI_API_KEY`가 있는지 확인합니다.

## 평가 실행

```sh
uv run python -m bid_mate.evaluation.run
```

- 시작할 때 사용한 설정 파일과 평가셋 경로를 출력합니다.
- 인덱스는 베이스라인과 같은 규칙으로 만들거나 다시 씁니다. 대상 문서가 달라 처음 한 번은 평가용 인덱스를 새로 만듭니다.
- 문항마다 CLI와 같은 검색·생성 흐름(`bid_mate.pipeline.answer_question`)으로 답변을 만듭니다.
- 기존 평가 결과에서 완료된 문항을 재사용하려면 `--resume 결과파일경로`를 지정합니다. 동일한 평가셋과 설정에서 사용합니다.
- `configs/baseline.yaml`의 `logging.save_results`가 `true`일 때 결과를 `outputs/runs/날짜/run_01.jsonl` 형태의 한 파일에 문항별로 저장합니다. 같은 날 다시 실행하면 순번이 늘어납니다. 기본값 `false`에서는 화면에만 표시합니다. 결과 기본 폴더는 `evaluation.output_dir`에서 바꿀 수 있습니다.
- 저장되는 결과에는 질문·모범 답안·생성 답변·검색 청크와 출처, 설정, 소요 시간, 토큰 사용량, 평가셋 파일명과 해시가 포함됩니다. 오류가 발생한 문항은 실패 상태와 오류 유형을 기록한 뒤 실행을 중단합니다. 이전 결과를 `--resume`으로 재사용하면 해당 행의 기록 형식은 원본 그대로 유지됩니다.
- 실행 시 문서 텍스트가 OpenAI API로 전송되며 비용이 발생합니다.

## 결과 보관과 공유

`outputs/runs/`(평가 결과, 실행 기록)은 `.gitignore`로 Git에서 제외됩니다. 이전에 이미 추적된 파일은 별도 확인이 필요합니다.

- 공유할 결과는 팀의 합의된 보관 장소를 사용하고, 커밋 번호와 평가셋 버전을 함께 기록합니다. 결과에는 질문과 검색된 원문이 포함될 수 있으므로 공유 범위를 확인합니다.
- 결과 파일에는 질문과 모범 답안이 들어 있어 평가셋을 올리는 것과 같습니다. **최종 테스트셋(Final Test Set) 결과는 올리지 않습니다.**
- `git clean -x`는 제외된 파일까지 지우므로 쓰지 않습니다. 저장소 폴더를 지우거나 새로 받으면 결과도 사라집니다.

## 기본 채점

평가 실행 후 출력된 결과 파일 경로를 넣습니다. 채점은 API를 부르지 않습니다.

```sh
uv run python -m bid_mate.evaluation.score outputs/runs/날짜/run_01.jsonl
```

평가셋은 평가 실행과 같은 `evaluation.dataset_path`에서 읽습니다.

- `source_recall`: 정답 문서 중 검색된 문서의 비율
- `key_field_match`: 답변에 핵심 값 문자열이 모두 포함됐는지 여부
- `None`: 해당 지표의 채점 대상이 아님
- `skipped`: 평가를 실행하지 않은 문항

## 오류 대응

| 출력 | 해결 |
| --- | --- |
| `FileNotFoundError: 평가셋을 찾을 수 없습니다: ...` | `data/raw/evaluation/eval_43_questions.jsonl` 위치, 또는 `evaluation.dataset_path` 확인 |
| `ValueError: 설정에 evaluation.dataset_path가 없습니다.` | `configs/evaluation.yaml`의 `evaluation` 섹션 확인 |
| ZIP·API 키·설정값 오류 | [베이스라인 사용 가이드 E. 오류 대응](baseline_guide.md#e-오류-대응) 참고 |

## 현재 제한 사항

- 후속 질문은 평가 실행 중 직전 질문과 생성 답변을 전달합니다. CLI는 단일 질문 방식으로 실행합니다.
- Q005의 거절 여부는 아직 자동 채점하지 않습니다.
- 문서 검색 점수는 정답 근거가 검색된 청크에 포함됐는지까지 확인하지 않습니다.
- 핵심 값은 문자열로 비교하므로 같은 금액이라도 표현이 다르면 불일치할 수 있습니다.
- 기존 평가 노트북의 RAGAS 지표와 MRR은 아직 연결하지 않았습니다.
