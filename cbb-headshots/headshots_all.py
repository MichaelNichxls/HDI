import argparse
import csv
import logging
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from itertools import product

LOGGER = logging.getLogger(__name__)


class ArgsNamespace(argparse.Namespace):
    session: str
    model: str
    csv: str
    endpoint: str
    year: int
    padding: tuple[float, float]
    max_workers: int
    log_file: str


def main() -> None:
    parser = argparse.ArgumentParser(formatter_class=argparse.ArgumentDefaultsHelpFormatter)
    # fmt: off
    parser.add_argument("-s", "--session", default=os.getenv("HDI_SESSION_COOKIE"), metavar="COOKIE", help="Cookie of HDI app session if HDI_SESSION_COOKIE environment variable is not set")
    parser.add_argument("-m", "--model", default="models/blaze_face_short_range.tflite", metavar="PATH", help="Path to face detection model")
    parser.add_argument("-c", "--csv", default="genius.csv", metavar="PATH", help="Path to genius CSV file")
    parser.add_argument("-e", "--endpoint", default="https://app.hdintelligence.com/api/players", metavar="URL", help="URL of HDI app endpoint for requests")
    parser.add_argument("--year", type=int, default=datetime.now().year - (datetime.now().month < 8), help="Year to scrape headshots from starting in August")
    parser.add_argument("--padding", type=float, nargs=2, default=(0.7, 0.2), metavar=("TOP", "BOTTOM"), help="Padding to crop headshot")
    parser.add_argument("--max-workers", type=int, default=5, metavar="THREADS", help="Maximum number of threads used to execute calls")
    parser.add_argument("--log-file", default=".log", metavar="PATH", help="Path to log file")
    # fmt: on
    args = parser.parse_args(namespace=ArgsNamespace)

    file_handler = logging.FileHandler(args.log_file, mode="w", encoding="utf-8")
    file_handler.setFormatter(logging.Formatter(logging.BASIC_FORMAT))
    LOGGER.addHandler(file_handler)

    with open(args.csv) as f:
        genius = {row["Genius"]: row for row in csv.DictReader(f)}

    tasks = [*product(genius, ("MBB", "WBB"))]
    LOGGER.info("Starting batch for %d jobs with %d workers", len(tasks), args.max_workers)

    with ThreadPoolExecutor(max_workers=args.max_workers) as executor:
        # fmt: off
        futures = [
            executor.submit(
                subprocess.run,
                [
                    sys.executable,
                    "headshots.py", genius,
                    "-s", args.session,
                    "-m", args.model,
                    "-c", args.csv,
                    "-e", args.endpoint,
                    "--sport", sport,
                    "--year", str(args.year),
                    "--padding", *map(str, args.padding),
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                encoding="utf-8",
                errors="replace",
            )
            for genius, sport in tasks
        ]
        # fmt: on
        for future in as_completed(futures):
            result = future.result()
            LOGGER.info("%s %s (exit code %s):\n%s", result.args[2], result.args[12], result.returncode, result.stdout.strip())


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, handlers=[logging.StreamHandler()])
    main()
