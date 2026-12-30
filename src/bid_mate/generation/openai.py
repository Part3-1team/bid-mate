"""검색 결과를 근거로 답변을 생성합니다."""

import math
import re
import time
import warnings
from typing import Any

import yaml
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage
from langchain_core.prompts import ChatPromptTemplate
from langchain_openai import ChatOpenAI
from pydantic import BaseModel, Field

from bid_mate.config import ROOT
from bid_mate.generation.citations import (
    build_citations,
    is_fixed_refusal,
    postprocess_answer,
    strip_citations,
)
from bid_mate.generation.context import (
    CONTEXT_FORMATS,
    build_context,
    dedup_hits,
    source_label,
)
from bid_mate.generation.few_shot import FEW_SHOT_EXAMPLES, REFUSAL

PROMPT_DIR = ROOT / "configs" / "prompts"
DEFAULT_PROMPT = "v1"
OPTION_NAMES = (
    "reasoning_effort",
    "temperature",
    "top_p",
    "seed",
    "max_tokens",
    "max_completion_tokens",
)
HISTORY_MODES = ("concat", "messages")
# 마크다운 기호를 쓰지 말라고 지시하는 프롬프트에서만 답변의 기호를 지웁니다.
PLAIN_TEXT_PROMPTS = ("v2",)


# generation.structured: true일 때 씁니다. 아래 설명은 모델에도 전달됩니다.
class RFPAnswer(BaseModel):
    """제안요청서 질문에 대한 답변 양식입니다."""

    answer: str = Field(description="사용자에게 보여 줄 답변. 문장 끝에 [번호] 인용")
    citations: list[int] = Field(description="답변 근거로 쓴 문서 번호 목록")
    refused: bool = Field(description="근거가 전혀 없어 답하지 못했으면 true")
    missing: list[str] = Field(description="질문 중 문서에서 못 찾은 항목")


def generation_features(generation: dict[str, Any]) -> dict[str, Any]:
    """문맥·대화·인용·few-shot·구조화 출력 설정을 읽습니다. 없으면 V1 동작입니다."""
    features = {}
    for key, allowed in (
        ("context_format", CONTEXT_FORMATS),
        ("history_mode", HISTORY_MODES),
    ):
        features[key] = generation.get(key, allowed[0])
        if features[key] not in allowed:
            raise ValueError(
                f"generation.{key}는 {', '.join(allowed)} 중 하나여야 합니다."
            )
    for key in ("citations", "few_shot", "structured"):
        features[key] = generation.get(key, False)
        if not isinstance(features[key], bool):
            raise ValueError(  # noqa: TRY004
                f"generation.{key}는 true 또는 false여야 합니다."
            )
    return features


