"""핵심 항목의 값, 조건 및 응답 내 대응 관계를 채점합니다."""

import re
import unicodedata
from collections.abc import Iterator
from datetime import date
from decimal import Decimal
from typing import Any

NUMBER = r"[+-]?(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]+)?"
KOREAN_NUMBER = (
    r"스무|스물|쉰|열|하나|둘|셋|넷|한|두|세|네|다섯|여섯|일곱|여덟|아홉"
    r"|[영공일이삼사오육칠팔구십백천]+"
)
COUNT_WORDS = dict(
    zip(
        [
            "하나",
            "둘",
            "셋",
            "넷",
            "다섯",
            "여섯",
            "일곱",
            "여덟",
            "아홉",
            "열",
            "스무",
            "스물",
            "쉰",
            "한",
            "두",
            "세",
            "네",
        ],
        (1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 20, 20, 50, 1, 2, 3, 4),
        strict=True,
    )
)
DIGITS = dict(zip("영일이삼사오육칠팔구", range(10), strict=True)) | {"공": 0}
SMALL_UNITS = {"십": 10, "백": 100, "천": 1000}
AMOUNT_PART = rf"(?:{NUMBER}[십백천]?|[영공일이삼사오육칠팔구십백천]+)"
MONEY_BODY = (
    rf"(?:(?:{AMOUNT_PART}\s*)?조\s*)?"
    rf"(?:(?:{AMOUNT_PART}\s*)?억\s*)?"
    rf"(?:(?:{AMOUNT_PART}\s*|백\s*|천\s*)?만\s*)?"
    rf"(?:{AMOUNT_PART}\s*|백\s*|천\s*)?"
)
UNIT = (
    r"퍼센트\s*포인트|%\s*p|퍼센트|프로|%|개월|달(?!러)|년|해(?!당)|주|일|"
    r"곳|개|부|매|대|명|인|업체|회사|사(?!분기)|세트|set|점"
)
DATE = (
    r"[0-9]{4}(?:\s*년\s*[0-9]{1,2}\s*월(?:\s*[0-9]{1,2}\s*일)?"
    r"|\s*[-./]\s*[0-9]{1,2}(?:\s*[-./]\s*[0-9]{1,2})?)"
)
TOKEN = re.compile(
    rf"(?<![a-z0-9_.,])(?P<date>{DATE})(?![0-9]|\s*[-./]\s*[0-9])"
    rf"|(?<![a-z0-9_.,])(?P<money>{MONEY_BODY}원)(?![a-z0-9_])"
    rf"|(?<![a-z0-9_.,])(?P<number>{NUMBER}|{KOREAN_NUMBER})\s*(?P<unit>{UNIT})?"
    r"(?![a-z0-9_]|[.,][0-9])"
)
AMOUNT_COMPONENT = re.compile(rf"({AMOUNT_PART}|백|천)?\s*([조억만])")
UPPER = r"이하|이내|범위\s*내|내|까지|(?:을|를)?\s*(?:초과하지|넘지)\s*않"
LOWER = r"이상|(?:을|를)?\s*하한(?:으로)?|미만(?:은|인\s*업체는)?\s*(?:불가|제외)"
SUFFIX = re.compile(
    rf"^\s*(?:간\s*)?(?:(?P<lower>{LOWER})|(?P<upper>{UPPER})"
    r"|(?P<greater>초과|이후)|(?P<less>미만|이전))"
)
PREFIX = re.compile(r"(최소(?:\s*지분율\s*[은이가:]?)?|최대|적어도|많아야)\s*$")
NEGATIVE = re.compile(
    r"^(?:\s*(?:[시도군구]\s*)?(?:인지는|인지|은|는|이|가|을|를|도|인\s*것은))?\s*"
    r"(?:(?:되|하)(?:는|ㄴ)?\s*(?:것|건)(?:은|이|가)?\s*(?:아니|아닙)|"
    r"(?:되|하)지\s*않|"
    r"아니|아닙|않|못|불가|금지|제외|별도|틀렸|맞지\s*않|"
    r"(?:하|되)지\s*않|(?:확인|명시|기재|허용)\s*(?:할\s*수\s*없|되지\s*않|불가))"
)
NEGATIVE_PREFIX = re.compile(r"(?:아닌|제외한|빼고|부정한)\s*$")
APPROX_PREFIX = re.compile(r"(?<![가-힣])(?:대략|약)\s*$")
APPROX_SUFFIX = re.compile(r"^\s*(?:정도|가량|내외|전후)")
UNCERTAIN = re.compile(r"^\s*(?:[~∼–]|또는)")
VAT = re.compile(r"(?:부가가치세|부가세|vat|v\.a\.t\.?)(?:\s*\((?:vat|v\.a\.t\.?)\))?")
INCLUSION_SUFFIX = (
    r"\s*(?:을|를|이|가|는|은)?\s*(?P<op>미포함|포함|제외|별도)"
    r"(?P<negative>\s*(?:하지|되지)\s*않)?"
)
VAT_CONDITION = re.compile(VAT.pattern + INCLUSION_SUFFIX)
INCLUSION_OPTION = re.compile(r"(?P<subject>.+?)" + INCLUSION_SUFFIX)
SENTENCE_BREAK = re.compile(r"(?<=[.!?。;])\s+|\n(?=\s*(?:[-+]\s|\d+[.)]\s|#))")
UNITS = {
    "%": ("ratio", 1),
    "퍼센트": ("ratio", 1),
    "프로": ("ratio", 1),
    "%p": ("percentage_points", 1),
    "퍼센트포인트": ("percentage_points", 1),
    "년": ("months", 12),
    "해": ("months", 12),
    "개월": ("months", 1),
    "달": ("months", 1),
    "주": ("days", 7),
    "일": ("days", 1),
    "명": ("people", 1),
    "인": ("people", 1),
    "set": ("세트", 1),
}


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).casefold().replace("−", "-")
    text = re.sub(
        r"【[^】]*】|(?m:^[ \t]*(?:\*\*)?출처(?:\*\*)?\s*[:：][^\n]*)", "", text
    )
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"\*{1,3}|`+|(?<!\w)_{1,2}|_{1,2}(?!\w)", "", text)
    # 날짜 구분자 뒤 공백이 문장 경계로 해석되지 않게 합니다.
    text = re.sub(DATE, lambda match: re.sub(r"\s+", "", match[0]), text)
    return re.sub(r"[^\S\n]+", " ", text).strip()


