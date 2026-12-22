"""ポッドキャスト自動編集・文字起こし統合スクリプト（docs/podcast_edit_rules.md 準拠）。

1. 無音区間の短縮（ジャンプカット）とラウドネス正規化（-16 LUFS）
2. 第6章ルール8準拠の「2トラック個別文字起こし→話者ラベル付きマージ」
   「initial_prompt辞書」「誤変換自動置換辞書（国宝プリン→国王プリン等）」
"""

from __future__ import annotations

import argparse
import subprocess
from pathlib import Path

from transcribe_podcast import (
    CORRECTION_DICT,
    INUSEMI_INITIAL_PROMPT,
    apply_transcript_corrections,
    format_transcript_lines,
    parse_track_args,
    transcribe_tracks,
)


def jump_cut(
    input_path: Path,
    output_path: Path,
    min_silence_len_ms: int = 800,
    silence_thresh_db: int = -42,
    keep_silence_ms: int = 180,
    crossfade_ms: int = 30,
) -> None:
    """無音区間を検出して短縮し、自然なクロスフェードで結合する。"""
    from pydub import AudioSegment
    from pydub.silence import split_on_silence

    audio = AudioSegment.from_file(input_path)
    chunks = split_on_silence(
        audio,
        min_silence_len=min_silence_len_ms,
        silence_thresh=silence_thresh_db,
        keep_silence=keep_silence_ms,
    )

    if not chunks:
        audio.export(output_path, format=output_path.suffix.lstrip("."))
        return

    combined = chunks[0]
    for chunk in chunks[1:]:
        combined = combined.append(chunk, crossfade=crossfade_ms)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    combined.export(output_path, format="wav")


def normalize_loudness(input_wav: Path, output_mp3: Path, target_lufs: float = -16.0) -> None:
    """ffmpegのloudnormフィルタを用いてポッドキャスト標準の音圧に整える。"""
    output_mp3.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg",
        "-y",
        "-i",
        str(input_wav),
        "-af",
        f"loudnorm=I={target_lufs}:TP=-1.5:LRA=11",
        "-codec:a",
        "libmp3lame",
        "-b:a",
        "256k",
        str(output_mp3),
    ]
    subprocess.run(cmd, check=True)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="ポッドキャスト音声のジャンプカット＆音量均一化＋ルール8文字起こし"
    )
    parser.add_argument("input_file", type=Path, nargs="?", help="元音声ファイルのパス（wav/mp3/m4a等）")
    parser.add_argument("output_file", type=Path, nargs="?", help="書き出し先mp3ファイルのパス")
    parser.add_argument("--min-silence", type=int, default=800, help="カット対象の無音長さ(ms)")
    parser.add_argument("--keep-silence", type=int, default=180, help="前後に残す無音(ms)。合計2倍残る")
    parser.add_argument("--thresh", type=int, default=-42, help="無音判定のしきい値(dBFS)")

    # ルール8: 文字起こしオプション
    parser.add_argument(
        "--transcribe-tracks",
        nargs="+",
        help="2トラック個別文字起こし＆話者ラベル付きマージ（例: 'やのしん=MIC1.WAV' 'ミツエ=MIC2.WAV'）",
    )
    parser.add_argument("--transcript-out", type=Path, help="文字起こしテキスト出力先")
    parser.add_argument("--whisper-model", default="medium", help="medium / large-v3-turbo / small")
    parser.add_argument("--extra-prompt", default="", help="追加の固有名詞")
    parser.add_argument("--word-timestamps", action="store_true", help="単語タイムスタンプJSON出力")
    args = parser.parse_args()

    if args.input_file and args.output_file:
        temp_wav = args.output_file.with_suffix(".tmp.wav")
        try:
            print(f"ジャンプカット処理中: {args.input_file}")
            jump_cut(
                args.input_file,
                temp_wav,
                min_silence_len_ms=args.min_silence,
                silence_thresh_db=args.thresh,
                keep_silence_ms=args.keep_silence,
            )
            print(f"音量均一化・書き出し中: {args.output_file}")
            normalize_loudness(temp_wav, args.output_file)
            print("編集完了")
        finally:
            if temp_wav.exists():
                temp_wav.unlink()

    if args.transcribe_tracks:
        out_txt = args.transcript_out or Path("transcript_merged.txt")
        specs = parse_track_args(args.transcribe_tracks)
        merged, changes = transcribe_tracks(
            track_specs=specs,
            model_name=args.whisper_model,
            extra_prompt=args.extra_prompt,
            word_timestamps=args.word_timestamps,
        )
        out_txt.parent.mkdir(parents=True, exist_ok=True)
        out_txt.write_text(format_transcript_lines(merged), encoding="utf-8")
        print(f"文字起こし完了: {out_txt} ({len(merged)}行 / 自動置換: {len(changes)}件)")


if __name__ == "__main__":
    main()
