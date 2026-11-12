"""Reserve RoboDojo utils before Kit imports cv2.utils."""

from openrsi.integrations.benchmarks.loading import benchmark_root

__path__ = [str(benchmark_root("robodojo") / "utils")]