def _number(text: str) -> Decimal:
    if re.search(r"[0-9]", text):
        if text[-1] in SMALL_UNITS:
            return Decimal(text[:-1].replace(",", "")) * SMALL_UNITS[text[-1]]
        return Decimal(text.replace(",", ""))
    if text in COUNT_WORDS:
        return Decimal(COUNT_WORDS[text])
    if all(char in DIGITS for char in text):
        return Decimal("".join(str(DIGITS[char]) for char in text))
    total, digit = 0, 0
    for char in text:
        if char in SMALL_UNITS:
            total += (digit or 1) * SMALL_UNITS[char]
            digit = 0
        else:
            digit = DIGITS[char]
    return Decimal(total + digit)


def _token_value(match: re.Match[str]) -> tuple[str, Any] | None:
    if match["date"]:
        parts = tuple(map(int, re.findall(r"[0-9]+", match["date"])))
        try:
            date(*parts) if len(parts) == 3 else date(*parts, 1)
        except ValueError:
            return None
        return "date", parts
    if match["money"]:
        amount = match["money"][:-1].strip()
        if not amount:
            return None
        sign = -1 if amount.startswith("-") else 1
        amount = amount.removeprefix("-").removeprefix("+")
        if "+" in amount or "-" in amount:
            return None
        factors = {"조": 10**12, "억": 10**8, "만": 10**4}
        components = list(AMOUNT_COMPONENT.finditer(amount))
        total = sum(_number(part[1] or "일") * factors[part[2]] for part in components)
        remainder = amount[components[-1].end() :].strip() if components else amount
        return "money", sign * (total + (_number(remainder) if remainder else 0))
    unit = match["unit"]
    if not unit and not re.search(r"[0-9]", match["number"]):
        return None
    unit = unit.replace(" ", "") if unit else None
    kind, factor = UNITS.get(unit, (unit or "number", 1))
    return kind, _number(match["number"]) * factor


