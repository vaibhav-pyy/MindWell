"""Model pipelines: word and character TF-IDF features feeding one classifier.

Word 1-2 grams capture phrases such as "kill myself" vs "kill it". Character 3-5 grams keep working through typos,
missing apostrophes and romanised Hindi spellings ("chahta" / "chahata").
"""
from sklearn.calibration import CalibratedClassifierCV
from sklearn.ensemble import RandomForestClassifier
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.naive_bayes import ComplementNB
from sklearn.pipeline import FeatureUnion, Pipeline
from sklearn.svm import LinearSVC


def vectorizer(fp):
    return FeatureUnion([
        ("word", TfidfVectorizer(ngram_range=tuple(fp["word_ngrams"]), min_df=fp["min_df"],
                                 max_features=fp["max_features"], sublinear_tf=True)),
        ("char", TfidfVectorizer(analyzer="char_wb", ngram_range=tuple(fp["char_ngrams"]), min_df=fp["min_df"],
                                 max_features=fp["max_features"], sublinear_tf=True)),
    ])


def classifier(name, hp, seed):
    if name == "logreg":
        return LogisticRegression(C=hp["C"], max_iter=3000, class_weight="balanced", random_state=seed)
    if name == "linear_svm":  # calibrated so the service can return probabilities
        return CalibratedClassifierCV(LinearSVC(C=hp["C"], class_weight="balanced", random_state=seed), cv=3)
    if name == "complement_nb":
        return ComplementNB(alpha=hp["alpha"])
    if name == "random_forest":
        return RandomForestClassifier(n_estimators=hp["n_estimators"], class_weight="balanced", n_jobs=-1,
                                      random_state=seed)
    raise ValueError(f"unknown model {name}")


def build(name, hp, fp, seed):
    return Pipeline([("features", vectorizer(fp)), ("clf", classifier(name, hp, seed))])


def grid(candidates):
    """Expand {name, C: [..]} entries into (name, {C: x}) pairs."""
    for cand in candidates:
        keys = [k for k in cand if k != "name"]
        combos = [{}]
        for k in keys:
            combos = [dict(c, **{k: v}) for c in combos for v in cand[k]]
        for hp in combos:
            yield cand["name"], hp
