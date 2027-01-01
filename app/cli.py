"""터미널에서 질문하고 답변을 받습니다."""

from openai import OpenAIError

from bid_mate.config import display_path, load_config, should_save_results
from bid_mate.pipeline import answer_question, prepare_index
from bid_mate.run_records import create_run_file


def main() -> None:
    try:
        config = load_config()
        print("인덱스를 준비하는 중입니다...")
        store = prepare_index(config)
    except (OSError, ValueError, OpenAIError) as error:
        print(f"시작할 수 없습니다: {error}")
        return

    run_path = None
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
            if should_save_results(config):
                if run_path is None:
                    run_path = create_run_file()
                    print(f"실행 기록: {display_path(run_path)}")
                result = answer_question(question, store, config, run_path=run_path)
            else:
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