def _condition(text: str, start: int, end: int, kind: str) -> tuple[str, int, int]:
    before, after = text[:start], text[end:]
    approximation = APPROX_PREFIX.search(before)
    if approximation:
        before = before[: approximation.start()]
        start = approximation.start()
    prefix, suffix = PREFIX.search(before), SUFFIX.match(after)
    operator = prefix[1] if prefix else ""
    bound = (
        "lower"
        if operator.startswith(("최소", "적어도"))
        else "upper"
        if prefix
        else ""
    )
    # 날짜 뒤의 '까지'는 달력상의 종료일 표현이고 수량 상한과는 구분합니다.
    suffix_bound = (
        "exact"
        if kind == "date" and suffix and suffix[0].strip() == "까지"
        else suffix.lastgroup
        if suffix
        else ""
    )
    if prefix and suffix and bound != suffix_bound:
        bound = "uncertain"
    else:
        bound = bound or suffix_bound or "exact"
    start = prefix.start() if prefix else start
    end += suffix.end() if suffix else 0
    tail = text[end:]
    negated_endpoint = kind == "date" and re.match(
        r"\s*(?:에|로)?\s*(?:종료|만료)(?:하지|되지)\s*않", tail
    )
    if NEGATIVE.match(tail) or NEGATIVE_PREFIX.search(text[:start]) or negated_endpoint:
        bound = "negative"
    elif (
        UNCERTAIN.match(tail)
        or re.search(r"(?:[~∼–]|\s-\s)\s*$", before)
        or re.match(r"^[-~∼–]\s*[0-9]", tail)
    ):
        bound = "uncertain"
    elif approximation or APPROX_SUFFIX.match(tail):
        bound = f"approx_{bound}"
        if approximation_suffix := APPROX_SUFFIX.match(tail):
            end += approximation_suffix.end()
    return bound, start, end


def _inclusion_operator(match: re.Match[str], text: str) -> str:
    if NEGATIVE.match(text[match.end() :]) or NEGATIVE_PREFIX.search(
        text[: match.start()]
    ):
        return "negative"
    included = (match["op"] == "포함") != bool(match["negative"])
    return "included" if included else "excluded"


def _typed_values(text: str) -> Iterator[tuple[tuple[str, Any, str], int, int]]:
    for match in TOKEN.finditer(text):
        value = _token_value(match)
        if value is not None:
            condition, start, end = _condition(text, *match.span(), value[0])
            yield (*value, condition), start, end
    for match in VAT_CONDITION.finditer(text):
        operator = _inclusion_operator(match, text)
        yield ("vat", operator, "exact"), *match.span()


def _score_option(
    option: str, segments: list[str], allowed_approximations: set[tuple[str, Any, str]]
) -> str:
    token = TOKEN.fullmatch(option)
    if token and token["date"] and _token_value(token) is None:
        return "incorrect"
    typed = next(
        (
            value
            for value, start, end in _typed_values(option)
            if start == 0 and end == len(option)
        ),
        None,
    )
    if typed is not None:
        matches, conflicts, uncertain = False, False, False
        for segment in segments:
            for value, _, _ in _typed_values(segment):
                if (
                    value == typed
                    or (
                        value in allowed_approximations
                        and value[:2] == typed[:2]
                        and value[2] == f"approx_{typed[2]}"
                    )
                    or (
                        typed[2] == value[2] == "exact"
                        and value[:2] == ("money", typed[1])
                        and typed[0] == "number"
                    )
                ):
                    matches = True
                elif value[0] == typed[0] and (
                    value[2] == "uncertain" or value[2].startswith("approx_")
                ):
                    uncertain = True
                elif value[0] == typed[0]:
                    conflicts = True
        if matches and not conflicts and not uncertain:
            return "correct"
        return "review" if uncertain or (matches and conflicts) else "incorrect"

    inclusion = INCLUSION_OPTION.fullmatch(option)
    if inclusion:
        subject = r"\s*".join(map(re.escape, inclusion["subject"].replace(" ", "")))
        pattern = re.compile(subject + INCLUSION_SUFFIX)
        expected = _inclusion_operator(inclusion, option)
        operators = {
            _inclusion_operator(match, segment)
            for segment in segments
            for match in pattern.finditer(segment)
        }
        if expected in operators:
            return "correct" if operators == {expected} else "review"
        return "incorrect"

    # 자유 텍스트 대체 표현은 단어 내부의 공백 차이를 허용하되 숫자끼리는 합치지 않습니다.
    parts = re.findall(r"[0-9]+|[^\s0-9]", option)
    if not parts:
        return "incorrect"
    pattern = r"(?<![0-9])" if parts[0].isdigit() else ""
    pattern += r"\s*".join(map(re.escape, parts))
    pattern += r"(?![0-9])" if parts[-1].isdigit() else ""
    matched, negated, uncertain = False, False, False
    for segment in segments:
        for match in re.finditer(pattern, segment):
            tail = segment[match.end() :]
            if NEGATIVE.match(tail) or NEGATIVE_PREFIX.search(segment[: match.start()]):
                negated = True
            elif UNCERTAIN.match(tail) or APPROX_SUFFIX.match(tail):
                uncertain = True
            else:
                matched = True
    if uncertain or (matched and negated):
        return "review"
    return "correct" if matched else "incorrect"


