"""Text normalisation shared by training and serving, so both see identical input.

Each step exists for a reason found in the data:
  * lower-casing and curly-quote folding  - "Don't" and "don’t" must be the same token
  * chat-slang expansion (u, im, dont)    - students type informally; the model should learn meaning, not spelling
  * emoji -> named token                  - sad or crying emoji carry signal, but as one stable feature
  * whitespace collapsing                 - stray spaces otherwise create spurious character n-grams
Duplicates are removed from the training data only, so repeated sentences cannot dominate the fit.
"""
import re

EMOJI = {"😔": " emo_sad ", "😭": " emo_cry ", "😢": " emo_cry ", "🙂": " emo_smile ", "😂": " emo_laugh ",
         ":(": " emo_sad ", ":)": " emo_smile "}
SLANG = {r"\bu\b": "you", r"\br\b": "are", r"\bim\b": "i am", r"\bdont\b": "do not", r"\bcant\b": "can not",
         r"\bwont\b": "will not", r"\bidk\b": "i do not know", r"\btbh\b": "to be honest", r"\bpls\b": "please",
         r"\bkms\b": "kill myself", r"\bwanna\b": "want to", r"\bgonna\b": "going to"}
CONTRACTIONS = {"n't": " not", "'m": " am", "'re": " are", "'ve": " have", "'ll": " will", "'d": " would"}
_SLANG = [(re.compile(k), v) for k, v in SLANG.items()]


def normalize(text: str) -> str:
    s = str(text or "")
    for k, v in EMOJI.items():
        s = s.replace(k, v)
    s = s.lower().replace("’", "'").replace("‘", "'")
    s = s.replace("can't", "can not").replace("won't", "will not")
    for k, v in CONTRACTIONS.items():
        s = s.replace(k, v)
    for pattern, v in _SLANG:
        s = pattern.sub(v, s)
    s = re.sub(r"[^a-z0-9_?!.,' ]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def prepare(df, dedupe=True):
    out = df.copy()
    out["clean"] = out["text"].map(normalize)
    out = out[out["clean"].str.len() > 0]
    if dedupe:
        out = out.drop_duplicates(subset=["clean", "label"])
    return out.reset_index(drop=True)
