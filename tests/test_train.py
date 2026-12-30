from __future__ import annotations

from pathlib import Path

from invoice_extraction.files import read_json
from invoice_extraction.train import TrainConfig, run


def test_a_run_trains_and_saves(tmp_path: Path, data_dir: Path, tiny_model_dir: Path) -> None:
    cfg = TrainConfig(
        name="tiny",
        model=str(tiny_model_dir),
        max_length=32,
        epochs=1,
        batch_size=2,
        eval_batch_size=2,
        bf16=False,
        logging_steps=1,
        data_dir=str(data_dir),
        runs_dir=str(tmp_path),
    )
    run_dir = run(cfg)
    assert (run_dir / "model" / "config.json").exists()
    assert not (run_dir / "trainer").exists()
    assert "word_f1" in read_json(run_dir / "summary.json")
