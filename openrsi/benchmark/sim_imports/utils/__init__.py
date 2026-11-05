"""Reserve RoboDojo utils before Kit imports cv2.utils."""

from pathlib import Path

__path__ = [str(Path(__file__).resolve().parents[4] / "third_party/RoboDojo/utils")]
