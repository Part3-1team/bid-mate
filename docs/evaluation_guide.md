# 베이스라인 평가 실행 안내

모든 명령은 저장소 루트(`bid-mate/`)의 터미널에서 실행합니다.
환경 설정과 파싱 결과 DB 준비는 [베이스라인 사용 가이드](baseline_guide.md)의 A·B를 먼저 마칩니다.

## 설정: 베이스라인과 같은 조건

평가는 `configs/evaluation.yaml`을 씁니다. 이 파일은 `base: baseline.yaml`로
`configs/baseline.yaml`을 상속하고, 다른 값만 적습니다.

| 항목 | 평가에서 쓰는 값 |
| --- | --- |
| 파싱 결과 DB | 베이스라인과 같음 (`data/processed/parsing/`의 HWP·PDF DB 2개) |
| 청킹, 임베딩, 검색(`top_k`), 생성 모델 | 베이스라인과 같음 (`baseline.yaml` 값을 그대로 사용) |
| **대상 문서(`data.selected_files`)** | `evaluation.yaml`에서 지정한 문서 목록. 평가셋의 정답 문서와 맞는지 확인합니다. |
| 평가셋·결과 경로(`evaluation`) | 평가에만 있음 |

청킹·모델 등을 바꿔 실험할 때는 `baseline.yaml`을 바꾸면 평가에도 그대로 반영됩니다.
평가에서만 다르게 쓰려면 `evaluation.yaml`에 그 항목만 적고, 이유를 주석으로 남깁니다.
설정 우선순위는 `baseline.yaml`을 먼저 읽은 뒤 `evaluation.yaml`의 같은 항목으로 덮어쓰는 방식입니다. 예를 들어 문서 목록은 평가 설정의 10개가 적용됩니다. 저장 여부를 평가 설정에서 따로 지정하지 않으면 베이스라인 설정을 따릅니다.

## 검수본과 대상 문서 사전 점검

`bid_mate.evaluation.audit` 점검 모듈이 있는 작업 브랜치에서는 공유받은 검수본을 다음 명령으로 점검할 수 있습니다. 이 모듈이 없다면 평가 데이터 점검 작업을 먼저 받아야 합니다. 질문·정답 본문은 출력하지 않으며 API 호출은 없습니다.

```sh
uv run python -m bid_mate.evaluation.audit data/raw/evaluation/eval_reviewed.jsonl
```

`missing_from_selection`, `missing_from_zip`, `duplicate_selected`, `duplicate_zip_names`, `invalid_source_rows`가 비어 있는지 확인합니다. `empty_reviewed_answer_count`는 검수 답변이 빈 행의 수로, 기존 답변이 틀렸다는 뜻은 아닙니다. `runtime_fields_missing_count`가 0이 아니면 평가 실행 코드에서 요구하는 `question_id`, `question`, `answer`, `turn`과 입력 형식이 다르므로 팀이 필드 의미와 정답 선정 기준을 확인해야 합니다.

이전에 확인한 검수본은 43행이며 참조한 10개 문서가 설정 및 ZIP과 일치했습니다. 당시 검수 답변이 비어 있는 26행과 실행 필드가 다른 43행이 있어, 단순 파일명 변경만으로 평가 실행을 보장할 수 없었습니다. 최신 파일의 수치와 답안 선택 기준은 담당자 확인 후 다시 점검해야 합니다.

## 준비

### 평가셋과 문서 목록 바꾸기

`configs/evaluation.yaml`의 `evaluation.dataset_path`에서 사용할 실행용 평가셋 파일을 선택합니다. 경로는 저장소 루트를 기준으로 하며, 현재 기본 설정은 다음과 같습니다.

```yaml
evaluation:
  dataset_path: data/raw/evaluation/answer_review_final.jsonl
  output_dir: outputs
```

다른 평가셋으로 바꾸려면 `dataset_path`를 해당 JSONL 파일의 실제 경로로 바꿉니다. 예를 들어 파일명이 `my_evaluation.jsonl`이라면 다음과 같습니다.

```yaml
evaluation:
  dataset_path: data/raw/evaluation/my_evaluation.jsonl
  output_dir: outputs
```

