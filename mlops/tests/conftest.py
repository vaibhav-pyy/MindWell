import pytest

from mindwell_mlops import ROOT

CHAMPION = ROOT / "models" / "champion" / "model.joblib"
needs_model = pytest.mark.skipif(not CHAMPION.exists(),
                                 reason="run the pipeline first: python -m mindwell_mlops.pipeline")