def _segments(response: str) -> list[str]:
    """표는 행의 대상과 열 이름을 같은 비교 구간에 유지합니다."""
    prose, segments, header = [], [], []
    for line in response.splitlines():
        if not line.strip().startswith("|"):
            if header:
                header = []
                prose.append("; ")
            prose.append(line)
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if all(re.fullmatch(r"[:\-\s]+", cell) for cell in cells):
            continue
        if not header:
            header = cells
            continue
        if len(cells) == len(header):
            for column, value in zip(header[1:], cells[1:], strict=True):
                segments.append(f"{cells[0]} {column}: {value}")
                if cells[0] and column:
                    segments.append(f"{column} {cells[0]}: {value}")
    return segments + [
        s.strip() for s in SENTENCE_BREAK.split("\n".join(prose)) if s.strip()
    ]


FIELD_ALIASES = {
    "금액": (
        "사업예산",
        "사업비",
        "사업금액",
        "사업 예산",
        "사업 비용",
        "사업 금액",
        "용역비",
        "예산",
    ),
    "증명": ("직접생산확인증명서", "직접생산 확인증명서"),
    "기산점": ("시작일", "기산일", "착수일"),
    "종료": ("종료일", "종료 시점", "종료일자", "만료일"),
    "부가세": ("vat", "부가가치세", "v.a.t"),
}
REPORT_FIELD = re.compile(r"(.+?)(착수|중간|최종)(?:보고서)?$")
REPORT_NAME = re.compile(r"(?:착수|중간|최종)\s*보고서")
UNAVAILABLE = re.compile(
    r"(?:확인|파악|특정)\s*(?:할\s*)?수\s*없"
    r"|(?:제공|기재|명시|제시)(?:되|되어\s*있)지\s*않|확인\s*불[가능]"
)


def _compact(text: str) -> str:
    return re.sub(r"\s+", "", text)


def _indexed_subjects(
    kinds: dict[str, set[str]],
    options_by_key: dict[str, list[str]],
    reference: str,
    question: str,
) -> dict[str, tuple[str, ...]]:
    """번호형 항목은 모범 답안에서 값과 명시적으로 연결된 문서명을 사용합니다."""
    documents = re.findall(r"\b(d[0-9]+)\s*[「『]\s*([^」』]+)", question)
    subject_segments = []
    for segment in _segments(reference):
        label, separator, body = segment.lstrip(" -+").partition(":")
        if separator and len(label) >= 4:
            subject_segments.append((label.strip(), body))
    subjects = {}
    for key, options in options_by_key.items():
        if not re.fullmatch(r"[^0-9]+[0-9]+", key) or not kinds[key]:
            continue
        matches = {
            label
            for label, body in subject_segments
            if any(
                _score_option(option, [body], set()) == "correct" for option in options
            )
        }
        if len(matches) == 1:
            label = _compact(matches.pop())
            ids = [doc_id for doc_id, title in documents if _compact(title) in label]
            subjects[key] = (label, *ids)
    return subjects


def _subject_matches(segment: str, subjects: tuple[str, ...]) -> bool:
    compact = _compact(segment)
    return any(
        re.search(rf"(?<![a-z0-9]){re.escape(subject)}(?![a-z0-9])", segment)
        if re.fullmatch(r"d[0-9]+", subject)
        else subject in compact
        for subject in subjects
    )