평가셋만 바꾸지 말고 **같은 파일의 `data.selected_files`도 그 질문들이 참조하는 문서 목록에 맞춰 확인**합니다. 현재 설정의 문서 10개는 43문항 평가셋을 기준으로 지정됐으므로, 다른 평가셋을 실행할 때는 해당 문항의 정답 문서가 포함되도록 변경해야 합니다. 문서 이름은 파싱 결과 DB의 파일명과 맞아야 합니다.

실행 전에는 아래 항목을 확인합니다.

1. 지정한 경로에 평가셋 파일이 실제로 있는지
2. 평가 질문의 정답 문서가 `data.selected_files`와 파싱 결과 DB에 있는지
3. 문항 ID·답안·대화 순서 등의 형식이 평가 실행 코드에 맞는지
4. 모범 답안 선택 기준이 팀에서 확인됐는지

파일 이름만 바꿔도 내부 필드는 변환되지 않습니다. 현재 설정이 특정 파일을 선택한다고 해서 평가 준비가 완료됐다는 뜻은 아닙니다. 검수본의 정답 선택 기준은 담당자 확인 후 적용합니다.

1. 팀에서 공유한 **실행용 형식**의 평가셋을 준비합니다. `data/`는 Git에 올라가지 않습니다.

   ```sh
   mkdir -p data/raw/evaluation
   ```

   `configs/evaluation.yaml`의 `evaluation.dataset_path`를 열어 실제 파일명과 맞춥니다. 기본 설정을 사용한다면 `data/raw/evaluation/answer_review_final.jsonl`이 있어야 합니다. 평가셋의 실행 형식과 답안 기준은 팀에서 확인한 것을 사용합니다.

2. 파싱 결과 DB 2개가 `data/processed/parsing/`에 있고, `.env`에 `OPENAI_API_KEY`가 있는지 확인합니다. 아래 명령은 파일의 존재만 출력합니다. 키 값은 출력하지 않습니다.

   ```sh
   ls data/processed/parsing
   ```

   ```sh
   ls data/raw/evaluation
   ```

   예상 결과: 첫 명령은 `parsed_hwp_96_v2.sqlite`와 `parsed_pdf_4.sqlite`를, 두 번째는 평가셋 파일 이름을 표시합니다. 없는 파일은 팀의 공유 절차에 따라 준비합니다.

## 평가 실행

평가 모듈이 정상적으로 import되는지 먼저 확인합니다. 이 명령은 API를 호출하지 않습니다.

```sh
uv run python -c "import bid_mate.evaluation.run; print('평가 모듈 준비 완료')"
```

예상 결과는 `평가 모듈 준비 완료`입니다. 들여쓰기·문법 오류 또는 평가셋 형식 문제가 있다면 해결한 뒤 전체 평가를 시작합니다. 실제 평가는 인덱스 생성과 API 호출로 비용이 발생할 수 있습니다.

```sh
uv run python -m bid_mate.evaluation.run
```

- 시작할 때 사용한 설정 파일과 평가셋 경로를 출력합니다.
- 인덱스는 베이스라인과 같은 규칙으로 만들거나 다시 씁니다. 대상 문서가 달라 처음 한 번은 평가용 인덱스를 새로 만듭니다.
- 문항마다 CLI와 같은 검색·생성 흐름(`bid_mate.pipeline.answer_question`)으로 답변을 만듭니다.
- 기존 평가 결과에서 완료된 문항을 재사용하려면 `--resume 결과파일경로`를 지정합니다. 완료된 모든 행의 평가셋 해시와 문서·인덱스·검색·생성·채점 설정 식별값이 현재 실행과 같아야 합니다. 식별값이 없는 예전 결과나 설정이 바뀐 결과는 재개할 수 없으므로 새로 실행합니다. Oracle 평가는 인덱스 대신 평가셋과 설정을 확인합니다.
- 평가 실행은 최종 적용된 `logging.save_results`가 `true`일 때 결과를 `outputs/runs/날짜/run_01.jsonl` 형태의 한 파일에 문항별로 저장합니다. 같은 날 다시 실행하면 순번이 늘어납니다. `evaluation.yaml`에 설정이 있으면 그 값이 우선이고, 없으면 `baseline.yaml`을 따릅니다. `false`이면 이번 실행 결과는 화면에만 표시합니다. 결과 기본 폴더는 `evaluation.output_dir`에서 바꿀 수 있습니다.
- 저장되는 결과에는 질문·모범 답안·생성 답변·검색 청크와 출처, 설정, 소요 시간, 토큰 사용량, 평가셋 파일명과 해시가 포함됩니다. 오류가 발생한 문항은 실패 상태와 오류 유형을 기록한 뒤 실행을 중단합니다. 이전 결과를 `--resume`으로 재사용하면 해당 행의 기록 형식은 원본 그대로 유지됩니다.
- 실행 시 문서 텍스트가 OpenAI API로 전송되며 비용이 발생합니다.
- 다른 설정 파일로 평가하려면 `--config 설정파일경로`를, 다른 평가셋을 쓰려면 `--dataset 평가셋경로`를 지정합니다.

