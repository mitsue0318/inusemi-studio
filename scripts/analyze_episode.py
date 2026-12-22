#!/usr/bin/env python3
"""ポッドキャスト録音・編集データ 数値分析＆改善レポート生成スクリプト。

各エピソードの音声ファイル（WAV/MP3/M4A、複数トラック対応）と
文字起こし（[start -> end] text 形式）を解析し、
音量ピーク・極小音量区間・ノイズフロア・沈黙分布・フィラー・口癖・発話速度を
JSON形式で出力する。
"""

from __future__ import annotations

import argparse
import json
import math
import re
import subprocess
from collections import Counter, defaultdict
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any

import numpy as np

JST = timezone(timedelta(hours=9))

# 日本語ポッドキャスト向け フィラー＆口癖辞書
FILLER_PATTERNS: list[tuple[str, str, str]] = [
    # (ラベル, カテゴリ, 正規表現)
    ("えー / えーと", "フィラー", r"(?:えー+|えっと|えーっと)"),
    ("あのー / あの", "フィラー", r"(?:あのー+|(?<![ぁ-んァ-ヶー一-龠])あの(?=[、,\s]))"),
    ("そのー / その", "フィラー", r"(?:そのー+|(?<![ぁ-んァ-ヶー一-龠])その(?=[、,\s]))"),
    ("うーん", "フィラー", r"(?:うーん+|んー+)"),
    ("まあ", "フィラー", r"(?<![ぁ-んァ-ヶー一-龠])ま+あ(?=[、,\s]|$)"),
    ("なんか", "フィラー", r"なんか"),
    ("というか / っていうか", "フィラー", r"(?:っていうか|ていうか|というか|つか)"),
    ("こう（つなぎ）", "フィラー", r"(?<![ぁ-んァ-ヶー一-龠])こう(?=[、,\s])"),
    ("〜みたいな", "口癖", r"みたいな"),
    ("〜的な", "口癖", r"的な"),
    ("マジで / マジ", "口癖", r"マジ(?:で)?"),
    ("ヤバい / ヤバ", "口癖", r"(?:ヤバい|やばい|ヤバ|やば)"),
    ("確かに", "口癖", r"(?:確かに|たしかに)"),
    ("なるほど", "口癖", r"なるほど"),
    ("めっちゃ", "口癖", r"めっちゃ"),
    ("すごい / すごく", "口癖", r"(?:すごい|すごく)"),
    ("本当に / ホント", "口癖", r"(?:本当に|ほんとに|ホント)"),
    ("ちなみに", "口癖", r"ちなみに"),
    ("ぶっちゃけ", "口癖", r"ぶっちゃけ"),
    ("要は / つまり", "口癖", r"(?:要は|つまり)"),
]

TRANSCRIPT_LINE_RE = re.compile(
    r"^\[(\d+(?:\.\d+)?)\s*->\s*(\d+(?:\.\d+)?)\]\s*(.*)$"
)


def fmt_time(sec: float) -> str:
    sec = max(0, int(round(sec)))
    m, s = divmod(sec, 60)
    h, m = divmod(m, 60)
    if h > 0:
        return f"{h:d}:{m:02d}:{s:02d}"
    return f"{m:02d}:{s:02d}"


