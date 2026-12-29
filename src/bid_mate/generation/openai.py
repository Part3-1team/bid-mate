"""검색 결과를 근거로 답변을 생성합니다."""

import math
import re
import time
from typing import Any

import yaml
from langchain_core.language_models import BaseChatModel
from langchain_core.prompts import ChatPromptTemplate
from langchain_openai import ChatOpenAI

from bid_mate.config import ROOT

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


def generate_answer(
    question: str,
    hits: list[dict[str, Any]],
    config: dict[str, Any],
    llm: BaseChatModel | None = None,
) -> dict[str, Any]:
    """답변, 출처, 토큰 사용량, 생성 시간을 반환합니다."""
    if not hits:
        return {
            "answer": "검색 결과가 없어 확인할 수 없습니다.",
            "sources": [],
            "usage": {},
            "seconds": 0.0,
        }

    generation = config["generation"]
    prompt = load_prompt(generation.get("prompt", DEFAULT_PROMPT))
    if llm is None:
        llm = _create_llm(generation)

    started = time.perf_counter()
    response = (prompt | llm).invoke(
        {"context": _format_context(hits), "question": question}
    )
    elapsed = time.perf_counter() - started

    answer = str(response.text).strip()
    if not answer:
        raise ValueError("모델이 빈 답변을 반환했습니다.")

    return {
        "answer": answer,
        "sources": list(dict.fromkeys(_source_label(hit) for hit in hits)),
        "usage": dict(getattr(response, "usage_metadata", None) or {}),
        "seconds": round(elapsed, 2),
    }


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


def _source_label(hit: dict[str, Any]) -> str:
    """파일명과 페이지를 사람이 읽는 출처로 바꿉니다."""
    source = str(hit["metadata"].get("source", "문서명 확인 필요"))
    page = hit["metadata"].get("page")
    section = hit["metadata"].get("section")

    if isinstance(section, int) and source.lower().endswith(".hwp"):
        # 파싱 결과 DB의 HWP는 쪽 대신 구역(1부터) 단위입니다.
        location = f"HWP {section}번째 구역"
    elif isinstance(page, int) and source.lower().endswith(".hwp"):
        location = f"HWP 변환 PDF 기준 {page + 1}쪽"
    elif isinstance(page, int) and source.lower().endswith(".pdf"):
        location = f"PDF 뷰어 {page + 1}쪽"
    else:
        location = "위치 확인 필요"
    return f"{source}, {location}"


def _format_context(hits: list[dict[str, Any]]) -> str:
    return "\n\n".join(
        f"[{number}] 출처: {_source_label(hit)}\n{hit['text']}"
        for number, hit in enumerate(hits, 1)
    )