### 검색 단독 평가 (`evaluation.retrieval_only`)

Retrieval 실험처럼 검색 설정만 바꿔 비교할 때는 답변을 만들지 않고 검색만 해서 채점합니다. 생성 API를 호출하지 않아 비용은 질문 임베딩(과 처음 한 번의 인덱스 생성)뿐입니다.

```yaml
# 예: configs/experiments/ret_baseline.yaml
base: v2_parsed.yaml
evaluation:
  retrieval_only: true
```

```sh
uv run python -m bid_mate.evaluation.run --config configs/experiments/ret_baseline.yaml
```

- 검색 질문은 생성 평가와 같습니다(`bid_mate.pipeline.build_search_query`). 후속 질문은 앞 질문을 이어 붙여 검색하고, 앞 답변은 쓰지 않습니다. `retrieval.query_rewrite: llm`이면 후속 질문만 LLM으로 완전한 질문으로 바꿔 검색하며, 바꾼 질문·시간·비용을 결과의 `rewrite`에 남깁니다.
- 결과에는 `mode: "retrieval_only"`, 빈 답변(`response: null`), 검색 청크(`contexts`), 출처(`sources`·`ranked_sources`), 검색 시간(`retrieval_seconds`)이 저장됩니다. 출처 이름은 생성 평가와 같은 형식이라 문서 지표가 그대로 계산됩니다.
- 채점은 기존 채점 명령으로 합니다. 문서 지표(`source_recall`·`mrr`)와 근거 지표(`evidence_recall`·`evidence_hit`·`evidence_mrr`)만 나오고, 답변 지표(`key_field_*`, 답변·거절 판정)는 채점하지 않습니다(None).
- 검색 청크로 채점하므로 `logging.save_results: true`가 필요합니다. `false`이면 실행 전에 오류로 알립니다.
- `--resume`은 같은 방식(검색 단독/생성)의 결과만 이어서 쓸 수 있습니다.
- 결과에는 실행한 코드의 커밋(`code_version`, 커밋하지 않은 수정이 있으면 `-dirty`)과 인덱스 폴더 이름(`index`)도 남습니다. 생성 평가도 같습니다.
- 결과의 `evaluation_settings`에 `retrieval_only`와 채점 설정(`strip_markup`)을 남겨, 채점 조건이 같은 결과끼리 비교할 수 있게 합니다.

### 정답 근거 평가 (`evaluation.oracle_context`)

검색 대신 평가셋의 정답 근거를 모델에 바로 넣고 답변을 만듭니다. 근거를 다 줬는데도 틀리면 생성 문제이고, 여기서는 맞는데 일반 평가에서 틀리면 검색 문제일 가능성이 큽니다.

```sh
uv run python -m bid_mate.evaluation.run --config configs/experiments/gen_oracle.yaml
```

- 근거는 채점과 같은 기준으로 고릅니다. `reviewed_evidence`가 있으면 그것을, 없으면 원문 일치가 확인된 `llm_evidence`를 씁니다. 답변해야 하는 문항에 근거가 없으면 API를 호출하기 전에 오류로 알립니다.
- 검색하지 않으므로 인덱스와 파싱 파일, 임베딩 비용이 필요 없습니다. 생성 비용은 듭니다.
- 결과에 `mode: "oracle_context"`가 남습니다. `--resume`은 같은 방식의 결과만 이어서 쓸 수 있습니다.
- 정답 근거를 넣었으므로 문서·근거 지표(`source_recall`, `evidence_recall` 등)는 검색 성능이 아닙니다(근거가 있는 문항은 만점, 빈 근거로 넘긴 답변 불가 문항의 `source_recall`은 0). 핵심 값과 Factual Correctness를 봅니다. `latency`에도 검색 시간이 없습니다.
- 근거가 없는 답변 불가 문항은 빈 검색 결과로 처리되어, 모델을 부르지 않고 정해진 거절 문장을 답합니다. 항상 통과하므로 모델의 거절 성능으로 해석하지 않습니다.
- 근거는 문서에서 뽑은 짧은 문장이라 검색 청크보다 앞뒤 내용이 적습니다.

