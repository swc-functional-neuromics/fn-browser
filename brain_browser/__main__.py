import argparse
from pathlib import Path

from brain_browser.app import create_app


def main():
    parser = argparse.ArgumentParser(description="Browse and QC derivative imaging data.")
    parser.add_argument("--config", type=Path, default=Path("experiments.json"))
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=5000)
    args = parser.parse_args()

    app = create_app(args.config)
    app.run(host=args.host, port=args.port, threaded=True)


if __name__ == "__main__":
    main()