def probe_audio(audio_path: Path) -> dict[str, Any]:
    cmd = [
        "ffprobe",
        "-v",
        "quiet",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(audio_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=True)
    info = json.loads(res.stdout)
    fmt = info.get("format", {})
    streams = [s for s in info.get("streams", []) if s.get("codec_type") == "audio"]
    stream = streams[0] if streams else {}
    return {
        "duration_sec": float(fmt.get("duration", 0.0)),
        "sample_rate": int(stream.get("sample_rate", 48000)),
        "channels": int(stream.get("channels", 1)),
        "bit_rate": int(fmt.get("bit_rate", 0) or 0),
        "size_mb": round(audio_path.stat().st_size / (1024 * 1024), 2),
    }


def measure_loudnorm(audio_path: Path) -> dict[str, float]:
    """ffmpeg loudnorm フィルタで Integrated LUFS / True Peak / LRA を測定する。"""
    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-i",
        str(audio_path),
        "-af",
        "loudnorm=I=-16:TP=-1.5:LRA=11:print_format=json",
        "-f",
        "null",
        "-",
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    stderr = res.stderr
    match = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", stderr, re.DOTALL)
    if not match:
        return {"integrated_lufs": -99.0, "true_peak_db": -99.0, "lra_lu": 0.0}
    data = json.loads(match.group(0))
    return {
        "integrated_lufs": round(float(data.get("input_i", -99.0)), 2),
        "true_peak_db": round(float(data.get("input_tp", -99.0)), 2),
        "lra_lu": round(float(data.get("input_lra", 0.0)), 2),
    }


def measure_low_rumble_ratio(audio_path: Path, duration_sec: float) -> float:
    """冒頭・中盤のサンプルから 120Hz 未満の低周波ノイズ割合(%)を推定する。"""
    sample_start = min(60.0, max(0.0, duration_sec * 0.1))
    cmd_full = [
        "ffmpeg", "-hide_banner", "-ss", str(sample_start), "-t", "60",
        "-i", str(audio_path), "-f", "s16le", "-ac", "1", "-ar", "16000", "pipe:1",
    ]
    cmd_low = [
        "ffmpeg", "-hide_banner", "-ss", str(sample_start), "-t", "60",
        "-i", str(audio_path), "-af", "lowpass=f=120",
        "-f", "s16le", "-ac", "1", "-ar", "16000", "pipe:1",
    ]
    raw_full = subprocess.run(cmd_full, capture_output=True).stdout
    raw_low = subprocess.run(cmd_low, capture_output=True).stdout
    if not raw_full or not raw_low:
        return 0.0
    arr_full = np.frombuffer(raw_full, dtype=np.int16).astype(np.float64)
    arr_low = np.frombuffer(raw_low, dtype=np.int16).astype(np.float64)
    e_full = float(np.mean(arr_full ** 2)) + 1e-12
    e_low = float(np.mean(arr_low ** 2))
    return round(min(100.0, (e_low / e_full) * 100.0), 1)


def analyze_audio_stream(
    audio_path: Path,
    track_name: str,
    bucket_sec: int = 15,
    silence_thresh_db: float = -42.0,
) -> dict[str, Any]:
    """音声ファイルを 100ms フレーム単位でストリーミング解析する。"""
    meta = probe_audio(audio_path)
    loud = measure_loudnorm(audio_path)
    rumble_pct = measure_low_rumble_ratio(audio_path, meta["duration_sec"])

    sr = 48000
    frame_sec = 0.1  # 100ms
    frame_samples = int(sr * frame_sec)
    bytes_per_frame = frame_samples * 2  # int16 mono

    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(audio_path),
        "-f",
        "s16le",
        "-ac",
        "1",
        "-ar",
        str(sr),
        "pipe:1",
    ]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE)
    assert proc.stdout is not None

    frame_rms_db: list[float] = []
    frame_peak_db: list[float] = []
    read_chunk = bytes_per_frame * 100  # 10秒分ずつ読む
    leftover = b""

    while True:
        chunk = proc.stdout.read(read_chunk)
        if not chunk:
            break
        data = leftover + chunk
        usable = (len(data) // bytes_per_frame) * bytes_per_frame
        leftover = data[usable:]
        if usable == 0:
            continue
        samples = np.frombuffer(data[:usable], dtype=np.int16).astype(np.float32) / 32768.0
        frames = samples.reshape(-1, frame_samples)
        rms = np.sqrt(np.mean(frames ** 2, axis=1) + 1e-12)
        peak = np.max(np.abs(frames), axis=1) + 1e-12
        rms_db = 20.0 * np.log10(rms)
        peak_db = 20.0 * np.log10(peak)
        frame_rms_db.extend(rms_db.tolist())
        frame_peak_db.extend(peak_db.tolist())

    proc.wait()

    rms_arr = np.array(frame_rms_db, dtype=np.float32)
    peak_arr = np.array(frame_peak_db, dtype=np.float32)
    total_frames = len(rms_arr)
    if total_frames == 0:
        raise RuntimeError(f"音声フレームが読み取れませんでした: {audio_path}")

    # ノイズフロア & 発話基準RMS
    noise_floor_db = round(float(np.percentile(rms_arr, 10)), 1)
    speech_mask = rms_arr > silence_thresh_db
    speech_frames = rms_arr[speech_mask]
    median_speech_rms_db = (
        round(float(np.median(speech_frames)), 1) if len(speech_frames) > 0 else -30.0
    )

    # タイムラインバケット (15秒ごと)
    frames_per_bucket = int(bucket_sec / frame_sec)
    timeline: list[dict[str, Any]] = []
    for idx in range(0, total_frames, frames_per_bucket):
        r_slice = rms_arr[idx : idx + frames_per_bucket]
        p_slice = peak_arr[idx : idx + frames_per_bucket]
        sil_ratio = float(np.mean(r_slice <= silence_thresh_db)) * 100.0
        timeline.append(
            {
                "t": round(idx * frame_sec, 1),
                "label": fmt_time(idx * frame_sec),
                "rms_db": round(float(np.mean(r_slice)), 1),
                "peak_db": round(float(np.max(p_slice)), 1),
                "silence_pct": round(sil_ratio, 1),
            }
        )

    # ピーク（音割れ危険）ゾーン検出: peak >= -1.5 dBFS
    peak_events: list[dict[str, Any]] = []
    hot_indices = np.where(peak_arr >= -1.5)[0]
    if len(hot_indices) > 0:
        grp_start = int(hot_indices[0])
        grp_end = int(hot_indices[0])
        grp_max = float(peak_arr[grp_start])
        for i in hot_indices[1:]:
            i = int(i)
            if (i - grp_end) * frame_sec <= 2.0:
                grp_end = i
                grp_max = max(grp_max, float(peak_arr[i]))
            else:
                peak_events.append(
                    {
                        "start": round(grp_start * frame_sec, 1),
                        "end": round((grp_end + 1) * frame_sec, 1),
                        "time_label": fmt_time(grp_start * frame_sec),
                        "peak_db": round(grp_max, 2),
                        "severity": "danger" if grp_max >= -0.5 else "warning",
                        "track": track_name,
                    }
                )
                grp_start = grp_end = i
                grp_max = float(peak_arr[i])
        peak_events.append(
            {
                "start": round(grp_start * frame_sec, 1),
                "end": round((grp_end + 1) * frame_sec, 1),
                "time_label": fmt_time(grp_start * frame_sec),
                "peak_db": round(grp_max, 2),
                "severity": "danger" if grp_max >= -0.5 else "warning",
                "track": track_name,
            }
        )
    peak_events.sort(key=lambda x: x["peak_db"], reverse=True)

    # 沈黙区間（無音分布）検出: rms <= silence_thresh_db が 0.4秒以上連続
    silences: list[dict[str, Any]] = []
    in_sil = False
    s_start = 0
    for i, val in enumerate(rms_arr):
        if val <= silence_thresh_db and not in_sil:
            in_sil = True
            s_start = i
        elif val > silence_thresh_db and in_sil:
            in_sil = False
            dur = (i - s_start) * frame_sec
            if dur >= 0.4:
                silences.append(
                    {
                        "start": round(s_start * frame_sec, 1),
                        "end": round(i * frame_sec, 1),
                        "duration": round(dur, 1),
                        "time_label": fmt_time(s_start * frame_sec),
                    }
                )
    if in_sil:
        dur = (total_frames - s_start) * frame_sec
        if dur >= 0.4:
            silences.append(
                {
                    "start": round(s_start * frame_sec, 1),
                    "end": round(total_frames * frame_sec, 1),
                    "duration": round(dur, 1),
                    "time_label": fmt_time(s_start * frame_sec),
                }
            )

    sil_short = sum(1 for s in silences if 0.4 <= s["duration"] < 0.8)
    sil_mid = sum(1 for s in silences if 0.8 <= s["duration"] < 1.5)
    sil_long = sum(1 for s in silences if s["duration"] >= 1.5)
    total_silence_pct = round(float(np.mean(~speech_mask)) * 100.0, 1)

    return {
        "track": track_name,
        "meta": meta,
        "loudness": loud,
        "noise_floor_db": noise_floor_db,
        "median_speech_rms_db": median_speech_rms_db,
        "low_rumble_pct": rumble_pct,
        "total_silence_pct": total_silence_pct,
        "silence_buckets": {
            "0.4_to_0.8s": sil_short,
            "0.8_to_1.5s": sil_mid,
            "over_1.5s": sil_long,
        },
        "longest_silences": sorted(silences, key=lambda x: x["duration"], reverse=True)[:12],
        "peak_events": peak_events[:30],
        "peak_count_total": len(peak_events),
        "timeline": timeline,
        "_rms_arr": rms_arr,  # 内部用（JSON出力時に除外）
    }


def detect_quiet_speech_zones(
    rms_arr: np.ndarray,
    median_speech_rms_db: float,
    transcript_segments: list[dict[str, Any]],
    track_name: str,
    frame_sec: float = 0.1,
) -> list[dict[str, Any]]:
    """文字起こしで発話があるのに音量が極端に小さい（聞こえにくい）区間を検出する。"""
    # 基準: 中央値から -9.5dB 以上小さい、または絶対値 -36 dBFS 未満（かつ完全無音 -52dBFS より上）
    quiet_threshold = min(median_speech_rms_db - 9.5, -27.0)
    quiet_zones: list[dict[str, Any]] = []

    if transcript_segments:
        for seg in transcript_segments:
            s_idx = max(0, int(seg["start"] / frame_sec))
            e_idx = min(len(rms_arr), int(seg["end"] / frame_sec))
            if e_idx <= s_idx:
                continue
            seg_rms = rms_arr[s_idx:e_idx]
            active = seg_rms[seg_rms > -50.0]
            if len(active) < max(1, int(len(seg_rms) * 0.3)):
                # このマイクでは発話していない（相手話者の発話区間）ためスキップ
                continue
            mean_db = float(np.mean(active))
            if mean_db < quiet_threshold and (seg["end"] - seg["start"]) >= 0.8:
                quiet_zones.append(
                    {
                        "start": seg["start"],
                        "end": seg["end"],
                        "time_label": fmt_time(seg["start"]),
                        "rms_db": round(mean_db, 1),
                        "diff_from_median_db": round(mean_db - median_speech_rms_db, 1),
                        "track": track_name,
                        "text": seg["text"][:60],
                    }
                )
    else:
        # 文字起こしがない場合は波形のみから -48dB ~ quiet_threshold の区間を拾う
        mask = (rms_arr > -48.0) & (rms_arr < quiet_threshold)
        idx = np.where(mask)[0]
        if len(idx) > 0:
            gs = ge = int(idx[0])
            vals = [float(rms_arr[gs])]
            for i in idx[1:]:
                i = int(i)
                if i - ge <= 5:
                    ge = i
                    vals.append(float(rms_arr[i]))
                else:
                    if (ge - gs) * frame_sec >= 1.5:
                        m = float(np.mean(vals))
                        quiet_zones.append(
                            {
                                "start": round(gs * frame_sec, 1),
                                "end": round(ge * frame_sec, 1),
                                "time_label": fmt_time(gs * frame_sec),
                                "rms_db": round(m, 1),
                                "diff_from_median_db": round(m - median_speech_rms_db, 1),
                                "track": track_name,
                                "text": "",
                            }
                        )
                    gs = ge = i
                    vals = [float(rms_arr[i])]

    quiet_zones.sort(key=lambda x: x["rms_db"])
    return quiet_zones[:25]


SPEAKER_PREFIX_RE = re.compile(r"^\[([^\]]+)\]\s*(.*)$")


def parse_transcript(transcript_path: Path) -> list[dict[str, Any]]:
    segments: list[dict[str, Any]] = []
    for line in transcript_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        m = TRANSCRIPT_LINE_RE.match(line.strip())
        if not m:
            continue
        start = float(m.group(1))
        end = float(m.group(2))
        text = m.group(3).strip()
        speaker = ""
        sm = SPEAKER_PREFIX_RE.match(text)
        if sm:
            speaker = sm.group(1).strip()
            text = sm.group(2).strip()
        if text:
            seg: dict[str, Any] = {"start": start, "end": end, "text": text}
            if speaker:
                seg["speaker"] = speaker
            segments.append(seg)
    return segments


def analyze_transcript(
    segments: list[dict[str, Any]], duration_sec: float
) -> dict[str, Any]:
    if not segments:
        return {"available": False}

    total_chars = sum(len(re.sub(r"\s+", "", s["text"])) for s in segments)
    dur_min = max(1.0, duration_sec / 60.0)
    avg_cpm = round(total_chars / dur_min, 1)

    filler_counts: Counter[str] = Counter()
    filler_categories: dict[str, str] = {}
    filler_examples: dict[str, list[dict[str, Any]]] = defaultdict(list)

    # 5分バケットごとのフィラー発生数 & 発話速度
    bucket_sec = 300
    num_buckets = max(1, int(math.ceil(duration_sec / bucket_sec)))
    bucket_fillers = [0] * num_buckets
    bucket_chars = [0] * num_buckets

    for seg in segments:
        b_idx = min(num_buckets - 1, max(0, int(seg["start"] // bucket_sec)))
        clean_text = re.sub(r"\s+", "", seg["text"])
        bucket_chars[b_idx] += len(clean_text)

        for label, cat, pattern in FILLER_PATTERNS:
            matches = re.findall(pattern, seg["text"])
            if matches:
                cnt = len(matches)
                filler_counts[label] += cnt
                filler_categories[label] = cat
                if cat == "フィラー":
                    bucket_fillers[b_idx] += cnt
                if len(filler_examples[label]) < 4:
                    filler_examples[label].append(
                        {
                            "time_label": fmt_time(seg["start"]),
                            "start": seg["start"],
                            "speaker": seg.get("speaker", ""),
                            "text": seg["text"][:70],
                        }
                    )

    total_fillers = sum(
        c for lbl, c in filler_counts.items() if filler_categories.get(lbl) == "フィラー"
    )
    total_kuchiguse = sum(
        c for lbl, c in filler_counts.items() if filler_categories.get(lbl) == "口癖"
    )

    items = []
    for label, count in filler_counts.most_common():
        items.append(
            {
                "label": label,
                "category": filler_categories[label],
                "count": count,
                "per_min": round(count / dur_min, 2),
                "examples": filler_examples[label],
            }
        )

    # 話者別集計
    by_speaker: dict[str, Any] = {}
    speaker_segs: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for seg in segments:
        spk = seg.get("speaker")
        if spk:
            speaker_segs[spk].append(seg)

    for spk, s_list in speaker_segs.items():
        spk_chars = sum(len(re.sub(r"\s+", "", s["text"])) for s in s_list)
        spk_dur_sec = sum(max(0.1, s["end"] - s["start"]) for s in s_list)
        spk_dur_min = max(0.5, spk_dur_sec / 60.0)
        spk_counts: Counter[str] = Counter()
        spk_cats: dict[str, str] = {}
        spk_examples: dict[str, list[dict[str, Any]]] = defaultdict(list)

        for seg in s_list:
            for label, cat, pattern in FILLER_PATTERNS:
                matches = re.findall(pattern, seg["text"])
                if matches:
                    cnt = len(matches)
                    spk_counts[label] += cnt
                    spk_cats[label] = cat
                    if len(spk_examples[label]) < 4:
                        spk_examples[label].append(
                            {
                                "time_label": fmt_time(seg["start"]),
                                "start": seg["start"],
                                "speaker": spk,
                                "text": seg["text"][:70],
                            }
                        )

        spk_fillers = sum(c for lbl, c in spk_counts.items() if spk_cats.get(lbl) == "フィラー")
        spk_kuchiguse = sum(c for lbl, c in spk_counts.items() if spk_cats.get(lbl) == "口癖")
        spk_items = [
            {
                "label": label,
                "category": spk_cats[label],
                "count": count,
                "per_min": round(count / dur_min, 2),
                "per_speaking_min": round(count / spk_dur_min, 2),
                "examples": spk_examples[label],
            }
            for label, count in spk_counts.most_common()
        ]
        by_speaker[spk] = {
            "segment_count": len(s_list),
            "total_chars": spk_chars,
            "speech_share_pct": round((spk_chars / max(1, total_chars)) * 100.0, 1),
            "speaking_min": round(spk_dur_min, 1),
            "avg_cpm": round(spk_chars / spk_dur_min, 1),
            "total_fillers": spk_fillers,
            "fillers_per_min": round(spk_fillers / dur_min, 2),
            "fillers_per_speaking_min": round(spk_fillers / spk_dur_min, 2),
            "total_kuchiguse": spk_kuchiguse,
            "kuchiguse_per_min": round(spk_kuchiguse / dur_min, 2),
            "items": spk_items,
        }

    pacing_timeline = []
    for i in range(num_buckets):
        start_s = i * bucket_sec
        end_s = min(duration_sec, (i + 1) * bucket_sec)
        win_min = max(0.5, (end_s - start_s) / 60.0)
        pacing_timeline.append(
            {
                "label": f"{fmt_time(start_s)}〜{fmt_time(end_s)}",
                "cpm": round(bucket_chars[i] / win_min, 1),
                "fillers": bucket_fillers[i],
                "fillers_per_min": round(bucket_fillers[i] / win_min, 2),
            }
        )

    return {
        "available": True,
        "segment_count": len(segments),
        "total_chars": total_chars,
        "avg_cpm": avg_cpm,
        "total_fillers": total_fillers,
        "fillers_per_min": round(total_fillers / dur_min, 2),
        "total_kuchiguse": total_kuchiguse,
        "kuchiguse_per_min": round(total_kuchiguse / dur_min, 2),
        "items": items,
        "by_speaker": by_speaker,
        "pacing_timeline": pacing_timeline,
    }


def attach_transcript_snippets(
    events: list[dict[str, Any]], segments: list[dict[str, Any]]
) -> None:
    if not segments:
        return
    for ev in events:
        if ev.get("text"):
            continue
        t = ev["start"]
        for seg in segments:
            if seg["start"] - 1.5 <= t <= seg["end"] + 1.5:
                ev["text"] = seg["text"][:60]
                break


QUESTION_RE = re.compile(
    r"(?:[？\?]$|(?:ですか|ますか|でしょうか|なの|かな|だろう|どう思う|どうです|なんで|なぜ|どんな|どっち|どれ|いつ|どこ|誰)[？\?]?$)"
)
TOPIC_SHIFT_RE = re.compile(
    r"(?:そういえば|ちなみに|ところで|話変わる|それはそうと|じゃあ次|次のコーナー|続いて|まずは|そもそも|てか|ひとつ目|二つ目|三つ目|お題|テーマ)"
)
BACKCHANNEL_RE = re.compile(
    r"^(?:うん+|はい+|へー+|なるほど(?:ね)?|たしかに|確かに|そうそう|わかる|わかります|マジで|ほんとに|ホント|すごい|いいね|いいっすね|そっか|あー+|おー+|えー+|そう(?:なん)?だ(?:よね)?|笑|あはは+|ふふ+)[！!。、\s]*$"
)


def analyze_conversation_dynamics(
    segments: list[dict[str, Any]],
    track_rms_list: list[tuple[str, np.ndarray, float]],
    duration_sec: float,
) -> dict[str, Any]:
    """2人の掛け合い・傾聴・話題振り・質問・ターン交代を数値化する。"""
    if len(track_rms_list) < 2 or not segments:
        return {"available": False}

    dur_min = max(1.0, duration_sec / 60.0)
    t1_name, r1, m1 = track_rms_list[0]
    t2_name, r2, m2 = track_rms_list[1]
    n_frames = min(len(r1), len(r2))
    r1 = r1[:n_frames]
    r2 = r2[:n_frames]

    # 1. 音響フレーム単位での「喋ってる / 聞き手 / 同時掛け合い」割合
    rel1 = r1 - m1
    rel2 = r2 - m2
    a1 = r1 > -42.0
    a2 = r2 > -42.0
    both_active = a1 & a2 & (np.abs(rel1 - rel2) <= 4.0)
    solo1 = a1 & (~both_active) & ((~a2) | (rel1 > rel2))
    solo2 = a2 & (~both_active) & ((~a1) | (rel2 >= rel1))

    active_total = int(np.sum(solo1 | solo2 | both_active)) or 1
    overlap_pct = round(float(np.sum(both_active)) / active_total * 100.0, 1)

    speak_pct = {
        t1_name: round(float(np.sum(solo1 | both_active)) / active_total * 100.0, 1),
        t2_name: round(float(np.sum(solo2 | both_active)) / active_total * 100.0, 1),
    }
    listen_pct = {
        t1_name: round(float(np.sum(solo2)) / active_total * 100.0, 1),
        t2_name: round(float(np.sum(solo1)) / active_total * 100.0, 1),
    }

    # 2. 文字起こしベース：質問・話題振り・相槌
    q_counts: Counter[str] = Counter()
    topic_counts: Counter[str] = Counter()
    back_counts: Counter[str] = Counter()
    q_examples: dict[str, list[dict[str, Any]]] = defaultdict(list)

    prev_end = 0.0
    prev_spk = None
    for seg in segments:
        spk = seg.get("speaker")
        if not spk:
            continue
        txt = seg["text"].strip()
        clean = re.sub(r"\s+", "", txt)
        gap = seg["start"] - prev_end

        is_backchannel = len(clean) <= 10 and bool(BACKCHANNEL_RE.match(clean))
        if is_backchannel and prev_spk and prev_spk != spk:
            back_counts[spk] += 1

        if QUESTION_RE.search(clean) and len(clean) >= 4:
            q_counts[spk] += 1
            if len(q_examples[spk]) < 3:
                q_examples[spk].append(
                    {"time_label": fmt_time(seg["start"]), "text": txt[:60]}
                )

        if (TOPIC_SHIFT_RE.search(clean) or (gap >= 1.2 and not is_backchannel and len(clean) >= 8)):
            topic_counts[spk] += 1

        prev_end = seg["end"]
        prev_spk = spk

    # 3. ターン交代・連続モノローグ (>= 45秒)
    turns: list[dict[str, Any]] = []
    for seg in segments:
        spk = seg.get("speaker")
        if not spk:
            continue
        if turns and turns[-1]["speaker"] == spk and (seg["start"] - turns[-1]["end"]) < 2.5:
            turns[-1]["end"] = seg["end"]
            turns[-1]["text"] += " " + seg["text"]
        else:
            turns.append(
                {
                    "speaker": spk,
                    "start": seg["start"],
                    "end": seg["end"],
                    "text": seg["text"],
                }
            )

    turn_switches = max(0, len(turns) - 1)
    turns_per_min = round(turn_switches / dur_min, 2)

    long_monologues = []
    turn_durs: dict[str, list[float]] = defaultdict(list)
    for trn in turns:
        dur = round(trn["end"] - trn["start"], 1)
        turn_durs[trn["speaker"]].append(dur)
        if dur >= 45.0:
            long_monologues.append(
                {
                    "speaker": trn["speaker"],
                    "time_label": fmt_time(trn["start"]),
                    "duration_sec": dur,
                    "text": trn["text"].strip()[:70],
                }
            )
    long_monologues.sort(key=lambda x: x["duration_sec"], reverse=True)

    total_q = max(1, sum(q_counts.values()))
    total_topic = max(1, sum(topic_counts.values()))
    total_back = max(1, sum(back_counts.values()))

    speakers_summary = {}
    for spk in [t1_name, t2_name]:
        durs = turn_durs.get(spk, [])
        speakers_summary[spk] = {
            "speaking_pct": speak_pct.get(spk, 0.0),
            "listening_pct": listen_pct.get(spk, 0.0),
            "topic_init_count": topic_counts.get(spk, 0),
            "topic_init_pct": round(topic_counts.get(spk, 0) / total_topic * 100.0, 1),
            "question_count": q_counts.get(spk, 0),
            "question_pct": round(q_counts.get(spk, 0) / total_q * 100.0, 1),
            "question_per_min": round(q_counts.get(spk, 0) / dur_min, 2),
            "backchannel_count": back_counts.get(spk, 0),
            "backchannel_pct": round(back_counts.get(spk, 0) / total_back * 100.0, 1),
            "avg_turn_sec": round(float(np.mean(durs)), 1) if durs else 0.0,
            "max_turn_sec": round(max(durs), 1) if durs else 0.0,
            "question_examples": q_examples.get(spk, []),
        }

    return {
        "available": True,
        "overlap_pct": overlap_pct,
        "turn_switches": turn_switches,
        "turns_per_min": turns_per_min,
        "long_monologues": long_monologues[:12],
        "long_monologue_count": len(long_monologues),
        "speakers": speakers_summary,
    }


def build_recommendations(
    primary_audio: dict[str, Any],
    all_peak_events: list[dict[str, Any]],
    quiet_zones: list[dict[str, Any]],
    transcript_stats: dict[str, Any],
    multi_track: dict[str, Any] | None,
) -> tuple[dict[str, Any], list[dict[str, str]]]:
    """改善スコア(100点満点)と具体的な改善アクションを生成する。"""
    recs: list[dict[str, str]] = []

    # 1. 音量・ダイナミクス (25点)
    dyn_score = 25
    danger_peaks = [p for p in all_peak_events if p["severity"] == "danger"]
    if danger_peaks:
        dyn_score -= min(12, len(danger_peaks) * 3)
        recs.append(
            {
                "priority": "high",
                "area": "音量ピーク（音割れ注意）",
                "title": f"-0.5 dBFS 超えのピークが {len(danger_peaks)} 箇所発生（{danger_peaks[0]['track']}）",
                "detail": f"最大 {danger_peaks[0]['peak_db']} dBFS（{danger_peaks[0]['time_label']}付近）。次回収録時はマイクゲインを 2〜3dB 下げるか、リミッターを推奨。",
            }
        )
    if len(quiet_zones) >= 5:
        dyn_score -= min(10, len(quiet_zones) // 2)
        recs.append(
            {
                "priority": "medium",
                "area": "極小音量（聞こえにくい箇所）",
                "title": f"発話中なのに極端に小さい区間を {len(quiet_zones)} 箇所検出",
                "detail": f"最小 {quiet_zones[0]['rms_db']} dBFS（{quiet_zones[0]['time_label']}）。マイクから顔を離して話した箇所のコンプ強化／個別ゲイン補正対象。",
            }
        )

    # 2. 聴きやすさ・ノイズ (25点)
    clarity_score = 25
    if primary_audio["noise_floor_db"] > -50.0:
        clarity_score -= 6
        recs.append(
            {
                "priority": "medium",
                "area": "環境ノイズ",
                "title": f"ノイズフロアが高め（{primary_audio['noise_floor_db']} dBFS）",
                "detail": "エアコン・PCファン等の定常ノイズを拾っている可能性。収録前の環境音チェックを推奨。",
            }
        )
    if primary_audio["low_rumble_pct"] > 18.0:
        clarity_score -= 5
        recs.append(
            {
                "priority": "low",
                "area": "低周波こもり",
                "title": f"120Hz未満の低音エネルギー比率が {primary_audio['low_rumble_pct']}%",
                "detail": "机の振動・吹かれ対策（ポップガード＆110Hzローカット下処理）が有効。",
            }
        )

    # 3. テンポ・間 (25点)
    pacing_score = 25
    over_15 = primary_audio["silence_buckets"]["over_1.5s"]
    if over_15 > 20:
        pacing_score -= min(10, (over_15 - 20) // 4 + 2)
        recs.append(
            {
                "priority": "low",
                "area": "長い沈黙",
                "title": f"1.5秒以上の無音が {over_15} 回発生",
                "detail": "意図的な間を除き、編集時に 0.36〜0.42秒へ詰めることでテンポ向上が見込めます。",
            }
        )

    # 4. フィラー・口癖 (25点)
    speech_score = 25
    if transcript_stats.get("available"):
        fpm = transcript_stats["fillers_per_min"]
        if fpm > 3.5:
            speech_score -= min(15, int((fpm - 3.0) * 3))
        elif fpm > 2.0:
            speech_score -= 5

        top_fillers = [
            x for x in transcript_stats["items"] if x["category"] == "フィラー"
        ][:2]
        if top_fillers:
            top_str = "・".join(f"「{x['label']}」({x['count']}回)" for x in top_fillers)
            recs.append(
                {
                    "priority": "medium" if fpm > 2.5 else "low",
                    "area": "フィラー・口癖",
                    "title": f"フィラー発生率 {fpm} 回/分（最多: {top_str}）",
                    "detail": "一文の言い出しで詰まった箇所を中心に、編集時のレベル2カット対象を確認。",
                }
            )

    if multi_track and abs(multi_track.get("balance_diff_db", 0.0)) > 3.0:
        dyn_score = max(0, dyn_score - 4)
        recs.append(
            {
                "priority": "high",
                "area": "話者間音量バランス",
                "title": f"トラック間で {abs(multi_track['balance_diff_db']):.1f} dB の音量差",
                "detail": f"統合前に {multi_track['quieter_track']} 側のゲインを持ち上げると聴き疲れが激減します。",
            }
        )

    total = max(0, min(100, dyn_score + clarity_score + pacing_score + speech_score))
    grade = "S" if total >= 90 else "A" if total >= 78 else "B" if total >= 65 else "C"

    scores = {
        "total": total,
        "grade": grade,
        "pillars": {
            "dynamics": max(0, dyn_score),
            "clarity": max(0, clarity_score),
            "pacing": max(0, pacing_score),
            "speech": max(0, speech_score),
        },
    }
    return scores, recs


def main() -> None:
    parser = argparse.ArgumentParser(description="ポッドキャスト録音データ数値分析ツール")
    parser.add_argument("--episode", required=True, help="エピソードID (例: ep001)")
    parser.add_argument("--title", default="", help="エピソードタイトル")
    parser.add_argument(
        "--audio",
        nargs="+",
        required=True,
        help="音声ファイルパス（label=path または path 形式）",
    )
    parser.add_argument("--transcript", type=Path, help="文字起こしテキストパス")
    parser.add_argument("--out", type=Path, required=True, help="出力JSONパス")
    args = parser.parse_args()

    segments: list[dict[str, Any]] = []
    if args.transcript and args.transcript.exists():
        segments = parse_transcript(args.transcript)

    tracks_result: list[dict[str, Any]] = []
    track_rms_list: list[tuple[str, np.ndarray, float]] = []
    all_quiet_zones: list[dict[str, Any]] = []
    all_peak_events: list[dict[str, Any]] = []

    for item in args.audio:
        if "=" in item and not Path(item).exists():
            label, path_str = item.split("=", 1)
        else:
            path_str = item
            label = Path(path_str).stem
        p = Path(path_str)
        res = analyze_audio_stream(p, track_name=label)
        rms_arr = res.pop("_rms_arr")
        track_rms_list.append((label, rms_arr, res["median_speech_rms_db"]))
        attach_transcript_snippets(res["peak_events"], segments)
        q_zones = detect_quiet_speech_zones(
            rms_arr, res["median_speech_rms_db"], segments, track_name=label
        )
        res["quiet_zones"] = q_zones
        tracks_result.append(res)
        all_quiet_zones.extend(q_zones)
        all_peak_events.extend(res["peak_events"])

    if len(track_rms_list) >= 2 and segments:
        frame_sec = 0.1
        for seg in segments:
            s_idx = max(0, int(seg["start"] / frame_sec))
            e_idx = int(seg["end"] / frame_sec)
            best_spk = track_rms_list[0][0]
            best_rel = -999.0
            for label, rms_arr, med_db in track_rms_list:
                ee = min(len(rms_arr), e_idx)
                if ee <= s_idx:
                    continue
                seg_mean = float(np.mean(rms_arr[s_idx:ee]))
                rel = seg_mean - med_db
                if rel > best_rel:
                    best_rel = rel
                    best_spk = label
            seg["speaker"] = best_spk

    primary = tracks_result[0]
    duration_sec = primary["meta"]["duration_sec"]
    transcript_stats = analyze_transcript(segments, duration_sec)
    conversation_stats = analyze_conversation_dynamics(segments, track_rms_list, duration_sec)

    multi_track = None
    if len(tracks_result) >= 2:
        t1, t2 = tracks_result[0], tracks_result[1]
        diff = round(t1["median_speech_rms_db"] - t2["median_speech_rms_db"], 1)
        multi_track = {
            "tracks": [t["track"] for t in tracks_result],
            "balance_diff_db": diff,
            "quieter_track": t2["track"] if diff > 0 else t1["track"],
        }

    all_quiet_zones.sort(key=lambda x: x["rms_db"])
    all_peak_events.sort(key=lambda x: x["peak_db"], reverse=True)

    scores, recs = build_recommendations(
        primary, all_peak_events, all_quiet_zones, transcript_stats, multi_track
    )

    if conversation_stats.get("available"):
        spks = conversation_stats["speakers"]
        spk_names = list(spks.keys())
        if len(spk_names) == 2:
            s1, s2 = spks[spk_names[0]], spks[spk_names[1]]
            if abs(s1["speaking_pct"] - s2["speaking_pct"]) >= 25.0:
                dominant = spk_names[0] if s1["speaking_pct"] > s2["speaking_pct"] else spk_names[1]
                recs.append(
                    {
                        "priority": "medium",
                        "area": "会話バランス",
                        "title": f"発話時間の偏り（{spk_names[0].split(' ')[0]} {s1['speaking_pct']}% vs {spk_names[1].split(' ')[0]} {s2['speaking_pct']}%）",
                        "detail": f"{dominant} が長めに話す傾向。聞き手側への質問を増やすと掛け合いがさらに活性化します。",
                    }
                )
        if conversation_stats["long_monologue_count"] >= 3:
            top_m = conversation_stats["long_monologues"][0]
            recs.append(
                {
                    "priority": "low",
                    "area": "連続トーク（独演）",
                    "title": f"45秒以上の連続トークが {conversation_stats['long_monologue_count']} 回発生",
                    "detail": f"最長 {top_m['duration_sec']}秒（{top_m['speaker']} @ {top_m['time_label']}）。途中に相槌や問いかけを挟むと聴きやすさUP。",
                }
            )

    output = {
        "episode": args.episode,
        "title": args.title or f"{args.episode} 録音・編集データ分析",
        "analyzed_at": datetime.now(JST).strftime("%Y-%m-%d %H:%M JST"),
        "duration_sec": round(duration_sec, 1),
        "duration_label": fmt_time(duration_sec),
        "scores": scores,
        "recommendations": recs,
        "multi_track": multi_track,
        "tracks": tracks_result,
        "combined_peak_events": all_peak_events[:30],
        "combined_quiet_zones": all_quiet_zones[:25],
        "transcript": transcript_stats,
        "conversation": conversation_stats,
    }

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"分析完了: {args.out} (総合スコア: {scores['total']} / {scores['grade']})")


if __name__ == "__main__":
    main()