def load_prompt(version: str = DEFAULT_PROMPT) -> ChatPromptTemplate:
    """버전 파일에서 system 및 human 템플릿을 읽고 변수 구성을 확인합니다."""
    if not isinstance(version, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", version):
        raise ValueError(
            "generation.prompt는 영문·숫자·하이픈·밑줄로 된 버전이어야 합니다."
        )
    path = PROMPT_DIR / f"{version}.yaml"
    try:
        content = path.read_text(encoding="utf-8")
    except FileNotFoundError as error:
        raise FileNotFoundError(f"프롬프트 파일을 찾을 수 없습니다: {path}") from error
    except (OSError, UnicodeError) as error:
        raise ValueError(f"프롬프트 파일을 읽을 수 없습니다: {path}") from error
    try:
        data = yaml.safe_load(content)
    except yaml.YAMLError as error:
        raise ValueError(f"프롬프트 YAML 형식이 잘못되었습니다: {path}") from error
    if not isinstance(data, dict) or set(data) != {"system", "human"}:
        raise ValueError(f"프롬프트에 system과 human 문자열이 필요합니다: {path}")
    if any(not isinstance(data[key], str) or not data[key].strip() for key in data):
        raise ValueError(f"프롬프트 system과 human은 빈 문자열일 수 없습니다: {path}")
    try:
        system = ChatPromptTemplate.from_messages([("system", data["system"])])
        human = ChatPromptTemplate.from_messages([("human", data["human"])])
    except (ValueError, TypeError) as error:
        raise ValueError(f"프롬프트 템플릿 형식이 잘못되었습니다: {path}") from error
    if system.input_variables or set(human.input_variables) != {"context", "question"}:
        raise ValueError(
            f"system에는 변수 없이, human에는 context와 question이 필요합니다: {path}"
        )
    return ChatPromptTemplate.from_messages(
        [("system", data["system"]), ("human", data["human"])]
    )


def _generation_options(generation: dict[str, Any]) -> dict[str, Any]:
    """명시된 옵션만 전달하고 명백한 값과 Luna 설정 충돌을 검사합니다."""
    options = {
        key: generation[key]
        for key in OPTION_NAMES
        if key in generation and generation[key] is not None
    }
    if "max_tokens" in options and "max_completion_tokens" in options:
        raise ValueError(
            "max_tokens와 max_completion_tokens는 함께 지정할 수 없습니다."
        )
    for key, lower, upper in (("temperature", 0, 2), ("top_p", 0, 1)):
        if key not in options:
            continue
        value = options[key]
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(value)
            or not lower <= value <= upper
        ):
            raise ValueError(
                f"generation.{key}는 {lower} 이상 {upper} 이하 숫자여야 합니다."
            )
    for key in ("max_tokens", "max_completion_tokens"):
        if key in options and (
            isinstance(options[key], bool)
            or not isinstance(options[key], int)
            or options[key] <= 0
        ):
            raise ValueError(f"generation.{key}는 양의 정수여야 합니다.")
    if "seed" in options and (
        isinstance(options["seed"], bool) or not isinstance(options["seed"], int)
    ):
        raise ValueError("generation.seed는 정수여야 합니다.")
    if "seed" in options and not -(2**63) <= options["seed"] < 2**63:
        raise ValueError("generation.seed는 64비트 정수 범위여야 합니다.")
    effort = options.get("reasoning_effort")
    if "reasoning_effort" in options and (
        not isinstance(effort, str)
        or effort not in {"none", "minimal", "low", "medium", "high", "xhigh", "max"}
    ):
        raise ValueError("generation.reasoning_effort 값을 확인하세요.")
    if generation.get("model") == "gpt-6-luna":
        if effort == "minimal":
            raise ValueError(
                "gpt-6-luna는 reasoning_effort: minimal을 지원하지 않습니다."
            )
        if effort != "none" and ({"temperature", "top_p"} & options.keys()):
            raise ValueError(
                "gpt-6-luna의 temperature/top_p는 reasoning_effort: none에서만 지정하세요."
            )
        if options.get("top_p") == 0:
            raise ValueError("gpt-6-luna의 top_p는 0보다 커야 합니다.")
        for key in ("max_tokens", "max_completion_tokens"):
            if key in options and options[key] > 128000:
                raise ValueError(f"gpt-6-luna의 {key}는 128000 이하여야 합니다.")
    return options


def build_prompt(
    question: str,
    context: str,
    *,
    version: str = DEFAULT_PROMPT,
    history: list[tuple[str, str]] | None = None,
    few_shot: bool = False,
    context_format: str = "v1",
) -> list[BaseMessage]:
    """모델에 보낼 메시지를 system → few-shot → 이전 대화 → 이번 질문 순서로 만듭니다."""
    template = load_prompt(version)
    system, human = template.format_messages(context=context, question=question)
    messages = [system]
    if few_shot:
        for example in FEW_SHOT_EXAMPLES:
            # 예시 문맥도 실제 질문과 같은 형식으로 만듭니다.
            _, example_human = template.format_messages(
                context=build_context(example["hits"], context_format),
                question=example["question"],
            )
            messages += [example_human, AIMessage(example["answer"])]
    for previous_question, previous_answer in history or []:
        # 이전 답변의 [번호]는 이번 문맥의 번호와 뜻이 달라 지웁니다.
        messages += [
            HumanMessage(previous_question),
            AIMessage(strip_citations(previous_answer)),
        ]
    messages.append(human)
    return messages


