"""Bundle only reviewed source/assets for feat-only deployment; never copies data."""
import argparse
import hashlib
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[3]
SOURCE = ROOT / "experiments/tags/ACM_Forever_Chinese_Tags_V0.3"
DEFAULT_DESTINATION = ROOT / "feat/api/acm_api/recommendation/label_runtime"
ASSETS = ("label_pipeline.py", "tag_taxonomy_v0.3.json", "cf_mapping_v0.3.json", "ai_annotation_prompt_v0.3.md")
PACKAGES = ("annotation_api", "tag_management", "problem_processing")


def package(destination=DEFAULT_DESTINATION):
    target = Path(destination)
    # New build directories only: never overwrite an unknown or existing directory.
    target.mkdir(parents=True, exist_ok=False)
    files = [(SOURCE / name, name) for name in ASSETS]
    files += [(path, path.relative_to(SOURCE).as_posix()) for name in PACKAGES
              for path in sorted((SOURCE / name).glob("*.py"))]
    for source, relative in files:
        if source.is_symlink() or not source.is_file():
            raise ValueError("Runtime source is not a regular reviewed file")
        output = target / relative
        output.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, output)
        if hashlib.sha256(output.read_bytes()).digest() != hashlib.sha256(source.read_bytes()).digest():
            raise ValueError("Runtime copy verification failed")
    return [relative for _, relative in files]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--destination", type=Path, default=DEFAULT_DESTINATION)
    print("Packaged source/asset files:", len(package(parser.parse_args().destination)))
