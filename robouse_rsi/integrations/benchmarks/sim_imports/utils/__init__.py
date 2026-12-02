"""Reserve RoboDojo utils before Kit imports cv2.utils."""

from robouse_rsi.config.paths import benchmark_root

__path__ = [str(benchmark_root("robodojo") / "utils")]
