"""질문에 나온 사업명·기관명으로 대상 문서를 찾습니다(R3·R4).

문서 이름은 인덱스에 이미 있는 파일명(`기관_사업명.hwp`)을 씁니다. 문서를 잘못 고르면
정답을 아예 찾을 수 없으므로 이름이 분명히 맞을 때만 고르고, 애매하면 빈 목록을
반환해 전체 문서에서 검색하게 합니다. LLM은 쓰지 않습니다.

`find_with_short_names`(R8)는 '고려대 포털 사업'처럼 줄여 쓴 이름도 찾습니다. 위 방법으로
찾은 문서는 그대로 두고, 못 찾았을 때와 비교 질문의 나머지 사업을 찾을 때만 씁니다.
"""

import math
import re
import unicodedata
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from weakref import WeakKeyDictionary

from langchain_community.vectorstores import FAISS

# 질문에 사업명이 거의 그대로 나온 것으로 보는 비율입니다.
TITLE_ONLY = 0.8
# 기관명이 함께 나오면 사업명은 절반만 맞아도 됩니다(파일명이 잘리거나 줄여 쓴 경우).
TITLE_WITH_ORGANIZATION = 0.5
MIN_NAME_LENGTH = 4

EXTENSION = re.compile(r"\.(?:hwpx?|pdf)$", re.IGNORECASE)
# 사업명이 아닌 공고 표시와 연도입니다. 예: [재공고], (긴급), 2024년도
NOTICE = re.compile(r"\[[^\]]*\]|\([^)]*(?:공고|긴급|협상)[^)]*\)")
YEAR = re.compile(r"20\d\d(?:학년도|년도|년)")
LEGAL_FORM = re.compile(
    r"\((?:재|사|주|용역)\)|재단법인|사단법인|주식회사|입찰공고", re.IGNORECASE
)
NOT_NAME = re.compile(r"[^0-9a-z가-힣]")
# 질문에서 이름을 뺄 때 함께 빼는 말입니다. 예: 「사업명」 문서에서, 사업명의
QUOTED = re.compile(r"[「『\"“']([^」』\"”']+)[」』\"”']")
PARTICLE = r"(?:에서는|에서|에는|에|으로|로|의|은|는|이|가|을|를|과|와|및)"
AFTER_NAME = re.compile(rf"^(?:\s*문서)?{PARTICLE}?(?=\s|,|$)")
WORD_PARTICLE = re.compile(rf"{PARTICLE}$")

# 줄인 이름(R8): 어느 사업에나 붙는 말이라 문서를 가리는 근거로 세지 않습니다.
GENERIC_WORDS = frozenset({"사업", "용역", "공고", "문서", "과업", "시스템"})
# 1등 문서가 2등보다 이만큼 앞서야 고릅니다(단어 가중치 log(문서 수/나온 문서 수) 기준).
SHORT_NAME_MARGIN = 1.0
# 사업 이름이 끝나는 자리와, 이어서 다른 사업을 나열하는 자리입니다.
NAME_END = re.compile(r"(?:에서는|에서|에는|의|은|는|과|와|이랑|랑|하고)$|,$")
NAME_JOIN = re.compile(r"(?:과|와|이랑|랑|하고)$|,$")

Span = tuple[int, int]


@dataclass(frozen=True)
class DocumentName:
    document_id: str
    organization: str
    title: str


