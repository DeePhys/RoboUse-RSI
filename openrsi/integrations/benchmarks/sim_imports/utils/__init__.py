"""Reserve RoboDojo utils before Kit imports cv2.utils."""
from openrsi.utils.paths import PROJECT_ROOT

__path__ = [str(PROJECT_ROOT / "third_party/RoboDojo/utils")]
