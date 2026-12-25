"""Private, isolated NDLOCR-Lite 2.0.0 process. One immutable CLI per job."""
import contextlib
import sys


def main():
    import ocr

    # These two factories are called on every directory scan in 2.0.0.
    # Keep one instance per weight file only in this short-lived interpreter.
    detector_factory = ocr.get_detector
    recognizer_factory = ocr.get_recognizer
    models = {}

    def detector(args):
        if "det" not in models:
            models["det"] = detector_factory(args)
        return models["det"]

    def recognizer(args, weights_path=None):
        key = weights_path or args.rec_weights
        if key not in models:
            models[key] = recognizer_factory(args, weights_path)
        return models[key]

    ocr.get_detector = detector
    ocr.get_recognizer = recognizer
    for request in sys.stdin:
        if request.strip() != "run":
            raise ValueError("Unexpected OCR worker request")
        with contextlib.redirect_stdout(None):
            ocr.main(download_models=True)
        print("done", flush=True)


if __name__ == "__main__":
    main()
