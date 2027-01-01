"""Train a lightweight PyTorch CNN chess clone model from a player's PGN games.

Runs LOCALLY or on Google Colab (never on the production Render server).

Board encoding: (12, 8, 8) float32 tensor
Channels: P, N, B, R, Q, K, p, n, b, r, q, k (White then Black).
Row 0 corresponds to rank 8, row 7 corresponds to rank 1.

Example usage:
    python training/train_clone_bot.py --username my_lichess_user --max-games 300 --epochs 12
    python training/train_clone_bot.py --pgn path/to/games.pgn --username my_lichess_user --epochs 15
"""

from __future__ import annotations

import argparse
import io
import json
import os
from collections import Counter
from pathlib import Path
from typing import Iterator

import chess
import chess.pgn
import numpy as np
import requests
import torch
import torch.nn as nn
from torch.utils.data import DataLoader, Dataset, random_split

PIECE_CHANNELS: dict[str, int] = {
    "P": 0,
    "N": 1,
    "B": 2,
    "R": 3,
    "Q": 4,
    "K": 5,
    "p": 6,
    "n": 7,
    "b": 8,
    "r": 9,
    "q": 10,
    "k": 11,
}


def board_to_tensor(board: chess.Board) -> np.ndarray:
    """Encode a chess.Board as a (12, 8, 8) float32 numpy tensor."""
    tensor = np.zeros((12, 8, 8), dtype=np.float32)
    for square, piece in board.piece_map().items():
        channel = PIECE_CHANNELS[piece.symbol()]
        row = 7 - chess.square_rank(square)
        col = chess.square_file(square)
        tensor[channel, row, col] = 1.0
    return tensor


class ResidualBlock(nn.Module):
    """Lightweight residual conv block suited for CPU/ONNX inference."""

    def __init__(self, channels: int) -> None:
        super().__init__()
        self.conv1 = nn.Conv2d(channels, channels, kernel_size=3, padding=1, bias=False)
        self.bn1 = nn.BatchNorm2d(channels)
        self.conv2 = nn.Conv2d(channels, channels, kernel_size=3, padding=1, bias=False)
        self.bn2 = nn.BatchNorm2d(channels)
        self.relu = nn.ReLU(inplace=True)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        residual = x
        out = self.relu(self.bn1(self.conv1(x)))
        out = self.bn2(self.conv2(out))
        return self.relu(out + residual)