## 결과 보관과 공유

노트북과 CLI는 같은 Key-field 채점기를 사용합니다. `항목=표현1|표현2;항목=값`에서
항목은 모두 맞아야 하며 허용 표현은 하나만 맞으면 됩니다. 지원되는 숫자·단위와
조건을 정규화하고, 비교 문항에서는 값이 어느 항목이나 사업에 대응하는지 확인합니다.
사업예산·사업비 같은 항목명 표현과 기간의 기산점·종료일을 인식합니다. 비교형 문항의
번호형 항목은 모범 답안에서 값과 명시적으로 연결된 사업을 기준으로 채점합니다. 근삿값은
허용 표현이나 같은 항목의 모범 답안에 동일한 값이 근삿값으로 제시된 경우에 인정합니다.
값의 대응이나 조건이 모호하면 `key_field_review`에 항목명을 표시합니다. 확인 가능한
오답이 있으면 EM은 0점이고, 검토 항목만 남아 판정이 미확정인 경우 EM을 평균에서
제외합니다. 월과 일 사이의 변환처럼 근거 없이 결정할 수 없는 등가는 평가셋의 허용
표현에 명시된 경우에 적용합니다.

RAGAS의 Factual Correctness와 Faithfulness에는 답변의 숫자 인용 표기(예: `[1]`, `[1, 2]`)를 제거해 전달합니다. 저장된 원본 답변과 검색 근거는 변경하지 않습니다.

Faithfulness는 채점에 남은 주장 중 검색 근거로 뒷받침된 비율입니다. 답변 보류는
공통 Abstention 분류와 함께 판단하고, 제공된 근거의 한계만 설명하는 문장은 제외합니다.
부분 답변이나 보류 응답에도 확인 가능한 사실 주장이 있으면 채점합니다.
평가 노트북의 `faithfulness_detail`에서 원래 주장, 제외한 주장, RAGAS의 주장별 판정과
근거 설명, 입력 출처 목록을 확인할 수 있습니다. 저장을 켜면 이 진단은 문항별 JSONL
결과에 포함됩니다. 정상 0점은 성적표의 유효 문항 수에 포함되며, 채점 실패와 제외는
별도 상태·사유로 기록합니다.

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
- `evidence_recall`: 정답 근거 문장 중 검색된 청크(상위 K개)에 들어 있는 문장의 비율
- `evidence_hit`: 정답 근거 문장이 하나라도 검색됐는지 여부
- `evidence_mrr`: 정답 근거 문장이 처음 들어 있는 청크 순위의 역수 (없으면 0)
- `key_field_match`: 핵심 값과 항목·조건의 대응을 포함한 전체 일치 여부. 판정이 모호하면 `None`
- `key_field_recall`: 전체 핵심 값 중 답변에서 확인된 값의 비율. 핵심 값이 없으면 `None`
- `expected_behavior`: 문항에서 챗봇이 해야 할 행동(`답변`/`거절`). 검수본의 `답변 불가`는 `거절`, `답변 가능`·`부분 답변 가능`·`확인 필요`는 `답변`
- `actual_behavior`: 생성 답변을 `답변`, `부분 답변`, `거절` 등으로 분류한 결과. 자동 판정이므로 사람의 확인이 필요
- `None`: 해당 지표의 채점 대상이 아님
- `skipped`: 평가를 실행하지 않은 문항

근거 지표는 다음 기준으로 계산합니다.

