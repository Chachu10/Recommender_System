from __future__ import annotations
import argparse
from pathlib import Path
from .config import Paths
from .preprocess import run as preprocess_run
from .train import run as train_run
from .evaluate import run as evaluate_run

def main():
    ap = argparse.ArgumentParser(prog="pipeline")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_all = sub.add_parser("run-all", help="preprocess -> train -> (optional) evaluate")
    p_all.add_argument("--evaluate", action="store_true", help="enable offline evaluation step")

    p_prep = sub.add_parser("preprocess")
    p_prep.add_argument("--out", default=None)

    p_train = sub.add_parser("train")
    p_train.add_argument("--processed_dir", required=True)

    p_eval = sub.add_parser("evaluate")
    p_eval.add_argument("--processed_dir", required=True)
    p_eval.add_argument("--model_path", required=True)
    p_eval.add_argument("--enable", action="store_true")

    args = ap.parse_args()
    paths = Paths()

    if args.cmd == "run-all":
        processed_dir = preprocess_run(paths)
        model_path = train_run(paths, processed_dir)
        evaluate_run(paths, processed_dir, model_path, enabled=args.evaluate)

    elif args.cmd == "preprocess":
        out = preprocess_run(paths)
        print(out)

    elif args.cmd == "train":
        model_path = train_run(paths, Path(args.processed_dir))
        print(model_path)

    elif args.cmd == "evaluate":
        evaluate_run(paths, Path(args.processed_dir), Path(args.model_path), enabled=args.enable)

if __name__ == "__main__":
    main()