class ChessCloneCNN(nn.Module):
    """Compact policy CNN predicting UCI move logits from a (12, 8, 8) board tensor."""

    def __init__(self, num_moves: int, channels: int = 64, num_blocks: int = 3) -> None:
        super().__init__()
        self.stem = nn.Sequential(
            nn.Conv2d(12, channels, kernel_size=3, padding=1, bias=False),
            nn.BatchNorm2d(channels),
            nn.ReLU(inplace=True),
        )
        self.blocks = nn.Sequential(*[ResidualBlock(channels) for _ in range(num_blocks)])
        self.policy_head = nn.Sequential(
            nn.Conv2d(channels, 16, kernel_size=1, bias=False),
            nn.BatchNorm2d(16),
            nn.ReLU(inplace=True),
            nn.Flatten(),
            nn.Dropout(p=0.15),
            nn.Linear(16 * 8 * 8, num_moves),
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        x = self.stem(x)
        x = self.blocks(x)
        return self.policy_head(x)


class ChessMoveDataset(Dataset):
    """In-memory dataset of (12, 8, 8) tensors, target move indices, and sample weights."""

    def __init__(self, positions: list[np.ndarray], targets: list[int], weights: list[float] | None = None) -> None:
        self.X = np.stack(positions, axis=0).astype(np.float32)
        self.y = np.asarray(targets, dtype=np.int64)
        self.w = np.asarray(weights, dtype=np.float32) if weights is not None else np.ones(len(self.y), dtype=np.float32)

    def __len__(self) -> int:
        return len(self.y)

    def __getitem__(self, idx: int) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
        return (
            torch.from_numpy(self.X[idx]),
            torch.tensor(self.y[idx], dtype=torch.long),
            torch.tensor(self.w[idx], dtype=torch.float32),
        )


def fetch_lichess_pgns(
    username: str,
    max_games: int = 300,
    perf_type: str | None = None,
    token: str | None = None,
    timeout: int = 60,
) -> str:
    """Download public PGN games for a Lichess username."""
    url = f"https://lichess.org/api/games/user/{username}"
    params: dict[str, str | int] = {
        "max": max_games,
        "pgnInJson": "false",
        "clocks": "false",
        "evals": "false",
        "opening": "true",
    }
    if perf_type:
        params["perfType"] = perf_type

    headers = {"Accept": "application/x-chess-pgn", "User-Agent": "cloud-hybrid-smart-bot/1.0"}
    if token:
        headers["Authorization"] = f"Bearer {token}"

    resp = requests.get(url, params=params, headers=headers, timeout=timeout)
    resp.raise_for_status()
    return resp.text


def iter_games(pgn_text: str) -> Iterator[chess.pgn.Game]:
    stream = io.StringIO(pgn_text)
    while True:
        game = chess.pgn.read_game(stream)
        if game is None:
            break
        yield game


def extract_training_samples(
    pgn_text: str,
    target_username: str | None = None,
    color_filter: str = "both",
    max_samples: int = 80_000,
) -> tuple[list[np.ndarray], list[str]]:
    """Extract (board_tensor, uci_move) pairs from PGN text for the target player."""
    target_lower = target_username.lower().strip() if target_username else None
    positions: list[np.ndarray] = []
    moves_uci: list[str] = []

    games_used = 0
    for game in iter_games(pgn_text):
        white = (game.headers.get("White") or "").lower().strip()
        black = (game.headers.get("Black") or "").lower().strip()
        variant = (game.headers.get("Variant") or "Standard").lower()
        if variant not in ("standard", ""):
            continue

        if target_lower:
            is_white = white == target_lower
            is_black = black == target_lower
            if not is_white and not is_black:
                continue
        else:
            is_white = True
            is_black = True

        if color_filter == "white":
            is_black = False
        elif color_filter == "black":
            is_white = False

        if not is_white and not is_black:
            continue

        games_used += 1
        board = game.board()
        for move in game.mainline_moves():
            mover_is_target = (board.turn == chess.WHITE and is_white) or (
                board.turn == chess.BLACK and is_black
            )
            if mover_is_target:
                positions.append(board_to_tensor(board))
                moves_uci.append(move.uci())
                if len(positions) >= max_samples:
                    print(f"[INFO] Reached max_samples={max_samples} across {games_used} games.")
                    return positions, moves_uci
            board.push(move)

    print(f"[INFO] Extracted {len(positions)} positions from {games_used} games.")
    return positions, moves_uci


def build_vocab(moves_uci: list[str], min_count: int = 1, max_vocab: int = 4096) -> tuple[list[str], dict[str, int]]:
    """Build deterministic UCI vocabulary sorted by frequency descending."""
    counts = Counter(moves_uci)
    filtered = [(uci, c) for uci, c in counts.most_common() if c >= min_count]
    if max_vocab:
        filtered = filtered[:max_vocab]
    idx_to_uci = [uci for uci, _ in filtered]
    uci_to_idx = {uci: idx for idx, uci in enumerate(idx_to_uci)}
    return idx_to_uci, uci_to_idx


def train(args: argparse.Namespace) -> None:
    target_username = args.username or os.getenv("TARGET_USERNAME", "").strip()
    if args.pgn:
        pgn_path = Path(args.pgn)
        if not pgn_path.exists():
            raise FileNotFoundError(f"PGN file not found: {pgn_path}")
        pgn_text = pgn_path.read_text(encoding="utf-8", errors="ignore")
        print(f"[INFO] Loaded PGN from {pgn_path}")
    else:
        if not target_username:
            raise ValueError("Provide --username (or set TARGET_USERNAME) or supply --pgn.")
        print(f"[INFO] Fetching up to {args.max_games} games for '{target_username}' from Lichess...")
        pgn_text = fetch_lichess_pgns(
            username=target_username,
            max_games=args.max_games,
            perf_type=args.perf_type,
            token=os.getenv("LICHESS_TOKEN") or None,
        )

    positions, moves_uci = extract_training_samples(
        pgn_text,
        target_username=target_username if (args.filter_player and target_username) else None,
        color_filter=args.color,
        max_samples=args.max_samples,
    )
    if len(positions) < 20:
        raise RuntimeError(
            f"Not enough training positions extracted ({len(positions)}). "
            "Check --username spelling or provide a larger PGN file."
        )

    idx_to_uci, uci_to_idx = build_vocab(moves_uci, min_count=args.min_move_count, max_vocab=args.max_vocab)
    kept_positions: list[np.ndarray] = []
    kept_targets: list[int] = []
    for pos, uci in zip(positions, moves_uci):
        if uci in uci_to_idx:
            kept_positions.append(pos)
            kept_targets.append(uci_to_idx[uci])

    print(f"[INFO] Vocabulary size: {len(idx_to_uci)} | Training positions kept: {len(kept_targets)}")

    dataset = ChessMoveDataset(kept_positions, kept_targets)
    val_size = max(1, int(len(dataset) * 0.1)) if len(dataset) >= 10 else 0
    train_size = len(dataset) - val_size
    if val_size > 0:
        train_ds, val_ds = random_split(
            dataset,
            [train_size, val_size],
            generator=torch.Generator().manual_seed(args.seed),
        )
        val_loader = DataLoader(val_ds, batch_size=args.batch_size, shuffle=False)
    else:
        train_ds = dataset
        val_loader = None

    train_loader = DataLoader(train_ds, batch_size=args.batch_size, shuffle=True)

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    print(f"[INFO] Training on device: {device}")

    model = ChessCloneCNN(
        num_moves=len(idx_to_uci),
        channels=args.channels,
        num_blocks=args.blocks,
    ).to(device)

    criterion = nn.CrossEntropyLoss(label_smoothing=0.05, reduction="none")
    optimizer = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=1e-4)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=max(1, args.epochs))

    best_val_loss = float("inf")
    patience = 4
    epochs_no_improve = 0
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    ckpt_path = output_dir / "clone_model.pt"
    vocab_path = Path(args.vocab_out)

    for epoch in range(1, args.epochs + 1):
        model.train()
        total_loss = 0.0
        total_correct = 0
        total_top3 = 0
        total_items = 0

        for xb, yb, wb in train_loader:
            xb, yb, wb = xb.to(device), yb.to(device), wb.to(device)
            optimizer.zero_grad()
            logits = model(xb)
            per_sample_loss = criterion(logits, yb)
            loss = (per_sample_loss * wb).mean()
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), max_norm=2.0)
            optimizer.step()

            total_loss += loss.item() * xb.size(0)
            total_correct += (logits.argmax(dim=1) == yb).sum().item()
            k = min(3, logits.size(1))
            top3 = logits.topk(k, dim=1).indices
            total_top3 += (top3 == yb.unsqueeze(1)).any(dim=1).sum().item()
            total_items += xb.size(0)

        scheduler.step()
        train_loss = total_loss / max(1, total_items)
        train_acc = total_correct / max(1, total_items)
        train_top3 = total_top3 / max(1, total_items)

        if val_loader is not None:
            model.eval()
            val_loss_sum = 0.0
            val_correct = 0
            val_top3 = 0
            val_items = 0
            with torch.no_grad():
                for xb, yb, wb in val_loader:
                    xb, yb, wb = xb.to(device), yb.to(device), wb.to(device)
                    logits = model(xb)
                    loss = (criterion(logits, yb) * wb).mean()
                    val_loss_sum += loss.item() * xb.size(0)
                    val_correct += (logits.argmax(dim=1) == yb).sum().item()
                    k = min(3, logits.size(1))
                    top3 = logits.topk(k, dim=1).indices
                    val_top3 += (top3 == yb.unsqueeze(1)).any(dim=1).sum().item()
                    val_items += xb.size(0)
            val_loss = val_loss_sum / max(1, val_items)
            val_acc = val_correct / max(1, val_items)
            val_top3 = val_top3 / max(1, val_items)
            print(
                f"Epoch {epoch:02d}/{args.epochs} | "
                f"train_loss={train_loss:.4f} top1={train_acc:.3f} top3={train_top3:.3f} | "
                f"val_loss={val_loss:.4f} top1={val_acc:.3f} top3={val_top3:.3f}"
            )
            score = val_loss
        else:
            print(
                f"Epoch {epoch:02d}/{args.epochs} | "
                f"train_loss={train_loss:.4f} top1={train_acc:.3f} top3={train_top3:.3f}"
            )
            score = train_loss

        if score < best_val_loss - 1e-4:
            best_val_loss = score
            epochs_no_improve = 0
            torch.save(
                {
                    "state_dict": model.state_dict(),
                    "num_moves": len(idx_to_uci),
                    "channels": args.channels,
                    "num_blocks": args.blocks,
                    "target_username": target_username or "unknown",
                    "color_filter": args.color,
                    "epochs": args.epochs,
                },
                ckpt_path,
            )
        else:
            epochs_no_improve += 1
            if val_loader is not None and epochs_no_improve >= patience:
                print(f"[INFO] Early stopping triggered after {patience} epochs without improvement.")
                break

    np.savez_compressed(
        vocab_path,
        idx_to_uci=np.asarray(idx_to_uci, dtype=str),
        metadata=json.dumps({"target_username": target_username or "unknown", "vocab_size": len(idx_to_uci)}),
    )
    print(f"[OK] Saved checkpoint -> {ckpt_path}")
    print(f"[OK] Saved vocabulary -> {vocab_path}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Train a personalized chess clone CNN from PGN games.")
    parser.add_argument("--username", type=str, default=None, help="Target Lichess username (or TARGET_USERNAME env).")
    parser.add_argument("--pgn", type=str, default=None, help="Optional local PGN file instead of downloading.")
    parser.add_argument("--max-games", type=int, default=300, help="Max games to download from Lichess.")
    parser.add_argument("--perf-type", type=str, default=None, help="Optional Lichess perfType filter (e.g. rapid,blitz).")
    parser.add_argument("--color", choices=["both", "white", "black"], default="both", help="Which color moves to learn.")
    parser.add_argument("--no-filter-player", dest="filter_player", action="store_false", help="Train on all moves in PGN.")
    parser.set_defaults(filter_player=True)
    parser.add_argument("--max-samples", type=int, default=80_000, help="Maximum training positions.")
    parser.add_argument("--min-move-count", type=int, default=1, help="Minimum frequency for a move to enter vocab.")
    parser.add_argument("--max-vocab", type=int, default=4096, help="Maximum vocabulary size.")
    parser.add_argument("--channels", type=int, default=64, help="CNN residual block channels.")
    parser.add_argument("--blocks", type=int, default=3, help="Number of residual blocks.")
    parser.add_argument("--epochs", type=int, default=12, help="Training epochs.")
    parser.add_argument("--batch-size", type=int, default=128, help="Batch size.")
    parser.add_argument("--lr", type=float, default=1e-3, help="Learning rate.")
    parser.add_argument("--seed", type=int, default=42, help="Random seed.")
    parser.add_argument("--output-dir", type=str, default="training/artifacts", help="Directory for clone_model.pt.")
    parser.add_argument("--vocab-out", type=str, default="vocab.npz", help="Output path for vocab.npz.")
    return parser.parse_args()


if __name__ == "__main__":
    train(parse_args())
