# 생성 옵션과 프롬프트 관리

**최종 생성 설정은 G0입니다.** `configs/experiments/final_g0.yaml`이고 프롬프트는 `v1`입니다.
실험별 점수와 고른 이유는 [생성 실험 결과 요약](generation_experiments.md)에 있습니다.

## 기준과 선택 방법

`configs/baseline.yaml`은 `generation.prompt: v1`과 기존 모델 옵션을 지정합니다.
`configs/evaluation.yaml`은 `base: baseline.yaml`을 사용하므로 생성 설정을 별도로
덮어쓰지 않으면 같은 값을 사용합니다. 프롬프트 설정이 없는 기존 설정도 v1을
사용합니다. 프롬프트는 `configs/prompts/<버전>.yaml`에서 읽습니다.

v1은 기존 system 메시지와 human 메시지의 변수, 줄바꿈, 순서를 그대로 보존합니다.
새 버전은 v1을 복사해 다른 파일명으로 저장하고 YAML에서 선택합니다. 버전은 영문,
숫자, 하이픈, 밑줄만 사용할 수 있습니다. `system`에는 변수를 넣지 않고 `human`에는
`{context}`와 `{question}`을 넣습니다. 문서 내용은 여전히 human 메시지의 context에
들어가며 system 명령으로 취급하지 않습니다. 이미 사용한 버전은 수정하지 않고 새
버전을 만들어 비교 실험의 조건을 보존합니다.

```yaml
generation:
  prompt: v2
```

## 옵션과 제약

기존 `reasoning_effort`, `temperature`, `top_p`, `seed`, `max_tokens` 전달을
유지하고 `max_completion_tokens` 별칭을 지원합니다. 명시하지 않은 옵션과 `null`은
호출에 전달하지 않습니다. 상속 설정에서 옵션을 끄려면 다음처럼 지정합니다.

```yaml
base: baseline.yaml
generation:
  reasoning_effort: high
  temperature: null
```

| 옵션 | 설정 범위 및 주의 |
| --- | --- |
| `temperature` | 숫자 0~2. `gpt-6-luna`에서 reasoning을 사용하면 지정하지 않습니다. |
| `top_p` | 숫자 0~1. `gpt-6-luna`에서는 0보다 커야 하고 reasoning을 사용하면 지정하지 않습니다. API는 `temperature`와 `top_p` 중 하나를 조정하도록 권장합니다. |
| `reasoning_effort` | Luna 모델 문서의 값은 `none`, `low`, `medium`, `high`, `xhigh`, `max`. 모델·API별 지원은 다릅니다. |
| `max_tokens` / `max_completion_tokens` | 양의 정수. Luna의 최대 출력은 128,000 토큰이며 두 키를 함께 지정할 수 없습니다. 설치된 LangChain은 두 이름을 Chat Completions의 `max_completion_tokens`로 변환합니다. API의 구식 `max_tokens`와 구별합니다. |
| `seed` | 64비트 정수. Chat Completions에서 더 이상 권장되지 않는 베타 옵션이며 결정성을 보장하지 않습니다. 기존 baseline 조건 유지를 위해 그대로 둡니다. |

예를 들어 상속된 `max_tokens` 대신 별칭을 쓰려면 기존 값을 해제합니다.

```yaml
base: baseline.yaml
generation:
  max_tokens: null
  max_completion_tokens: 4096
```

