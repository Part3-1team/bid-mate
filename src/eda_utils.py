"""공고 목록 EDA에서 반복해서 사용하는 기본 함수."""

import pandas as pd


def load_data(path):
    """공고 번호를 식별자 문자열로 유지하며 CSV를 읽는다."""
    return pd.read_csv(path, dtype={"공고 번호": "string"})


def missing_summary(df):
    """결측과 공백 문자열을 함께 세어 컬럼별 개수·비율을 반환한다."""
    missing = df.isna() | df.astype("string").apply(
        lambda col: col.str.strip().eq("")
    ).fillna(False)
    count = missing.sum()
    return pd.DataFrame(
        {
            "결측 개수": count,
            "결측 비율(%)": count.div(len(df)).mul(100) if len(df) else 0,
        }
    ).sort_values("결측 개수", ascending=False)


def text_length_summary(df, columns):
    """지정한 텍스트 컬럼의 글자 수 분포를 반환한다. 결측값은 제외한다."""
    lengths = pd.DataFrame({col: df[col].astype("string").str.len() for col in columns})
    return lengths.describe()


def category_counts(df, column, top_n=10):
    """범주별 건수를 반환한다. 결측값도 표시한다."""
    return (
        df[column]
        .value_counts(dropna=False)
        .head(top_n)
        .rename_axis(column)
        .to_frame("건수")
    )