- 근거 문장은 검수 근거(`reviewed_evidence`)를 쓰고, 없으면 원문 일치가 확인된 LLM 근거(`llm_evidence`, `quote_matches_original`)를 씁니다.
- 공백·줄바꿈을 없애고 유니코드 형태를 맞춘 뒤, 근거 문장 전체가 한 청크 안에 들어 있으면 검색된 것으로 봅니다. 청킹 실험 노트북과 같은 기준입니다.
- `evaluation.strip_markup: true`이면 근거 문장과 청크 양쪽에서 표·제목 기호(HTML 태그, `|`, `#`, `**`, `<`, `>`)를 빼고 비교합니다. `&lt;`처럼 저장된 글자는 원래 글자로 되돌립니다. 기본값은 `false`입니다. 새 파싱(HWP v2·PDF 15차)은 표를 기호로 남기는데, 정답 근거는 표가 줄글로 풀린 이전 파싱에서 뽑아서 기호가 끼면 같은 내용도 못 찾습니다. 평가 문서 10개(37문항, 근거 263개)에서 새 파싱 본문에 들어 있는 근거가 202개에서 247개로 늘어납니다. 기준선과 비교 실험은 같은 값으로 채점하고, `score`에는 실행에 쓴 설정을 `--config`로 넘깁니다(예: `uv run python -m bid_mate.evaluation.score <결과 파일> --config configs/experiments/v2_parsed.yaml`).
- 검색 청크(`contexts`)는 `save_results: true`로 저장한 결과에만 있습니다. 청크가 없는 결과, 답변 불가 문항, 근거가 없는 문항은 `None`입니다.

문항별 결과 뒤에 `거절 평가:` 한 줄로 답변해야 하는 문항과 거절해야 하는 문항을 나눠 집계합니다. 전체 정확도는 답변 가능 문항이 많으면 거절을 하나도 못 해도 높게 나오므로 쓰지 않습니다.

- `answerable_accuracy`: 답변해야 하는 문항 중 답변한 비율 (`answerable_correct` / `answerable_total`)
- `abstention_recall`: 거절해야 하는 문항 중 거절한 비율 (`abstention_correct` / `abstention_total`)
- `balanced_accuracy`: 두 비율의 평균. 한쪽 문항이 없으면 `None`
- 거절해야 하는 문항이 적으면 비율이 크게 흔들리므로 맞힌 수와 문항 수를 함께 봅니다.

### 기존 문항과 추가 문항 나눠 보기

평가셋을 확장할 때는 한 파일로 한 번만 실행하고, 채점할 때 묶음별로 나눠 봅니다. 평가셋의 각 문항에 `subset` 필드를 넣습니다.

```json
{"case_id": "LLM-Q000", "turn_id": "1", "subset": "v1", "...": "..."}
{"case_id": "LLM-Q050", "turn_id": "1", "subset": "v2_added", "...": "..."}
```

- 값 이름은 평가셋 담당자가 정합니다. 위 `v1`, `v2_added`는 예시입니다.
- `subset`이 있으면 CLI 채점은 `거절 평가 (v1, 43문항):`처럼 묶음별과 전체를 한 줄씩 출력하고, 노트북 4단계는 묶음별·전체 성적표를, 5단계는 같은 평균을 막대그래프로 나란히 표시합니다.
- 추가 문항처럼 문항 수가 적은 묶음은 한두 문항에도 평균이 크게 바뀌므로 그래프 범례의 문항 수와 성적표의 `채점 문항 수`를 함께 봅니다.
- `subset`이 없는 평가셋은 지금처럼 전체 결과만 나옵니다. 일부 문항만 비어 있으면 `미지정`으로 묶입니다.
- 실행 결과 파일에는 `subset`을 따로 저장하지 않습니다. 채점할 때 `evaluation.dataset_path`의 평가셋에서 읽으므로 결과를 만든 평가셋과 같은 파일이어야 합니다.
- 기존 문항 점수를 이전 실험과 비교하려면 기존 문항의 모범 답안·근거가 바뀌지 않았는지 확인합니다. 다시 검수해 바뀐 문항은 다른 값으로 구분합니다.

## 두 실험 결과 비교하기 (채택 판단)

기준 실험과 비교 실험의 결과 파일을 같은 문항끼리 맞대어, 실험 계획서 4.3절 채택 기준 표를 만듭니다. API를 호출하지 않습니다.

```sh
uv run python -m bid_mate.evaluation.compare 기준.jsonl 비교.jsonl --config 실험설정.yaml --output outputs/runs/비교.md
```

