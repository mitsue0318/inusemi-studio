---
version: "alpha"
name: "犬蝉 Studio Web Tools"
description: "デジタル庁デザインシステム（DADS v2.18.4 / JIS X 8341-3:2016 / WCAG 2.2）の日本語可読性と Google DESIGN.md 仕様を統合した、スマホ特化ポッドキャスト制作ツールのデザインシステム。"
colors:
  primary: "#0052CC"
  on-primary: "#FFFFFF"
  secondary: "#E2E8F0"
  on-secondary: "#0F172A"
  tertiary: "#0284C7"
  on-tertiary: "#FFFFFF"
  success: "#15803D"
  on-success: "#FFFFFF"
  warning: "#B45309"
  on-warning: "#FFFFFF"
  error: "#B91C1C"
  on-error: "#FFFFFF"
  light:
    background: "#F8FAFC"
    content: "#F1F5F9"
    surface: "#FFFFFF"
    on-surface: "#0F172A"
    muted: "#475569"
    border: "#CBD5E1"
  dark:
    background: "#0B0F19"
    content: "#111827"
    surface: "#161F30"
    on-surface: "#F8FAFC"
    muted: "#94A3B8"
    border: "#334155"
typography:
  display-lg:
    fontFamily: "Noto Sans JP, Hiragino Sans, sans-serif"
    fontSize: "24px"
    fontWeight: 700
    lineHeight: 1.35
    letterSpacing: "-0.01em"
  headline-md:
    fontFamily: "Noto Sans JP, Hiragino Sans, sans-serif"
    fontSize: "18px"
    fontWeight: 700
    lineHeight: 1.45
    letterSpacing: "0em"
  body-md:
    fontFamily: "Noto Sans JP, Hiragino Sans, sans-serif"
    fontSize: "14px"
    fontWeight: 400
    lineHeight: 1.65
    letterSpacing: "0.01em"
  label-sm:
    fontFamily: "Noto Sans JP, Hiragino Sans, sans-serif"
    fontSize: "12px"
    fontWeight: 600
    lineHeight: 1.4
    letterSpacing: "0.02em"
  numeric-mono:
    fontFamily: "ui-monospace, SFMono-Regular, Menlo, monospace"
    fontSize: "14px"
    fontWeight: 600
    lineHeight: 1.4
    fontFeature: "tnum"
rounded:
  sm: "6px"
  md: "10px"
  lg: "14px"
  full: "9999px"
spacing:
  xs: "4px"
  sm: "8px"
  md: "12px"
  lg: "16px"
  xl: "24px"
motion:
  state-change:
    duration: "150ms"
    delay: "0ms"
    timingFunction: "ease-out"
  surface-enter:
    duration: "220ms"
    delay: "0ms"
    timingFunction: "ease-out"
components:
  button-primary:
    backgroundColor: "{colors.primary}"
    textColor: "{colors.on-primary}"
    typography: "{typography.label-sm}"
    rounded: "{rounded.md}"
    padding: "12px"
    height: "44px"
  button-secondary:
    backgroundColor: "{colors.secondary}"
    textColor: "{colors.on-secondary}"
    typography: "{typography.label-sm}"
    rounded: "{rounded.md}"
    padding: "12px"
    height: "44px"
  badge-success:
    backgroundColor: "{colors.success}"
    textColor: "{colors.on-success}"
    typography: "{typography.label-sm}"
    rounded: "{rounded.full}"
    padding: "4px"
  badge-warning:
    backgroundColor: "{colors.warning}"
    textColor: "{colors.on-warning}"
    typography: "{typography.label-sm}"
    rounded: "{rounded.full}"
    padding: "4px"
  badge-error:
    backgroundColor: "{colors.error}"
    textColor: "{colors.on-error}"
    typography: "{typography.label-sm}"
    rounded: "{rounded.full}"
    padding: "4px"
  card-default:
    backgroundColor: "{colors.light.surface}"
    textColor: "{colors.light.on-surface}"
    rounded: "{rounded.lg}"
    padding: "16px"
  card-dark:
    backgroundColor: "{colors.dark.surface}"
    textColor: "{colors.dark.on-surface}"
    rounded: "{rounded.lg}"
    padding: "16px"
  page-light:
    backgroundColor: "{colors.light.background}"
    textColor: "{colors.light.on-surface}"
  page-dark:
    backgroundColor: "{colors.dark.background}"
    textColor: "{colors.dark.on-surface}"
  banner-info-light:
    backgroundColor: "{colors.light.content}"
    textColor: "{colors.light.muted}"
    rounded: "{rounded.md}"
    padding: "12px"
  banner-info-dark:
    backgroundColor: "{colors.dark.content}"
    textColor: "{colors.dark.muted}"
    rounded: "{rounded.md}"
    padding: "12px"
  divider-light:
    backgroundColor: "{colors.light.border}"
    height: "1px"
  divider-dark:
    backgroundColor: "{colors.dark.border}"
    height: "1px"
---

# DESIGN.md — 犬蝉 Studio Web ツール

## Overview

ポッドキャスト『うちの犬が蝉を食った（犬蝉）』の収録台本・音声レビュー・Spotify分析ダッシュボード群（`inusemi-studio`）のためのデザイン仕様。
**デジタル庁デザインシステム（DADS v2.18.4）** の日本語可読性・アクセシビリティ基準（JIS X 8341-3:2016 / WCAG 2.2）を土台にし、収録現場や移動中のスマートフォン片手操作でも迷わない、親しみやすく視認性の高いUIを目指す。

## Colors

日本人が行政・公共サービスや日常アプリで見慣れた **高コントラストなブルー（`#0052CC`）** をプライマリ軸とし、白背景・ダーク背景の双方で WCAG AA（4.5:1 以上）を満たす配色を採用する。