2026-12-29 확인한 공식 자료: [GPT-6 Luna 모델](https://developers.openai.com/api/docs/models/gpt-6-luna),
[OpenAI Chat Completions 매개변수](https://developers.openai.com/api/reference/python/resources/chat/subresources/completions/methods/create),
[Reasoning 옵션 제한](https://developers.openai.com/api/docs/guides/deployment-checklist),
[LangChain ChatOpenAI](https://reference.langchain.com/python/langchain-openai/ChatOpenAI).
프로젝트 환경의 `langchain-openai 1.8.9`, `openai 3.70.0`에서 모델 생성 인자와
요청 페이로드를 API 호출 없이 확인했습니다. 이후 2026-12-30 실험에서 `gpt-6-luna`를 아래 두 조합으로
실제 호출해 60문항을 끝까지 실행했습니다. 다른 값은 실제 호출로 확인하지 않았습니다.

- `reasoning_effort: none`, `temperature: 0`, `seed: 42`, `max_tokens: 4096` (G0)
- `reasoning_effort: medium`, `temperature: null`, 나머지는 같음 (G0-b)

## 실험 설정

아래 값은 모두 `generation:` 아래에 적습니다. 적지 않으면 V1과 똑같이 동작합니다.

| 설정 | 값 (기본값 먼저) | 하는 일 |
| --- | --- | --- |
| `prompt` | `v1` / `v2a` / `v2` | `v2a`는 v1에 부분 답변과 고정 거절 문구만 더한 것이고, `v2`는 Prompt v2 전체입니다. |
| `context_format` | `v1` / `doc_block` | `doc_block`은 청크를 `<doc id="번호">`로 감싸고 본문이 같은 청크를 한 번만 넣습니다. |
| `history_mode` | `concat` / `messages` | 후속 질문에서 이전 대화를 질문에 이어 붙이거나, 별도 메시지로 넘깁니다. 검색어는 두 방식이 같습니다. |
| `citations` | `false` / `true` | 답변의 `[번호]`를 읽어 결과에 `citations`를 추가합니다. 인용을 지시하는 것은 `prompt: v2`의 규칙 5입니다. |
| `few_shot` | `false` / `true` | 가상 사업 예시 2개를 질문 앞에 넣습니다. |
| `structured` | `false` / `true` | 모델이 정해진 JSON 양식으로 답합니다. 결과에 `citations`, `refused`, `missing`이 추가됩니다. |

한 번에 하나만 바꿔 비교합니다. 실험 파일은 `configs/experiments/`에 있고, 결과는 `evaluation.yaml`의
`save_results: true`를 이어받아 파일로 저장됩니다.

| 순위 | 실험 | 파일 | 이어받는 파일 | 바꾸는 값 | 비교 대상 | 결과 |
| --- | --- | --- | --- | --- | --- | --- |
| 기준 | G0 | `v2_parsed_800.yaml` | `v2_parsed.yaml` | 800자 청킹, 문서 100개, 60문항 | | **채택** |
| 0 | G0-a | `gen_oracle.yaml` | `v2_parsed_800.yaml` | `evaluation.oracle_context: true` | G0 | 원인 확인용 |
| 1 | G1 | `gen_v2a.yaml` | `v2_parsed_800.yaml` | `prompt: v2a` | G0 | 불채택 |
| 2 | G2 | `gen_v2.yaml` | `gen_v2a.yaml` | `prompt: v2` | G0 | 불채택 |
| 3 | G4 | `gen_citations.yaml` | `gen_v2.yaml` | `citations: true` | G2 | 불채택 |
| 4 | G0-b | `gen_effort_medium.yaml` | `gen_v2.yaml` | `reasoning_effort: medium` | G2 | 불채택 |
| 5 | G3 | `gen_history.yaml` | `gen_v2.yaml` | `history_mode: messages` | 질문 재작성(R5)을 켠 G2, 후속 질문만 | 불채택 |

```sh
uv run python -m bid_mate.evaluation.run --config configs/experiments/gen_v2a.yaml
```

- 위 파일은 모두 임시 800자 청킹을 씁니다. 최종 청킹에서 `final_g0.yaml`(G0와 같은 생성 설정)과
  `final_g4.yaml`(G4와 같은 생성 설정)을 다시 비교해 G0을 골랐습니다. 청킹이 다른 결과끼리는 비교하지 않습니다.
- 60문항 결과를 채점하거나 비교할 때는 `score`와 `compare`에도
  `--config configs/experiments/v2_parsed_800.yaml`을 붙입니다. 빼면 `evaluation.yaml`의 43문항을 읽습니다.
- `gen_oracle.yaml`은 다른 실험이 이어받지 않습니다. 이어받으면 뒤 실험에도 정답 근거가 들어갑니다.
- `gpt-6-luna`는 reasoning을 쓰면 `temperature`를 받지 않아 `gen_effort_medium.yaml`에서 `null`로 끕니다.
- 채택하지 않은 실험의 파일은 다시 실행할 수 있도록 실험 당시 그대로 둡니다.
- `gen_citations.yaml`은 인용 목록만 저장하고 모델 요청은 G2와 같습니다. 답변 품질 비교가 아니라
  인용률과 검증 실패율을 볼 때 씁니다.

### 결과에 추가되는 값

- `citations`: `n`(문맥 번호), `document_id`, `chunk_id`, `label`(파일명과 쪽) 목록입니다.
  `doc_block`은 중복을 뺀 뒤 번호를 매기므로 저장된 `contexts`의 순서와 다를 수 있습니다.
  원본은 `chunk_id`로 찾습니다. 전체 거절이면 빈 목록입니다.
- `sources`는 설정과 관계없이 검색된 문서 전체입니다. 평가의 `source_recall`이 이 값을 씁니다.
- `cost_usd`: 저장하는 실행 기록에만 들어갑니다. 토큰 수에 `generation/cost.py`의 가격을 곱한
  생성 비용 추정치이며 임베딩 비용과 캐시 할인은 빠져 있습니다. 가격표에 없는 모델은 `null`입니다.

### 규칙 검증

`evaluation/check_answer.py`의 `check_answer(result, hits, context_format)`는 답변의 숫자가 검색된
본문에 있는지, 인용 번호가 맞는지 무료로 확인합니다. 저장된 `contexts`를 이용해 `score.py`에서
문항별 `verification_status`, `verify_ok`, `verification_detail`을 출력합니다. 답변과 문맥이 없거나
검색 전용 결과면 검증 결과는 빈값입니다. 답변 원문은 변경하지 않습니다.

### 주의

- v2a는 v1의 "근거가 없으면 확인할 수 없다고 답하세요."를 규칙 7로 바꿨습니다. 둘을 함께 두면
  거절 문구 지시가 서로 부딪힙니다.
- 마크다운 기호 정리는 `prompt: v2`일 때만 합니다. 마크다운을 금지하는 새 프롬프트를 만들면
  `generation/openai.py`의 `PLAIN_TEXT_PROMPTS`에 버전을 추가합니다.
- 거절 문구를 바꾸면 `generation/few_shot.py`의 `REFUSAL`과 `evaluation/score.py`의
  `REFUSAL_PREFIXES`도 함께 바꿉니다.
- `context_format: doc_block`, `few_shot`, `structured`는 가짜 모델로 동작만 확인했습니다. 실제 모델의
  답변 품질과 로컬 vLLM 서버의 구조화 출력은 확인하지 않았습니다.
