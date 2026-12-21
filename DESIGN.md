# DESIGN.md — 犬蝉 Studio Web ツール

デジタル庁デザインシステム（DADS）の日本語可読性・アクセシビリティ基準（JIS X 8341-3:2016 / WCAG 2.2）と Google `DESIGN.md` 仕様をベースにした、スマホ特化ポッドキャスト制作ツールのデザイン定義。

## 1. Design Tokens

```yaml
colors:
  light:
    background: "#f8fafc"
    content: "#f1f5f9"
    card: "#ffffff"
    border: "#cbd5e1"
    foreground: "#0f172a"
    muted_foreground: "#475569"
    primary: "#0052cc"        # DADS準拠 高コントラストブルー
    primary_foreground: "#ffffff"
    secondary: "#e2e8f0"
    secondary_foreground: "#0f172a"
    success: "#15803d"
    warning: "#b45309"
    error: "#b91c1c"
  dark:
    background: "#0b0f19"
    content: "#111827"
    card: "#161f30"
    border: "#334155"
    foreground: "#f8fafc"
    muted_foreground: "#94a3b8"
    primary: "#3b82f6"
    primary_foreground: "#ffffff"
    secondary: "#1e293b"
    secondary_foreground: "#f1f5f9"
    success: "#22c55e"
    warning: "#f59e0b"
    error: "#ef4444"

typography:
  body_min: "14px"
  prose_line_height: "1.65"
  meta_min: "12px"
  numeric: "tabular-nums"

interaction:
  min_touch_target: "44px"
  focus_ring: "2px solid primary with 2px offset"
```

## 2. UI / アクセシビリティ原則（DADS準拠）
1. **明確なラベルと構造**: 入力欄はプレースホルダーだけに頼らず、直上に簡潔な `<label>` を配置する。
2. **色だけに依存しない状態表示**: `⏳ 未対応` / `✓ 対応済み` / `NOW` のように、色＋アイコン＋テキストを必ずセットで表示する。
3. **誤タップ防止（44px タッチターゲット）**: スマホ片手操作を前提に、主要ボタン・タブ・チェック行は `min-h-[44px]` 以上を確保する。
4. **エピソード別レビューツール × 共通スプレッドシート**:
   - レビューツール HTML はエピソードごと（`review-tool.html` = `ep001` 等）に作成する。
   - 記録先スプレッドシート（`reviews` シート）は全エピソードで 1 枚を使い回し、`episode` 列でフィルタリングして表示する。