- **Primary (`#0052CC`)**: 主要アクションボタン、選択中タブの下線・バッジ、収録タイマーの開始ボタン。
- **Secondary (`#E2E8F0`) / Tertiary (`#0284C7`)**: 補助ボタンやリンク、グラフ系列の識別。
- **Status (`Success #15803D` / `Warning #B45309` / `Error #B91C1C`)**: 収録時間警告、QA合否、音割れ警告（PodTrak P2 `0 dBFS`）など、必ずアイコン＋テキストと併用する。
- **Light / Dark Surface**: 収録現場（暗い部屋）でも屋外でも眩しすぎないよう、`prefers-color-scheme` 連動の `light` / `dark` トークンを自動適用する。

## Typography

日本語の長文・台本・レビューコメントがスマホ画面でもストレスなく読めるよう、DADS 準拠のゆとりある行間を設定する。

- **見出し（`display-lg` / `headline-md`）**: 24px / 18px・Bold・行間 `1.35〜1.45`。
- **本文（`body-md`）**: 最低 `14px`・行間 `1.65` を厳守し、台本や解説文の密集を防ぐ。
- **ラベル・バッジ（`label-sm`）**: 最小 `12px`（これより小さい文字は使わない）。
- **数値・タイムスタンプ（`numeric-mono`）**: `tabular-nums`（`tnum`）を必須適用し、再生時間や `MM:SS` タイマーの桁ズレを防ぐ。

## Layout

- **モバイルファースト単一カラム**: 収録ダッシュボード・レビューツールは `max-w-xl`（スマホ片手操作）、分析ダッシュボード・組織図は `max-w-6xl`〜`7xl`（1〜5列レスポンシブグリッド）。
- **4px / 8px スケール**: カード内余白は `16px`（`lg`）、要素間ギャップは `8px〜12px`（`sm〜md`）。
- **タッチターゲット**: ボタン・タブ・チェック行は原則 **`44px` 以上**（DADS 誤タップ防止基準）を確保する。

## Elevation & Depth

過度なドロップシャドウは使わず、**背景色（`background` / `content`）とカード面（`surface`）の階調差＋`1px` ボーダー（`border`）** で情報のまとまりを表現する。固定ヘッダー（ストップウォッチ等）のみ軽い影でスクロール面と分離する。

## Shapes

- **角丸スケール**: 小パーツ・タグは `6px`（`sm`）、ボタン・入力欄は `10px`（`md`）、カードコンテナは `14px`（`lg`）、ステータスチップは `9999px`（`full`）。
- 直感的で親しみやすい適度な丸みを持たせつつ、業務ツールとしての視認性を損なわないバランスとする。

## Motion & Micro-interaction

- 状態切り替え（タブ・フィルタ・チェック完了）は **`150ms ease-out`** で軽快に応答させる。
- 装飾目的の常時アニメーションや点滅は行わない。`prefers-reduced-motion` が有効な場合はトランジションを抑制する。

## Voice & Content Strategy

- **簡潔で親しみやすい日本語**: 専門用語を使う場合も、括弧書きで具体的な行動（例：`0 dBFS｜NG・絶対につけない`）を添える。
- **状態と言葉のセット**: 状態表示は必ず「アイコン＋文字＋色」の3点セット（例：`⏳ 未対応`、`✓ 完了`、`NOW`）。

## Components

日本人が見慣れた **デジタル庁デザインシステム（DADS v2.18.4）** のコンポーネント設計を各ツールへ適用する。

- **ボタン（Button）**: `button-primary`（開始・保存・送信）、`button-secondary`（リセット・切替・拡大表示）。高さ `44px` 以上。
- **タブ（Tabs）**: クリアホルダーのインデックス風タブ、または下線アクティブタブ。スマホ横幅では `overflow-x-auto whitespace-nowrap` で折り返し崩れを防ぐ。
- **カード（Card）**: 単一トピック（台本ブロック・KPI・改善項目・コメント）をまとめる基本コンテナ（`card-default`）。
- **チップラベル / チップタグ（Chip Label / Tag）**: 話者バッジ（`やのしん` / `ミツエ`）、優先度・担当ロール表示（`badge-success` / `badge-warning` / `badge-error`）。
- **インプットテキスト / セレクトボックス / テキストエリア**: プレースホルダーだけに頼らず、直上または左側に明確なラベルを配置する。
- **ファイルアップロード／ドロップエリア**: Spotify CSV 取込用の点線ドロップゾーン＋クリック選択。
- **ノティフィケーションバナー / 注釈ブロック**: 収録中の時間警告（残り5分／超過）やデータ集計遅延の注記表示。
- **テーブル／データテーブル ＆ ディバイダー**: 日次アナリティクス表（数値右寄せ・`tabular-nums`）とセクション区切り。
- **アコーディオン / ディスクロージャー**: モバイルでの詳細ログや補足ガイドの折りたたみ表示。

## Do's and Don'ts

### Do's
- **必ず実機スマホ幅（360px前後）で崩れないこと**を確認してから公開する。
- **色だけに頼らない状態表現**（文字＋アイコン＋色）を徹底する。
- **エピソード別レビューツール × 共通スプレッドシート** の運用（HTMLはエピソード別、記録先 `reviews` シートは1枚を使い回し `episode` 列でフィルタ）を守る。

### Don'ts
- `12px` 未満の極小文字や、指で押しにくい `44px` 未満の主要ボタンを置かない。
- AI生成UIにありがちな「意味のない紫グラデーション」や「根拠のない装飾アニメーション」を使わない。
- ライト／ダーク片方の環境で文字が読めなくなるハードコード色（`bg-slate-900` や `text-white` の直書き等）を残さない。