class DocumentMatcher:
    """문서 이름 목록에서 질문이 가리키는 문서를 찾습니다."""

    def __init__(self, document_ids: Iterable[str]) -> None:
        self.names = [parse_document_name(name) for name in sorted(set(document_ids))]
        counts = Counter(
            pair for name in self.names for pair in _letter_pairs(name.title)
        )
        # '시스템 구축'처럼 여러 사업명에 나오는 글자는 가볍게, 드문 글자는 무겁게 봅니다.
        self._weights = {
            pair: math.log(1 + len(self.names) / count)
            for pair, count in counts.items()
        }
        self._word_documents: dict[str, frozenset[int]] = {}

    def find(self, question: str) -> list[str]:
        """질문이 가리키는 문서 ID를 반환합니다. 없거나 애매하면 빈 목록입니다."""
        text = _normalize(question)
        organizations = self._find_organizations(text)
        found = []
        for name in self.names:
            needed = (
                TITLE_WITH_ORGANIZATION
                if name.organization in organizations
                else TITLE_ONLY
            )
            if self._coverage(name.title, text) >= needed:
                found.append(name)

        found = self._resolve_same_titles(found, organizations)
        if found is None:
            return []
        # 사업명은 없이 기관명만 나온 기관은 그 기관의 문서를 모두 대상으로 봅니다.
        covered = {name.organization for name in found}
        found += [
            name for name in self.names if name.organization in organizations - covered
        ]
        return [name.document_id for name in found]

    def find_with_short_names(self, question: str) -> dict[str, Span | None]:
        """`find`에 더해 줄여 쓴 이름도 찾습니다. 문서 ID와 줄인 이름의 위치를 반환합니다.

        `find`로 찾은 문서의 위치는 None입니다(이름을 뺄 때 기존 방법을 씁니다). 줄인
        이름은 이어진 단어들이 함께 한 문서를 가리키고, 비슷한 다른 문서보다 뚜렷하게
        앞설 때만 고릅니다.
        """
        found: dict[str, Span | None] = dict.fromkeys(self.find(question))
        candidates = self._short_name_candidates(question)
        if found:
            spans = [span for _, span, name in candidates if name in found]
        else:
            best = self._pick_short_name(candidates, [])
            if best is None:
                return {}
            name, span = best
            found[name], spans = span, [span]

        # 'A 사업과 B 사업'처럼 바로 이어서 적은 사업만 더 찾습니다. 뒤에 나오는 내용
        # 단어가 다른 사업명과 우연히 겹쳐도 고르지 않기 위해서입니다.
        while spans:
            joined = [
                item
                for item in candidates
                if item[2] not in found
                and any(_is_joined(question, item[1], span) for span in spans)
            ]
            best = self._pick_short_name(joined, spans, candidates)
            if best is None:
                break
            name, span = best
            found[name] = span
            spans.append(span)
        return found

    def _short_name_candidates(self, question: str) -> list[tuple[float, Span, str]]:
        """문서마다 이름과 맞는 단어가 이어진 구간과 점수입니다. 점수가 높은 순입니다."""
        words = list(re.finditer(r"\S+", question))
        matched = [self._documents_with(word[0]) for word in words]
        candidates = []
        for index, name in enumerate(self.names):
            for run in _word_runs(words, [index in found for found in matched]):
                weights = {
                    _strip_particle(words[i][0]): math.log(
                        len(self.names) / max(1, len(matched[i]))
                    )
                    for i in run
                    if _strip_particle(words[i][0]) not in GENERIC_WORDS
                }
                if len(run) >= 2 and weights:
                    span = (words[run[0]].start(), words[run[-1]].end())
                    candidates.append((sum(weights.values()), span, name.document_id))
        return sorted(candidates, key=lambda item: (-item[0], item[1], item[2]))

    def _pick_short_name(
        self,
        candidates: list[tuple[float, Span, str]],
        used: list[Span],
        rivals: list[tuple[float, Span, str]] | None = None,
    ) -> tuple[str, Span] | None:
        """한 문서로 좁혀지는 가장 점수 높은 후보입니다. 애매하면 None입니다."""
        for score, span, name in candidates:
            # 단어들이 우연히 함께 맞을 문서가 1개보다 적을 때만 이름으로 봅니다.
            if score <= math.log(len(self.names)):
                return None
            if any(_overlaps(span, other) for other in used):
                continue
            second = max(
                (
                    other_score
                    for other_score, other_span, other in rivals or candidates
                    if other != name and _overlaps(span, other_span)
                ),
                default=0.0,
            )
            return (name, span) if score - second >= SHORT_NAME_MARGIN else None
        return None

    def _documents_with(self, word: str) -> frozenset[int]:
        """단어가 이름에 들어 있거나 이름을 줄인 말인 문서들의 번호입니다."""
        letters = _strip_particle(word)
        if letters not in self._word_documents:
            self._word_documents[letters] = frozenset(
                index
                for index, name in enumerate(self.names)
                if _is_short_for(letters, name)
            )
        return self._word_documents[letters]

    def drop_short_names(self, question: str, found: dict[str, Span | None]) -> str:
        """`find_with_short_names`로 찾은 이름을 뺍니다. 나머지는 `drop_names`와 같습니다."""
        text = question
        for start, end in sorted((s for s in found.values() if s), reverse=True):
            text = f"{text[:start]} {AFTER_NAME.sub('', text[end:])}"
        text = self.drop_names(text, [name for name, span in found.items() if not span])
        text = " ".join(text.split()).strip(" ,")
        return text if len(_normalize(text)) >= MIN_NAME_LENGTH else question

    def drop_names(self, question: str, document_ids: list[str]) -> str:
        """질문에서 찾은 문서의 기관명·사업명을 뺍니다. 남는 말이 거의 없으면 그대로 둡니다.

        문서를 이미 골랐으므로 이름은 더 필요 없고, 남겨 두면 표지나 서약서처럼 이름만 적힌
        청크가 위로 올라옵니다. 이름은 따옴표로 묶인 부분을 먼저 찾고, 없으면 이름과 이어서
        겹치는 단어들을 찾습니다.
        """
        text = question
        for name in self.names:
            if name.document_id in document_ids:
                text = self._drop_name(text, name)
        text = " ".join(text.split()).strip(" ,")
        return text if len(_normalize(text)) >= MIN_NAME_LENGTH else question

    def _drop_name(self, text: str, name: DocumentName) -> str:
        spans = [
            match.span()
            for match in QUOTED.finditer(text)
            if self._coverage(name.title, _normalize(match[1]))
            >= TITLE_WITH_ORGANIZATION
        ]
        if not spans:
            spans = self._find_title_words(text, name)
        for start, end in reversed(spans):
            text = f"{text[:start]} {AFTER_NAME.sub('', text[end:])}"

        words = text.split()
        if len(name.organization) >= MIN_NAME_LENGTH:
            words = [
                word
                for word in words
                if WORD_PARTICLE.sub("", _normalize(word)) != name.organization
            ]
        return " ".join(words)

    def _find_title_words(self, text: str, name: DocumentName) -> list[tuple[int, int]]:
        """따옴표 없이 적은 사업명의 위치입니다. 사업명의 절반 이상과 맞는 구간 하나만 봅니다.

        내용을 묻는 말까지 빼지 않도록, 이름에 있는 단어가 이어진 구간만 고릅니다.
        """
        full_name = _normalize(EXTENSION.sub("", name.document_id))
        runs: list[list[re.Match[str]]] = [[]]
        for word in re.finditer(r"\S+", text):
            letters = _normalize(word[0])
            if letters and (
                letters in full_name or WORD_PARTICLE.sub("", letters) in full_name
            ):
                runs[-1].append(word)
            elif runs[-1]:
                runs.append([])
        scored = [
            (self._coverage(name.title, _normalize(" ".join(w[0] for w in run))), run)
            for run in runs
            if run
        ]
        if not scored:
            return []
        coverage, run = max(scored, key=lambda item: item[0])
        if coverage < TITLE_WITH_ORGANIZATION:
            return []
        return [(run[0].start(), run[-1].end())]

    def _find_organizations(self, text: str) -> set[str]:
        named = {
            name.organization
            for name in self.names
            if len(name.organization) >= MIN_NAME_LENGTH and name.organization in text
        }
        # '서울특별시교육청'을 '서울특별시'로도 보지 않도록 더 긴 이름만 남깁니다.
        return {
            name
            for name in named
            if not any(name != other and name in other for other in named)
        }

    def _coverage(self, title: str, text: str) -> float:
        """사업명의 이어진 두 글자 중 질문에 나온 비율입니다(드문 글자에 가중치)."""
        if len(title) < MIN_NAME_LENGTH:
            return 0.0
        pairs = _letter_pairs(title)
        total = sum(self._weights[pair] for pair in pairs)
        return sum(self._weights[pair] for pair in pairs if pair in text) / total

    def _resolve_same_titles(
        self, found: list[DocumentName], organizations: set[str]
    ) -> list[DocumentName] | None:
        """사업명이 거의 같은 문서는 기관명으로 가립니다. 가릴 수 없으면 None입니다."""
        kept = []
        for name in found:
            rivals = [
                other
                for other in found
                if other is not name
                and max(
                    self._coverage(name.title, other.title),
                    self._coverage(other.title, name.title),
                )
                >= TITLE_ONLY
            ]
            if not rivals or name.organization in organizations:
                kept.append(name)
            elif not any(other.organization in organizations for other in rivals):
                return None
        return kept


