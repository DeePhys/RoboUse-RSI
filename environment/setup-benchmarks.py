"""Validate the shared benchmark sources installed by install-unified.sh."""
import json
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from openrsi.integrations.benchmarks.dependencies import verify_submodules

if __name__ == '__main__':
    print(json.dumps(verify_submodules(), indent=2))
