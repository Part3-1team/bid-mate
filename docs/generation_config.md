# 생성 옵션과 프롬프트 관리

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
| `seed` | 64비트 정수. Chat Completions에서 더 이상 권장되지 않는 베타 옵션이며 결정성을 보장하지 않습니다. 기존 baseline 조건 유지를 위해 그대로 둡니다. Luna 모델별 지원은 실제 API 호출로 검증하지 않았습니다. |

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
요청 페이로드를 API 호출 없이 확인했습니다. 실제 모델·계정의 허용 설정과 결과는
별도 API 실험 전까지 검증되지 않았습니다.
