"""터미널에서 질문하고 답변을 받습니다."""

from openai import OpenAIError

from bid_mate.config import load_config
from bid_mate.pipeline import answer_question, prepare_index


def main() -> None:
    try:
        config = load_config()
        print("인덱스를 준비하는 중입니다...")
        store = prepare_index(config)
    except (OSError, ValueError, OpenAIError) as error:
        print(f"시작할 수 없습니다: {error}")
        return

    print("질문을 입력하세요. 끝내려면 exit")
    while True:
        try:
            question = input("> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if question == "exit":
            break
        if not question:
            continue

        try:
            result = answer_question(question, store, config)
        except (OSError, ValueError, OpenAIError) as error:
            print(f"답변에 실패했습니다: {error}")
            continue

        print(result["answer"])
        if result["sources"]:
            print("\n검색한 문서 위치:")
            print(*result["sources"], sep="\n")


if __name__ == "__main__":
    main()
