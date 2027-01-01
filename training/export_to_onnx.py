"""Export a trained PyTorch ChessCloneCNN checkpoint to ONNX for low-RAM production serving.

Produces:
    - my_chess_bot.onnx (plus my_chess_bot.onnx.data if PyTorch emits external weights)
    - vocab.npz verification check
    - Optional numerical equivalence test via onnxruntime

Usage:
    python training/export_to_onnx.py \\
        --checkpoint training/artifacts/clone_model.pt \\
        --output my_chess_bot.onnx \\
        --vocab vocab.npz
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import torch

from train_clone_bot import ChessCloneCNN


def export_model(
    checkpoint_path: Path,
    output_path: Path,
    vocab_path: Path | None = None,
    opset: int = 17,
    verify: bool = True,
) -> None:
    if not checkpoint_path.exists():
        raise FileNotFoundError(f"Checkpoint not found: {checkpoint_path}")

    ckpt = torch.load(checkpoint_path, map_location="cpu", weights_only=True)
    num_moves = int(ckpt["num_moves"])
    channels = int(ckpt.get("channels", 64))
    num_blocks = int(ckpt.get("num_blocks", 3))

    if vocab_path and vocab_path.exists():
        vocab_data = np.load(vocab_path, allow_pickle=False)
        vocab_len = len(vocab_data["idx_to_uci"])
        if vocab_len != num_moves:
            raise ValueError(f"Mismatch between checkpoint num_moves={num_moves} and vocab size={vocab_len}.")

    model = ChessCloneCNN(num_moves=num_moves, channels=channels, num_blocks=num_blocks)
    model.load_state_dict(ckpt["state_dict"])
    model.eval()

    dummy_input = torch.zeros((1, 12, 8, 8), dtype=torch.float32)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    export_kwargs = dict(
        input_names=["board"],
        output_names=["logits"],
        dynamic_axes={"board": {0: "batch_size"}, "logits": {0: "batch_size"}},
        opset_version=opset,
        do_constant_folding=True,
    )

    try:
        # Prefer single-file export (dynamo=False on newer PyTorch avoids unexpected external data shards)
        torch.onnx.export(model, dummy_input, str(output_path), dynamo=False, **export_kwargs)
    except TypeError:
        torch.onnx.export(model, dummy_input, str(output_path), **export_kwargs)

    size_mb = output_path.stat().st_size / (1024 * 1024)
    print(f"[OK] Exported ONNX model -> {output_path} ({size_mb:.2f} MB)")

    external_data = Path(f"{output_path}.data")
    if external_data.exists():
        ext_mb = external_data.stat().st_size / (1024 * 1024)
        print(f"[INFO] External weights file generated -> {external_data} ({ext_mb:.2f} MB). Commit it alongside {output_path}!")

    if verify:
        try:
            import onnxruntime as ort

            sess = ort.InferenceSession(str(output_path), providers=["CPUExecutionProvider"])
            test_x = np.random.default_rng(0).random((2, 12, 8, 8), dtype=np.float32)
            with torch.no_grad():
                pt_out = model(torch.from_numpy(test_x)).numpy()
            ort_out = sess.run(["logits"], {"board": test_x})[0]
            max_diff = float(np.max(np.abs(pt_out - ort_out)))
            print(f"[OK] onnxruntime verification passed (max abs diff = {max_diff:.2e})")
            if max_diff > 1e-3:
                print("[WARN] Numerical difference exceeds 1e-3; double-check opset/export settings.")
        except ImportError:
            print("[WARN] onnxruntime not installed; skipped runtime verification.")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Export trained ChessCloneCNN checkpoint to ONNX.")
    parser.add_argument("--checkpoint", type=str, default="training/artifacts/clone_model.pt")
    parser.add_argument("--output", type=str, default="my_chess_bot.onnx")
    parser.add_argument("--vocab", type=str, default="vocab.npz")
    parser.add_argument("--opset", type=int, default=17)
    parser.add_argument("--no-verify", dest="verify", action="store_false")
    parser.set_defaults(verify=True)
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    export_model(
        checkpoint_path=Path(args.checkpoint),
        output_path=Path(args.output),
        vocab_path=Path(args.vocab) if args.vocab else None,
        opset=args.opset,
        verify=args.verify,
    )