- 두 결과를 공식 채점 코드로 채점한 뒤 지표마다 문항을 `좋아짐`·`나빠짐`·`같음`·`채점 안 됨`(한쪽이라도 None)으로 나눕니다. 기본 지표는 `evidence_recall`·`evidence_mrr`(주 지표)과 `source_recall`·`mrr`(보조)입니다. Generation 실험은 `--metrics key_field_recall key_field_match`처럼 바꿉니다.
- `차이 3 이상`: 좋아진 문항이 나빠진 문항보다 3개 이상 많은지, `2문항 이상 나빠진 유형`: 한 질문 유형에서 2문항 이상 나빠졌는지 표시합니다. 기준을 넘는지만 보여 주고, 채택은 틀린 문항을 직접 본 정성 분석과 함께 정합니다.
- 찾은 근거 문장 수(근거 Recall × 근거 수)의 합계를 함께 냅니다. 근거가 많은 한두 문항이 평균을 크게 움직이는지 확인하는 용도입니다.
- 전체·질문 범위별·질문 유형별 평균과 채점 문항 수를 두 결과 모두 출력합니다. 질문 범위는 다중 턴형 = 대화 맥락, 답변 불가형 = 답변 가능 여부로 나누고, 나머지는 정답 문서가 2개 이상이면 다중 문서, 1개면 단일 문서입니다. 정답 문서를 모르면 질문 유형으로 정합니다.
- `--exclude-follow-ups`를 주면 다중 턴 후속 질문을 빼고 비교합니다. 청킹 실험 보고서의 37문항 기준과 같습니다. 기본은 공식 채점과 같이 후속 질문을 포함합니다.
- 비교 전에 문항 집합, 평가셋 해시, 평가 방식(검색 단독/생성), 채점 설정(`strip_markup`)이 다르면 경고합니다. 두 결과에서 바뀐 설정값(예: `retrieval.top_k: 5 → 10`)도 출력해, 한 번에 하나만 바꿨는지 확인할 수 있습니다.
- 평가셋은 `configs/evaluation.yaml`의 경로를 쓰고, `--config` 또는 `--dataset`으로 바꿀 수 있습니다. `--dataset`은 평가셋 경로만 바꾸며 `--config`의 `strip_markup`은 기준·비교 결과와 정답 근거 개수에 동일하게 적용합니다.
- 평가셋에 `subset`이 있으면 기존·추가 문항을 나눠서도 보여 줍니다.
- 맨 위 `실행 정보`에 두 결과의 설정 파일, 평가셋, 인덱스, 코드 버전, 시간, LLM 비용(질문 재작성 포함)을 보여 줍니다. 기록이 없는 예전 결과는 `-`로 나옵니다.
- `--output`을 주면 같은 내용을 Markdown 표로 저장합니다. 노션 기록표에 옮길 때 씁니다. 이미 있는 파일은 덮어쓰지 않습니다.
- 노트북에서는 `bid_mate.evaluation.compare`의 `score_results`, `compare_runs`, `summarize_comparison`, `summarize_by_group`, `check_comparable`을 직접 부릅니다. 출력에는 원문 없이 문항 ID와 지표만 나옵니다.

## 저장된 결과를 노트북에서 평가·시각화하기

평가 실행 결과 JSONL과 실행에 사용한 평가셋 JSONL이 필요합니다. 이 노트북은 파싱·인덱스 생성·답변 생성을 다시 실행하지 않습니다. `save_results: false`로 실행했다면 이번 실행의 결과 파일이 없으므로, 저장된 다른 결과를 선택하거나 저장을 켜고 평가를 다시 실행해야 합니다.

1. VS Code에서 `notebooks/03_experiments/01_evaluation_baseline.ipynb`를 열고 프로젝트 `.venv` 커널을 선택합니다. 환경 준비는 [노트북 실행 환경](notebook_environment_guide.md)을 참고합니다.
2. `configs/evaluation.yaml`의 `evaluation.dataset_path`가 **결과를 생성할 때 사용한 평가셋**을 가리키는지 확인합니다. 문항 ID와 질문은 코드에서 확인하지만, 평가셋 전체 내용의 동일성은 자동으로 보장하지 않으므로 저장된 평가셋 해시도 직접 대조합니다.
3. 첫 코드 셀의 `RESULT_PATH`를 평가 실행 시 출력된 실제 JSONL 경로로 바꿉니다. 다음은 경로를 지정하는 예시입니다.

   ```python
   RESULT_PATH = ROOT / "outputs/runs/2026-12-24/run_01.jsonl"
   ```

   날짜와 파일명은 각자 실행 결과에 맞게 바꿉니다. 경로 확인 출력에서 평가셋과 실행 결과가 모두 `있음: True`인지 확인합니다.
