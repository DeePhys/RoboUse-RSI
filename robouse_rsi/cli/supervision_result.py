import json
import sys

from robouse_rsi.runtime.recording.supervision_result import result_record


def main(argv=None):
    arguments = sys.argv[1:] if argv is None else argv
    print(json.dumps(result_record(arguments), ensure_ascii=False))


if __name__ == "__main__":
    main()