def _field_scopes(
    segments: list[str], keys: list[str], indexed_subjects: dict[str, tuple[str, ...]]
):
    aliases = {key: key for key in keys}
    for key in keys:
        aliases.update(
            {alias: key for alias in FIELD_ALIASES.get(key, ()) if alias not in keys}
        )
        if "_" in key:
            subject, attribute = key.split("_", 1)
            if (
                subject not in keys
                and sum(k.startswith(subject + "_") for k in keys) == 1
            ):
                aliases[subject] = key
            aliases[f"{subject} {attribute}"] = key
    choices = sorted(aliases, key=len, reverse=True)
    pattern = re.compile(
        r"(?<![a-z0-9_])(?:" + "|".join(map(re.escape, choices)) + r")(?![a-z0-9_])"
    )
    scoped: dict[str, list[str]] = {key: [] for key in keys}
    unscoped = []
    unresolved = set()
    previous_certificate = False
    report_fields = {
        key: match.groups() for key in keys if (match := REPORT_FIELD.fullmatch(key))
    }
    for segment in segments:
        # 공통 서술어가 둘 이상의 대상을 함께 수식할 때 절 전체를 보존합니다.
        shared = re.search(
            r"(?P<a>[가-힣a-z0-9_]+)\s*(?:과|와|및)\s*"
            r"(?P<b>[가-힣a-z0-9_]+?)(?:은|는|이|가)?\s+모두\s+"
            r"(?:불허|금지|불가|허용)",
            segment,
        )
        if shared:
            for subject in (shared["a"], shared["b"]):
                if subject in scoped:
                    scoped[subject].append(segment)

        # '2차 사업은 1차 사업 완료일부터'의 1차는 주어가 아닌 기산점입니다.
        stage_fields = {
            key: match.groups()
            for key in keys
            if (
                match := re.fullmatch(
                    r"([0-9]+차)(기간|시스템|데이터|sw|출력양식)", key
                )
            )
        }
        if stage_fields:
            for clause in re.split(r"[,;]\s*", segment):
                stage = re.match(
                    r"^(?:(?:기간|사업 내용)\s+)?(?P<stage>[0-9]+차)\s*사업"
                    r"(?P<label>\s+기간|\s+사업 내용|은|는)\s*:?\s*(?P<body>.*)$",
                    clause.strip(),
                )
                if stage:
                    label = stage["label"].strip()
                    for key, (name, attribute) in stage_fields.items():
                        if name != stage["stage"]:
                            continue
                        if label == "기간" and attribute != "기간":
                            continue
                        if label == "사업 내용" and attribute == "기간":
                            continue
                        scoped[key].append(stage["body"])
                if "전체기간" in scoped and re.search(r"(?:전체\s*)?사업기간", clause):
                    scoped["전체기간"].append(clause)
        markers = []
        for marker in pattern.finditer(segment):
            if not markers or aliases[markers[-1][0]] != aliases[marker[0]]:
                markers.append(marker)
        current_keys = {aliases[marker[0]] for marker in markers}
        if not markers:
            unscoped.append(segment)
            if previous_certificate and re.match(
                r"^(?:[-+]\s*)?세부\s*품명(?:번호)?(?:은|는|:)", segment
            ):
                scoped["증명"].append(segment)
                current_keys.add("증명")
        else:
            unscoped.append(segment[: markers[0].start()])
        for index, marker in enumerate(markers):
            end = (
                markers[index + 1].start() if index + 1 < len(markers) else len(segment)
            )
            scoped[aliases[marker[0]]].append(segment[marker.start() : end])
        previous_certificate = current_keys == {"증명"} and (
            previous_certificate
            or re.search(r"직접생산\s*확인\s*증명서", segment) is not None
        )

        if "부터" in segment and "기산점" in scoped:
            scoped["기산점"].extend(
                match[0] for match in re.finditer(r"[^,;.!?\n]+?부터", segment)
            )
        if "종료" in scoped:
            for match in TOKEN.finditer(segment):
                if match["date"] and re.match(
                    r"\s*(?:까지|(?:에|로|에서)\s*)?(?:종료|만료)|\s*까지",
                    segment[match.end() :],
                ):
                    scoped["종료"].append(segment[match.start() :])

        matched_subjects = [
            key
            for key, subjects in indexed_subjects.items()
            if _subject_matches(segment, subjects)
        ]
        if len(matched_subjects) == 1:
            key = matched_subjects[0]
            scoped[key].append(segment)
            if UNAVAILABLE.search(segment):
                unresolved.add(key)

        matched_reports = {
            key: kind
            for key, (subject, kind) in report_fields.items()
            if _subject_matches(segment, (subject,))
        }
        if len({report_fields[key][0] for key in matched_reports}) == 1:
            report_markers = list(REPORT_NAME.finditer(segment))
            for key, kind in matched_reports.items():
                for index, marker in enumerate(report_markers):
                    if not marker[0].startswith(kind):
                        continue
                    end = (
                        report_markers[index + 1].start()
                        if index + 1 < len(report_markers)
                        else len(segment)
                    )
                    clause = segment[marker.start() : end]
                    scoped[key].append(clause)
                    if UNAVAILABLE.search(clause):
                        unresolved.add(key)
                if not report_markers and UNAVAILABLE.search(segment):
                    unresolved.add(key)
    return scoped, unscoped, unresolved