4. `RUN_RAGAS = False`, `SAVE_SCORES = False`를 확인하고 셀을 위에서부터 실행합니다. 기본 채점은 API를 호출하지 않습니다. 문항별 점수와 성적표, 그래프가 표시됩니다.
5. 필요할 때만 `RUN_RAGAS = True`로 바꾸고 해당 셀을 실행합니다. RAGAS 채점은 API 호출과 비용이 발생합니다. 채점 모델은 답변 모델과 별도인 `evaluation.judge_model`로 지정합니다. 누락된 모범 답안·검색 청크는 일부 지표를 계산할 수 없으며 결과에 원문이 포함될 수 있으므로 외부 전송 범위를 확인합니다.
   - 중간 결과를 문항별로 보관하려면 `SAVE_RAGAS_PROGRESS = True`로 바꾸고 `RAGAS_PROGRESS_PATH`에 아직 없는 JSONL 파일 경로를 지정합니다. 각 문항의 점수와 진단이 완료될 때마다 기록합니다. 기존 파일은 덮어쓰지 않으며, 중간 파일을 이용한 자동 재시작 기능은 제공하지 않습니다.
   - 최신 평가 모듈이 반환하는 사실 정확도·충실도 점수와 문항별 실패·제외 사유, 주장·판정 진단을 결과에 함께 담습니다.
6. 채점 결과를 JSONL로 남기려면 `SAVE_SCORES = True`로 바꾸고 `SCORE_PATH`에 원하는 경로를 지정합니다. 기존 파일은 덮어쓰지 않으므로 다른 이름을 지정해야 합니다. CSV 파일은 만들지 않습니다.

`None` 또는 빈칸은 점수가 0이라는 뜻이 아니라 해당 문항을 채점할 수 없거나 채점 대상이 아니라는 뜻입니다. 실패·미실시 문항도 0점으로 처리하지 않습니다. 표의 `채점 문항 수`를 평균과 함께 확인하세요.

**한글 그래프:** 환경 설정 셀에서 설치된 한글 글꼴을 찾아 이름을 출력합니다. 글꼴을 찾지 못한다면 운영체제에 나눔고딕 또는 Noto Sans CJK KR 등 한글 글꼴을 설치하고 노트북 커널을 재시작한 뒤 다시 실행합니다. 설치 여부와 글꼴 이름은 환경마다 다릅니다.

**모듈을 찾지 못할 때:** 편집한 Python 모듈이 이전 버전으로 남아 있을 수 있습니다. 프로젝트 `.venv` 커널과 브랜치를 확인하고, 커널을 재시작해 첫 셀부터 실행합니다.

## 오류 대응