def parse_document_name(document_id: str) -> DocumentName:
    """`기관_사업명.hwp`를 비교하기 쉬운 기관명과 사업명으로 나눕니다."""
    name = EXTENSION.sub("", unicodedata.normalize("NFKC", document_id).strip())
    organization, separator, title = name.partition("_")
    if not separator:
        organization, title = "", name
    organization = _normalize(LEGAL_FORM.sub("", organization))
    title = _normalize(YEAR.sub("", NOTICE.sub("", title)))
    # 사업명 앞에 기관명이 한 번 더 나오면 뺍니다.
    if organization:
        title = title.replace(organization, "")
    return DocumentName(document_id, organization, title)


def _normalize(text: str) -> str:
    """띄어쓰기, 가운뎃점, 괄호 차이를 없애고 글자와 숫자만 남깁니다."""
    return NOT_NAME.sub("", unicodedata.normalize("NFKC", text).lower())


def _strip_particle(word: str) -> str:
    letters = _normalize(word)
    stripped = WORD_PARTICLE.sub("", letters)
    return stripped if len(stripped) >= 2 else letters


def _is_short_for(letters: str, name: DocumentName) -> bool:
    """단어가 기관명·사업명의 일부이거나 줄인 말인지 봅니다."""
    if len(letters) < 2:
        return False
    parts = (name.organization, name.title)
    if any(letters in part for part in parts):
        return True
    # 기관명의 첫 글자와 끝 글자를 남기고 줄인 말입니다. 예: 가상특별시 → 가상시
    organization = name.organization
    if (
        len(letters) >= 3
        and organization
        and letters[0] == organization[0]
        and letters[-1] == organization[-1]
        and _is_subsequence(letters, organization)
    ):
        return True
    # 가운데 말을 뺀 이름입니다. 예: 좌석통합예약시스템 → 좌석예약시스템
    return any(
        start >= 0 and part.find(letters[cut:], start + cut) >= 0
        for part in parts
        for cut in range(2, len(letters) - 1)
        for start in (part.find(letters[:cut]),)
    )