def score_key_fields(
    key_fields: Any,
    response: Any,
    *,
    question_type: Any = None,
    reference: Any = None,
    question: Any = None,
    include_details: bool = False,
) -> dict[str, Any]:
    """세미콜론 AND, 파이프 OR를 유지하며 모호한 값은 별도로 기록합니다."""
    fields = []
    labels = {}
    if isinstance(key_fields, str):
        for field in key_fields.split(";"):
            label, delimiter, value = field.partition("=")
            options = [
                _normalize(option) for option in value.split("|") if option.strip()
            ]
            key = _normalize(label)
            if delimiter and key and options:
                fields.append((key, options))
                labels[key] = label.strip()

    empty = {"key_field_match": None, "key_field_recall": None, "key_field_review": []}
    details = []
    if include_details:
        empty["key_field_details"] = details
    if not fields:
        return empty

    kinds = {
        key: {value[0] for option in options for value, _, _ in _typed_values(option)}
        for key, options in fields
    }
    reference_text = _normalize(reference) if isinstance(reference, str) else ""
    question_text = _normalize(question) if isinstance(question, str) else ""
    subjects = _indexed_subjects(kinds, dict(fields), reference_text, question_text)
    keys = [key for key, _ in fields]
    segments = _segments(_normalize(response)) if isinstance(response, str) else []
    scopes, unscoped, unresolved = _field_scopes(segments, keys, subjects)
    reference_segments = _segments(reference_text)
    reference_scopes, _, _ = _field_scopes(reference_segments, keys, subjects)
    results = []
    review = []
    comparison = isinstance(question_type, str) and "비교" in question_type
    for key, options in fields:
        target_bound = (
            comparison
            or "_" in key
            or bool(REPORT_FIELD.fullmatch(key))
            or bool(re.fullmatch(r"d[0-9]+|.*[0-9]+", key) and kinds[key])
            or bool(
                kinds[key]
                and any(kinds[key] & kinds[other] for other in kinds if other != key)
            )
        )
        candidates = scopes[key] or (unscoped if target_bound else segments)
        reference_candidates = reference_scopes[key] or (
            reference_segments if len(fields) == 1 else []
        )
        allowed_approximations = {
            value
            for segment in reference_candidates
            for value, _, _ in _typed_values(segment)
            if value[2].startswith("approx_")
        }
        outcomes = [
            _score_option(option, candidates, allowed_approximations)
            for option in options
        ]
        unsupported_target = key in unresolved and not any(
            value[0] in kinds[key] and value[2] not in ("negative", "uncertain")
            for segment in scopes[key]
            for value, _, _ in _typed_values(segment)
        )
        if "correct" in outcomes and (scopes[key] or not target_bound):
            results.append(True)
            status, reason = "correct", "accepted_expression_matched"
        elif (
            "review" in outcomes
            or ("correct" in outcomes and target_bound)
            or unsupported_target
        ):
            review.append(labels[key])
            status = "review"
            reason = (
                "unresolved_target"
                if "correct" in outcomes and target_bound and not scopes[key]
                else "insufficient_target_evidence"
                if unsupported_target
                else "ambiguous_or_conflicting_evidence"
            )
        else:
            results.append(False)
            status, reason = "incorrect", "no_accepted_expression_in_scope"
        if include_details:
            details.append(
                {
                    "field": labels[key],
                    "status": status,
                    "reason": reason,
                    "matched_options": [
                        option
                        for option, outcome in zip(options, outcomes, strict=True)
                        if outcome == "correct"
                    ],
                    "scope": "labeled"
                    if scopes[key]
                    else "unlabeled"
                    if target_bound
                    else "response",
                }
            )
    return {
        **empty,
        "key_field_match": False if False in results else None if review else True,
        "key_field_recall": None if review else sum(results) / len(fields),
        "key_field_review": review,
    }