| 출력 | 해결 |
| --- | --- |
| `FileNotFoundError: 평가셋을 찾을 수 없습니다: ...` | 기본 파일 `data/raw/evaluation/answer_review_final.jsonl` 또는 현재 `evaluation.dataset_path`에 지정한 경로 확인 |
| `ValueError: 설정에 evaluation.dataset_path가 없습니다.` | `configs/evaluation.yaml`의 `evaluation` 섹션 확인 |
| `KeyError: 'question_id'` | 검수 원본과 실행용 평가셋의 필드 형식을 비교하고 변환 기준을 담당자와 확인 |
| 파싱 결과 DB·API 키·설정값 오류 | [베이스라인 사용 가이드 E. 오류 대응](baseline_guide.md#e-오류-대응) 참고 |

## 현재 제한 사항

- 후속 질문은 평가 실행 중 직전 질문과 생성 답변을 전달합니다. CLI는 단일 질문 방식으로 실행합니다.
- 노트북은 연결된 첫 질문과 후속 질문의 평가 지표를 비교합니다. 사실 정확도 점수만으로 대화 맥락 이해를 독립적으로 판정할 수는 없습니다.
- 답변·부분 답변·거절은 정해진 표현과 규칙으로 분류하므로, 실제 의미와 다르게 판단될 수 있습니다. 중요한 결과는 사람이 확인합니다.
- 근거 문장이 청크 경계에서 잘리면 찾지 못한 것으로 셉니다. 청크가 작을수록 불리할 수 있습니다.
- 핵심 값은 문자열로 비교하므로 같은 금액이라도 표현이 다르면 불일치할 수 있습니다.
- 평가 노트북의 RAGAS와 문서 MRR은 저장된 결과를 대상으로 사용합니다. RAGAS는 선택적 API 호출이며 문서 MRR에는 검색 문서의 순위 정보가 필요합니다. 근거 MRR과 문서 MRR은 서로 다른 지표입니다.

## 기본 평가와 추가 평가 분리

기본 평가 `configs/evaluation.yaml`은 10문서·43문항을, 추가 평가
`configs/evaluation_v2.yaml`은 기본 10문서를 제외한 90문서·17문항을
사용합니다. 두 설정 모두 `baseline.yaml`의 청킹·검색·모델 설정을 상속합니다.
추가 설정의 90개 파일명은 현재 파싱 결과 DB를 기준으로 하므로 DB를 바꾸면 두 문서
목록을 다시 검증해야 합니다. `selected_files: []`는 90개가 아니라 DB의 문서 전체를 읽습니다.

추가 평가는 `data/raw/evaluation/evaluation_v2_review_final.jsonl`을 사용합니다.
추가 노트북 `notebooks/03_experiments/01_evaluation_v2.ipynb`의 평가 실행
부분 또는 아래 명령으로 검수한 평가셋을 실행합니다.
기본 평가 또는 통합 평가셋 저장 시에는 기본 평가셋의 빈 검수 답안도 확인해야 합니다. 평가 실행은 인덱스 생성 및
외부 API 호출에 따른 비용이 발생할 수 있습니다.

```sh
uv run python -m bid_mate.evaluation.run
uv run python -m bid_mate.evaluation.run --config configs/evaluation_v2.yaml
```

각 명령이 출력하는 결과 파일 경로를 각각 기본 노트북과 추가 노트북의
`RESULT_PATH`에 지정해 채점합니다. 추가 노트북의 준비 단계는 기본 10개와 추가
90개가 겹치지 않는지 검사하며, 채점 단계는 추가 평가 설정과 평가셋을 읽습니다.
통합 60문항을 분석할 경우 두 결과의 문항 ID와 평가셋을 맞춰야 하며,
10문서와 90문서라는 서로 다른 검색 조건에서 나온 결과임을 명시합니다.
공통 질문의 정답 문서가 많으면 현재 `top_k: 5`에서 전체 출처 재현율에 한계가
있으므로 질문과 검색 조건을 함께 검토합니다.

추가 평가와 v3 통합 평가는 `data/index/parsing_data_1228/files/`의 HWP·PDF SQLite를 공통 `data.parsed_dbs` 로더로 읽습니다. PDF는 공통 로더의 GFM 본문을 사용하므로 이전 v2·v3 실행과 파싱 조건이 달라집니다. 결과 비교 시 데이터·파싱 조건을 기록하고 이전 결과와 구분하세요. SQLite는 로컬에서 관리하고 동일한 파일을 별도로 공유합니다. `save_results`는 평가 실행 결과 저장 여부입니다. 노트북에서 `RUN_RAGAS = False`여도 새 답변 생성과 인덱싱은 API를 호출합니다.

추가 평가 노트북은 기본 `answer_review_final.csv`와 같은 18개 열의
`data/raw/evaluation/evaluation_v2_review.csv`를 검수 입력으로 사용합니다.
Excel에서 CSV UTF-8로 저장하고, 노트북의 검수 CSV 변환 셀을 실행하면
별도 파일 `evaluation_v2_additional.jsonl`이 생성됩니다. 이 파일을 평가에
사용하려면 `evaluation_v2.yaml`의 `dataset_path`를 변경합니다.
정답 문서와 근거는 기존 평가셋과 같은 JSON 배열로 기록합니다. 검수 완료된
17문항만 허용하며, 기존 JSONL의 내용이 바뀌면 덮어쓰기 전에 백업합니다.
CSV 파일을 다른 이름으로 저장했다면 노트북의 `REVIEW_CSV_PATH`를 바꿉니다.
