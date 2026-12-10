import pandas as pd

from mindwell_mlops.preprocess import normalize, prepare


def test_case_quotes_and_contractions():
    assert normalize("I DON’T want this") == "i do not want this"
    assert normalize("I can't cope") == "i can not cope"


def test_chat_slang_and_emoji():
    assert normalize("im so tired u know 😭") == "i am so tired you know emo_cry"
    assert normalize("kms") == "kill myself"


def test_whitespace_and_symbols():
    assert normalize("  hello   ###  world  ") == "hello world"
    assert normalize("") == "" and normalize(None) == ""


def test_prepare_dedupes_only_when_asked():
    df = pd.DataFrame({"text": ["Hi", "hi ", "bye"], "label": ["none"] * 3})
    assert len(prepare(df)) == 2
    assert len(prepare(df, dedupe=False)) == 3