def generate_answer(
    question: str,
    hits: list[dict[str, Any]],
    config: dict[str, Any],
    llm: BaseChatModel | None = None,
    history: list[tuple[str, str]] | None = None,
) -> dict[str, Any]:
    """답변, 출처, 토큰 사용량, 생성 시간을 반환합니다.

    `citations` 설정을 켜면 `citations`를, `structured`를 켜면 `citations`,
    `refused`, `missing`을 결과에 추가합니다.
    """
    generation = config.get("generation", {})
    features = generation_features(generation)
    structured = features["structured"]
    if not hits:
        result = {
            "answer": "검색 결과가 없어 확인할 수 없습니다.",
            "sources": [],
            "usage": {},
            "seconds": 0.0,
        }
        if features["citations"] or structured:
            result["citations"] = []
        if structured:
            result.update(refused=True, missing=[])
        return result

    context_format = features["context_format"]
    # 문맥 번호와 인용 번호가 같도록 이 목록 하나만 씁니다.
    context_hits = dedup_hits(hits) if context_format == "doc_block" else hits
    version = generation.get("prompt", DEFAULT_PROMPT)
    messages = build_prompt(
        question,
        build_context(context_hits, context_format),
        version=version,
        history=history,
        few_shot=features["few_shot"],
        context_format=context_format,
    )
    if llm is None:
        llm = _create_llm(generation)

    started = time.perf_counter()
    parsed = None
    if structured:
        output = llm.with_structured_output(RFPAnswer, include_raw=True).invoke(
            messages
        )
        response, parsed = output["raw"], output["parsed"]
        if parsed is None:
            warnings.warn(
                "구조화 출력 형식이 깨져 모델의 원문을 답변으로 씁니다.", stacklevel=2
            )
    else:
        response = llm.invoke(messages)
    elapsed = time.perf_counter() - started

    if parsed is None:
        answer = str(response.text).strip()
    else:
        answer = REFUSAL if parsed.refused else parsed.answer.strip()
    if version in PLAIN_TEXT_PROMPTS:
        answer = postprocess_answer(answer)
    if not answer:
        raise ValueError("모델이 빈 답변을 반환했습니다.")

    result = {
        "answer": answer,
        # 평가의 source_recall이 쓰므로 중복 제거 전의 검색 결과 전체를 남깁니다.
        "sources": list(dict.fromkeys(source_label(hit) for hit in hits)),
        "usage": dict(getattr(response, "usage_metadata", None) or {}),
        "seconds": round(elapsed, 2),
    }
    if features["citations"] or structured:
        refused = is_fixed_refusal(answer)
        numbers = None if parsed is None else parsed.citations
        result["citations"] = (
            [] if refused else build_citations(context_hits, answer, numbers)
        )
        if structured:
            result["refused"] = refused
            result["missing"] = [] if parsed is None else parsed.missing
    return result


def _create_llm(generation: dict[str, Any]) -> ChatOpenAI:
    """설정의 provider에 맞는 대화 모델을 준비합니다."""
    provider = generation["provider"]
    if provider not in ("openai", "local"):
        raise ValueError(f"지원하지 않는 provider: {provider}")

    options = _generation_options(generation)
    if provider == "local":
        # vLLM 서버는 OpenAI와 같은 형식으로 요청을 받으므로 주소만 바꿉니다.
        options["base_url"] = generation["base_url"]
        # 실제 OpenAI 키를 로컬 서버로 보내지 않도록 임의의 값을 넣습니다.
        options["api_key"] = "EMPTY"
        # reasoning_effort는 OpenAI용이므로 빼고, Qwen3의 생각 과정은 아래 값으로 끕니다.
        options.pop("reasoning_effort", None)
        if "enable_thinking" in generation:
            options["extra_body"] = {
                "chat_template_kwargs": {
                    "enable_thinking": generation["enable_thinking"]
                }
            }
    return ChatOpenAI(model=generation["model"], **options)
