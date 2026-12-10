"""One command runs every stage in order: python -m mindwell_mlops.pipeline

  1. data_gen  - seeded synthetic dataset, template-disjoint split, SHA-256 manifest
  2. train     - feature analysis, MLflow experiment sweep, threshold tuning, quality gate, registry, export
A stage failure stops the run with a non-zero exit code, which is what fails CI.
"""
import subprocess
import sys

STAGES = ["mindwell_mlops.data_gen", "mindwell_mlops.train"]


def main():
    for stage in STAGES:
        print(f"\n=== stage: {stage} ===", flush=True)
        code = subprocess.call([sys.executable, "-m", stage])
        if code:
            print(f"stage {stage} failed with exit code {code}")
            sys.exit(code)
    print("\npipeline complete")


if __name__ == "__main__":
    main()