def _is_subsequence(short: str, text: str) -> bool:
    letters = iter(text)
    return all(letter in letters for letter in short)


def _word_runs(words: list[re.Match[str]], matched: list[bool]) -> list[list[int]]:
    """이름에 맞는 단어가 이어진 구간들입니다. 가운데 안 맞는 단어는 하나까지 넘어갑니다."""
    runs: list[list[int]] = []
    run: list[int] = []
    for index, word in enumerate(words):
        # 파일명에 없어도 '고려대 포털 사업과'의 '사업과'까지는 이름으로 봅니다.
        follows = bool(run) and index - run[-1] == 1
        if matched[index] or (follows and _strip_particle(word[0]) in GENERIC_WORDS):
            if run and index - run[-1] > 2:
                runs.append(run)
                run = []
            run.append(index)
        # '사업의'처럼 이름이 끝나면 구간을 닫습니다. 첫 단어의 '기관의'는 이어 갑니다.
        if run and NAME_END.search(word[0]) and run != [index]:
            runs.append(run)
            run = []
    return [*runs, run] if run else runs


def _overlaps(one: Span, other: Span) -> bool:
    return one[0] < other[1] and other[0] < one[1]


def _is_joined(question: str, one: Span, other: Span) -> bool:
    """두 이름이 '과', '와', 쉼표, '및'으로 바로 이어지는지 봅니다."""
    first, second = sorted((one, other))
    if first[1] > second[0]:
        return False
    between = question[first[1] : second[0]].strip()
    return between == "및" or (
        not between and bool(NAME_JOIN.search(question[first[0] : first[1]]))
    )


def _letter_pairs(text: str) -> set[str]:
    return {text[i : i + 2] for i in range(len(text) - 1)}


_matchers: WeakKeyDictionary[FAISS, DocumentMatcher] = WeakKeyDictionary()


def get_document_matcher(store: FAISS) -> DocumentMatcher:
    """인덱스에 담긴 문서 이름으로 한 번만 만들고 다음 질문부터 재사용합니다."""
    matcher = _matchers.get(store)
    if matcher is None:
        matcher = DocumentMatcher(
            store.docstore.search(chunk_id).metadata["document_id"]
            for chunk_id in store.index_to_docstore_id.values()
        )
        _matchers[store] = matcher
    return matcher
