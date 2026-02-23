from __future__ import annotations

import argparse
import json
import os
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional
import tempfile
import stat

from pipeline.config import Paths

REGISTRY_FILENAME = "model_registry.json"
CURRENT_POINTER = "current_model.txt"
REGISTRY_MODE = 0o664  # rw-rw-r-- (tune if you want stricter/looser)
POINTER_MODE = 0o664


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class ModelRecord:
    model_id: str
    created_at: str
    git_sha: str
    processed_path: str
    model_path: str
    metrics_path: str
    metrics: Dict[str, Any] = field(default_factory=dict)
    drift: Optional[Dict[str, Any]] = None
    status: str = "candidate"
    notes: Optional[str] = None
    auto_promoted: bool = False
    promoted_at: Optional[str] = None
    training_window: Optional[Dict[str, Any]] = None


class ModelRegistry:
    """JSON-backed registry with helper commands for retraining + promotion."""

    def __init__(self, models_dir: Path):
        self.models_dir = Path(models_dir)
        self.registry_path = self.models_dir / REGISTRY_FILENAME
        self.pointer_path = self.models_dir / CURRENT_POINTER
        self._data: Dict[str, List[Dict[str, Any]]] = {"models": []}
        self._load()

    def _load(self) -> None:
        if not self.registry_path.exists():
            return

        try:
            with open(self.registry_path, "r", encoding="utf-8") as f:
                self._data = json.load(f)
        except json.JSONDecodeError:
            backup = self.registry_path.with_suffix(self.registry_path.suffix + ".corrupt")
            self.registry_path.rename(backup)
            print(f"[registry] WARNING: registry file was corrupted; moved to {backup}. Starting fresh.")
            self._data = {"models": []}

    def _save(self) -> None:
        self.registry_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_fd, tmp_path = tempfile.mkstemp(dir=self.registry_path.parent, suffix=".tmp")
        try:
            with os.fdopen(tmp_fd, "w", encoding="utf-8") as f:
                json.dump(self._data, f, indent=2)
            os.replace(tmp_path, self.registry_path)

             # NEW: enforce permissions on final file
            try:
                os.chmod(self.registry_path, REGISTRY_MODE)
            except PermissionError:
                # Don't crash if we lack permission inside some environments
                pass
        finally:
            if Path(tmp_path).exists():
                Path(tmp_path).unlink(missing_ok=True)

    def _find_index(self, model_id: str) -> Optional[int]:
        for idx, rec in enumerate(self._data["models"]):
            if rec["model_id"] == model_id:
                return idx
        return None

    # ------------------------------------------------------------------ #
    # Public API
    # ------------------------------------------------------------------ #
    def list_models(self) -> List[Dict[str, Any]]:
        return list(self._data["models"])

    def get(self, model_id: str) -> Optional[Dict[str, Any]]:
        idx = self._find_index(model_id)
        return self._data["models"][idx] if idx is not None else None

    def register(self, record: ModelRecord) -> Dict[str, Any]:
        payload = asdict(record)
        idx = self._find_index(record.model_id)
        if idx is None:
            self._data["models"].append(payload)
        else:
            self._data["models"][idx] = payload
        self._save()
        return payload

    def promote(self, model_id: str) -> Dict[str, Any]:
        idx = self._find_index(model_id)
        if idx is None:
            raise ValueError(f"Model '{model_id}' not found")

        for rec in self._data["models"]:
            if rec.get("status") == "current":
                rec["status"] = "archived"

        target = self._data["models"][idx]
        target["status"] = "current"
        target["promoted_at"] = _utcnow()
        self._save()

        self.pointer_path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.pointer_path, "w", encoding="utf-8") as f:
            f.write(target["model_id"])

        try:
            os.chmod(self.pointer_path, POINTER_MODE)
        except PermissionError:
            pass

        return target

    def get_current(self) -> Optional[Dict[str, Any]]:
        if self.pointer_path.exists():
            model_id = self.pointer_path.read_text(encoding="utf-8").strip()
            if model_id:
                return self.get(model_id)

        for rec in reversed(self._data["models"]):
            if rec.get("status") == "current":
                return rec
        return None


# ---------------------------------------------------------------------- #
# CLI utilities
# ---------------------------------------------------------------------- #
def _make_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m models.registry")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("list", help="List models in the registry")
    sub.add_parser("current", help="Show metadata for the active model")

    promote = sub.add_parser("promote", help="Promote a model id to current")
    promote.add_argument("--model-id", required=True)
    return parser


def _cmd_list(registry: ModelRegistry) -> None:
    entries = registry.list_models()
    if not entries:
        print("No models registered yet.")
        return
    for rec in entries:
        tw = rec.get("training_window", {})
        window = ""
        if tw:
            window = f" window={tw.get('window_start','?')}→{tw.get('window_end','?')}"
        print(f"- {rec['model_id']} [{rec.get('status','candidate')}] rmse={rec.get('metrics',{}).get('rmse','n/a')}{window}")


def _cmd_current(registry: ModelRegistry) -> None:
    rec = registry.get_current()
    if not rec:
        print("No current model set.")
        return
    print(json.dumps(rec, indent=2))


def _cmd_promote(registry: ModelRegistry, model_id: str) -> None:
    rec = registry.promote(model_id)
    print(f"Promoted {model_id}. Status now '{rec.get('status')}'.")


def main() -> None:
    paths = Paths()
    registry = ModelRegistry(paths.models_dir)

    args = _make_parser().parse_args()
    if args.cmd == "list":
        _cmd_list(registry)
    elif args.cmd == "current":
        _cmd_current(registry)
    elif args.cmd == "promote":
        _cmd_promote(registry, args.model_id)


if __name__ == "__main__":
    main()
