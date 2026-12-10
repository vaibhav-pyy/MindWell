"""Feature analysis that justifies the preprocessing and feature choices. Writes reports/analysis.json and plots.

  * class balance and message length per class (ANOVA F-test on length: is length alone informative?)
  * chi-square and ANOVA F-test ranking of word features: which terms separate the classes
  * LSA (truncated SVD, the sparse-text form of PCA): how much variance a few components hold, and a 2-D view
"""
import json

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.stats import f_oneway
from sklearn.decomposition import TruncatedSVD
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.feature_selection import chi2, f_classif

from . import LABELS, ROOT, load_params
from .preprocess import prepare

COLORS = {"none": "#4C9F70", "concern": "#E0A030", "crisis": "#C8463D"}


def run(params=None):
    params = params or load_params()
    fp = params["features"]
    df = prepare(pd.read_csv(ROOT / "data" / "train.csv"))
    out = ROOT / "reports"
    out.mkdir(exist_ok=True)

    lengths = {lab: df.loc[df.label == lab, "clean"].str.split().str.len() for lab in LABELS}
    f_len, p_len = f_oneway(*lengths.values())

    vec = TfidfVectorizer(ngram_range=tuple(fp["word_ngrams"]), min_df=fp["min_df"], sublinear_tf=True)
    X = vec.fit_transform(df.clean)
    terms = np.array(vec.get_feature_names_out())
    k = fp["analysis_top_k"]
    chi_top, anova_top = {}, {}
    for lab in LABELS:
        y = (df.label == lab).astype(int)
        chi, _ = chi2(X, y)
        f, _ = f_classif(X, y)
        chi_top[lab] = terms[np.argsort(-np.nan_to_num(chi))[:k]].tolist()
        anova_top[lab] = terms[np.argsort(-np.nan_to_num(f))[:k]].tolist()

    svd = TruncatedSVD(n_components=fp["svd_components"], random_state=params["seed"])
    Z = svd.fit_transform(X)
    cum = np.cumsum(svd.explained_variance_ratio_)

    report = {
        "train_rows_after_dedupe": int(len(df)),
        "class_counts": df.label.value_counts().to_dict(),
        "vocabulary_size": int(len(terms)),
        "mean_words": {lab: round(float(v.mean()), 2) for lab, v in lengths.items()},
        "length_anova": {"F": round(float(f_len), 2), "p": float(p_len)},
        "chi2_top_terms": chi_top,
        "anova_top_terms": anova_top,
        "lsa_cumulative_variance": {str(n): round(float(cum[n - 1]), 4) for n in (2, 10, 25, fp["svd_components"])},
    }
    (out / "analysis.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    fig, ax = plt.subplots(1, 2, figsize=(11, 4.2))
    for lab in LABELS:
        m = (df.label == lab).values
        ax[0].scatter(Z[m, 0], Z[m, 1], s=7, alpha=0.55, c=COLORS[lab], label=lab)
    ax[0].set(title="LSA projection of training messages", xlabel="component 1", ylabel="component 2")
    ax[0].legend(frameon=False)
    ax[1].plot(range(1, len(cum) + 1), cum, color="#2F5D8A")
    ax[1].set(title="Cumulative variance explained (LSA)", xlabel="components", ylabel="variance", ylim=(0, 1))
    for a in ax:
        a.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(out / "lsa.png", dpi=150)
    plt.close(fig)
    return report


if __name__ == "__main__":
    r = run()
    print(json.dumps({k: r[k] for k in ("train_rows_after_dedupe", "length_anova", "lsa_cumulative_variance")}))
    for lab in LABELS:
        print(lab, r["chi2_top_terms"][lab][:10])
