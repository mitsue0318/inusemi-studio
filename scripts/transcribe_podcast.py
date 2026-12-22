#!/usr/bin/env python3
"""ポッドキャスト高精度文字起こしパイプライン（docs/podcast_edit_rules.md 第6章ルール8準拠）。

機能:
1. 2トラック個別文字起こし（MIC1=やのしん / MIC2=ミツエ）→ 話者ラベル付きタイムスタンプ結合
2. ffmpeg 経由の軽量下処理（highpass=110Hz + loudnorm → 16kHz mono float32 PCM、PyAVエラー回避）
3. 30分以上の長尺は 12分チャンク自動分割（タイムスタンプドリフト防止）
4. faster-whisper 推奨設定（medium / large-v3-turbo, condition_on_previous_text=False, vad_filter=True 400ms）
5. 番組固有 initial_prompt 辞書 & 後処理誤変換自動置換辞書（国宝プリン→国王プリン 等）
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
from pathlib import Path
from typing import Any

import numpy as np

INUSEMI_INITIAL_PROMPT = (
    "うちの犬が蝉を食った、犬蝉、MY DOG ATE A CICADA、やのしん、ミツエ、"
    "北海道三笠市、湯元温泉、湯の元温泉、国王プリン、杉浦さん、北海熊五郎、藤沢、"
    "カネタ、カネタのラー油、サウナ、ととのう、ザっくりととのうサウナ入門、"
    "生成AI、Suno、RIZIN、シーシャ、86世代、プレッシャー世代、Making the Road、BUMP OF CHICKEN"
)

# 必須自動置換辞書（文脈確認用ログも出力可能）
CORRECTION_DICT: list[tuple[str, str]] = [
    (r"国宝プリン", "国王プリン"),
    (r"いぬぜみ", "犬蝉"),
    (r"(?:金太|カネ太)", "カネタ"),
]


def apply_transcript_corrections(text: str) -> tuple[str, list[dict[str, str]]]:
    """ルールベースの誤変換自動置換を適用し、置換履歴を返す。"""
    changes: list[dict[str, str]] = []
    out = text
    for pattern, repl in CORRECTION_DICT:
        for m in re.finditer(pattern, out):
            changes.append({"from": m.group(0), "to": repl, "context": out[:80]})
        out = re.sub(pattern, repl, out)
    return out, changes


def get_audio_duration(audio_path: Path) -> float:
    cmd = [
        "ffprobe",
        "-v",
        "quiet",
        "-print_format",
        "json",
        "-show_format",
        str(audio_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=True)
    info = json.loads(res.stdout)
    return float(info.get("format", {}).get("duration", 0.0))


def decode_audio_for_whisper(
    audio_path: Path,
    start_sec: float = 0.0,
    duration_sec: float | None = None,
    highpass_hz: int = 110,
    apply_loudnorm: bool = True,
) -> np.ndarray:
    """ffmpeg で下処理（highpass + loudnorm）を施し、16kHz mono float32 PCM として読み込む。"""
    filters = [f"highpass=f={highpass_hz}"]
    if apply_loudnorm:
        filters.append("loudnorm=I=-16:TP=-1.5:LRA=11")

    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error"]
    if start_sec > 0:
        cmd += ["-ss", f"{start_sec:.3f}"]
    if duration_sec is not None:
        cmd += ["-t", f"{duration_sec:.3f}"]
    cmd += [
        "-i",
        str(audio_path),
        "-af",
        ",".join(filters),
        "-f",
        "f32le",
        "-ac",
        "1",
        "-ar",
        "16000",
        "pipe:1",
    ]
    res = subprocess.run(cmd, capture_output=True, check=True)
    return np.frombuffer(res.stdout, dtype=np.float32)


def transcribe_single_track(
    model: Any,
    audio_path: Path,
    speaker_label: str = "",
    initial_prompt: str = INUSEMI_INITIAL_PROMPT,
    word_timestamps: bool = False,
    chunk_sec: int = 720,  # 12分チャンク（30分超で有効）
    highpass_hz: int = 110,
    vad_min_silence_ms: int = 400,
) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    """1本のトラックをルール8仕様で文字起こしし、セグメント一覧と置換ログを返す。"""
    total_dur = get_audio_duration(audio_path)
    use_chunks = total_dur >= 1800.0  # 30分以上は分割

    windows: list[tuple[float, float | None]] = []
    if use_chunks:
        t = 0.0
        while t < total_dur:
            windows.append((t, min(float(chunk_sec), total_dur - t)))
            t += chunk_sec
    else:
        windows.append((0.0, None))

    all_segments: list[dict[str, Any]] = []
    all_changes: list[dict[str, str]] = []

    for offset, win_dur in windows:
        pcm = decode_audio_for_whisper(
            audio_path,
            start_sec=offset,
            duration_sec=win_dur,
            highpass_hz=highpass_hz,
            apply_loudnorm=True,
        )
        if len(pcm) == 0:
            continue

        segs, _info = model.transcribe(
            pcm,
            language="ja",
            initial_prompt=initial_prompt,
            condition_on_previous_text=False,
            vad_filter=True,
            vad_parameters={"min_silence_duration_ms": vad_min_silence_ms},
            word_timestamps=word_timestamps,
        )

        for seg in segs:
            raw_text = seg.text.strip()
            if not raw_text:
                continue
            fixed_text, changes = apply_transcript_corrections(raw_text)
            all_changes.extend(changes)

            item: dict[str, Any] = {
                "start": round(offset + float(seg.start), 2),
                "end": round(offset + float(seg.end), 2),
                "speaker": speaker_label,
                "text": fixed_text,
            }
            if word_timestamps and getattr(seg, "words", None):
                item["words"] = [
                    {
                        "word": apply_transcript_corrections(w.word)[0],
                        "start": round(offset + float(w.start), 2),
                        "end": round(offset + float(w.end), 2),
                    }
                    for w in seg.words
                ]
            all_segments.append(item)

    return all_segments, all_changes


def transcribe_tracks(
    track_specs: list[tuple[str, Path]],
    model_name: str = "medium",
    device: str = "cpu",
    compute_type: str = "int8",
    extra_prompt: str = "",
    word_timestamps: bool = False,
) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    """複数トラック（MIC1=やのしん / MIC2=ミツエ等）を個別認識し、時系列マージする。"""
    from faster_whisper import WhisperModel

    prompt = INUSEMI_INITIAL_PROMPT
    if extra_prompt:
        prompt = f"{prompt}、{extra_prompt}"

    model = WhisperModel(model_name, device=device, compute_type=compute_type)
    merged: list[dict[str, Any]] = []
    changes_all: list[dict[str, str]] = []

    for speaker_label, audio_path in track_specs:
        segs, ch = transcribe_single_track(
            model=model,
            audio_path=audio_path,
            speaker_label=speaker_label,
            initial_prompt=prompt,
            word_timestamps=word_timestamps,
        )
        merged.extend(segs)
        changes_all.extend(ch)

    merged.sort(key=lambda x: (x["start"], x["end"]))
    return merged, changes_all


def format_transcript_lines(segments: list[dict[str, Any]]) -> str:
    lines: list[str] = []
    for seg in segments:
        spk = f"[{seg['speaker']}] " if seg.get("speaker") else ""
        lines.append(f"[{seg['start']:07.2f} -> {seg['end']:07.2f}] {spk}{seg['text']}")
    return "\n".join(lines) + ("\n" if lines else "")


def parse_track_args(raw_tracks: list[str]) -> list[tuple[str, Path]]:
    specs: list[tuple[str, Path]] = []
    for item in raw_tracks:
        if "=" in item and not Path(item).exists():
            label, path_str = item.split("=", 1)
            specs.append((label.strip(), Path(path_str.strip())))
        else:
            p = Path(item)
            specs.append(("", p))
    return specs


def main() -> None:
    parser = argparse.ArgumentParser(
        description="ルール8準拠 ポッドキャスト2トラック個別文字起こし＆自動校正"
    )
    parser.add_argument(
        "--tracks",
        nargs="+",
        required=True,
        help="音声トラック（例: 'やのしん=MIC1.WAV' 'ミツエ=MIC2.WAV'）",
    )
    parser.add_argument("--out", type=Path, required=True, help="出力テキストファイルパス")
    parser.add_argument(
        "--model",
        default="medium",
        choices=["small", "medium", "large-v3-turbo", "large-v3"],
        help="faster-whisper モデル (標準: medium / 精度重視: large-v3-turbo)",
    )
    parser.add_argument("--device", default="cpu", help="cpu または cuda")
    parser.add_argument("--compute-type", default="int8", help="int8 / float16 等")
    parser.add_argument("--extra-prompt", default="", help="追加の固有名詞（カンマ区切り）")
    parser.add_argument("--word-timestamps", action="store_true", help="単語タイムスタンプJSONも出力")
    args = parser.parse_args()

    specs = parse_track_args(args.tracks)
    merged, changes = transcribe_tracks(
        track_specs=specs,
        model_name=args.model,
        device=args.device,
        compute_type=args.compute_type,
        extra_prompt=args.extra_prompt,
        word_timestamps=args.word_timestamps,
    )

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(format_transcript_lines(merged), encoding="utf-8")

    if args.word_timestamps:
        json_out = args.out.with_suffix(".words.json")
        json_out.write_text(json.dumps(merged, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"文字起こし完了: {args.out} ({len(merged)}行 / 自動置換: {len(changes)}件)")
    if changes:
        for c in changes[:10]:
            print(f"  [置換] {c['from']} -> {c['to']} ({c['context']})")


if __name__ == "__main__":
    main()
