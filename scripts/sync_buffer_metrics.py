#!/usr/bin/env python3
"""犬蝉公式 Buffer（inusemi86）の投稿反応数・インサイトを取得して JSON へ保存するスクリプト。

環境変数 BUFFER_INUSEMI_ACCESS_TOKEN（Bearerトークン）が必要。
トークン自体はコードや出力に一切含めない。
"""

from __future__ import annotations

import json
import os
import sys
import urllib.request
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any

JST = timezone(timedelta(hours=9))
GRAPHQL_URL = "https://api.buffer.com/graphql"


def gql(query: str, token: str) -> dict[str, Any]:
    req = urllib.request.Request(
        GRAPHQL_URL,
        data=json.dumps({"query": query}).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "inusemi-studio-sync/1.0",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    if payload.get("errors"):
        raise RuntimeError(f"Buffer GraphQL error: {payload['errors']}")
    return payload.get("data", {})


def to_jst_label(iso_str: str | None) -> str:
    if not iso_str:
        return "-"
    try:
        dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00")).astimezone(JST)
        return dt.strftime("%Y-%m-%d %H:%M")
    except ValueError:
        return iso_str


def main() -> None:
    token = os.environ.get("BUFFER_INUSEMI_ACCESS_TOKEN", "").strip()
    if not token:
        print("エラー: 環境変数 BUFFER_INUSEMI_ACCESS_TOKEN が設定されていません。", file=sys.stderr)
        sys.exit(1)

    acct_data = gql(
        "query { account { name email organizations { id name } } }",
        token,
    )
    account = acct_data.get("account", {})
    orgs = account.get("organizations", [])
    if not orgs:
        raise RuntimeError("Buffer 組織が見つかりませんでした。")
    org_id = orgs[0]["id"]

    ch_data = gql(
        f'query {{ channels(input: {{ organizationId: "{org_id}" }}) {{ id name displayName service }} }}',
        token,
    )
    channels = ch_data.get("channels", [])

    posts_data = gql(
        f'''query {{
          posts(input: {{ organizationId: "{org_id}", filter: {{ status: [sent] }} }}, first: 50) {{
            edges {{
              node {{
                id
                channelService
                channel {{ name displayName }}
                status
                sentAt
                externalLink
                text
                metricsUpdatedAt
                metrics {{ name type unit value }}
              }}
            }}
          }}
        }}''',
        token,
    )

    edges = posts_data.get("posts", {}).get("edges", [])
    posts: list[dict[str, Any]] = []
    totals = {
        "posts": 0,
        "views": 0,
        "reach": 0,
        "reactions": 0,
        "comments": 0,
        "shares": 0,
        "saves": 0,
        "reposts": 0,
        "quotes": 0,
        "follows": 0,
    }
    by_service: dict[str, dict[str, Any]] = {}

    for edge in edges:
        node = edge.get("node", {})
        svc = node.get("channelService", "unknown")
        metrics_map: dict[str, float] = {}
        for m in node.get("metrics") or []:
            m_type = m.get("type")
            m_val = m.get("value", 0)
            if m_type is not None:
                metrics_map[m_type] = float(m_val) if m_val is not None else 0.0

        text = (node.get("text") or "").strip()
        first_line = text.splitlines()[0] if text else ""
        sent_at = node.get("sentAt")

        item = {
            "id": node.get("id"),
            "service": svc,
            "channel_name": (node.get("channel") or {}).get("name", ""),
            "sent_at": sent_at,
            "sent_at_jst": to_jst_label(sent_at),
            "external_link": node.get("externalLink") or "",
            "title": first_line[:60],
            "text_preview": text[:160],
            "metrics_updated_at_jst": to_jst_label(node.get("metricsUpdatedAt")),
            "metrics": metrics_map,
        }
        posts.append(item)

        totals["posts"] += 1
        for k in ["views", "reach", "reactions", "comments", "shares", "saves", "reposts", "quotes", "follows"]:
            totals[k] += int(round(metrics_map.get(k, 0.0)))

        bucket = by_service.setdefault(
            svc,
            {"posts": 0, "views": 0, "reach": 0, "reactions": 0, "comments": 0, "shares": 0, "saves": 0, "reposts": 0, "follows": 0},
        )
        bucket["posts"] += 1
        for k in ["views", "reach", "reactions", "comments", "shares", "saves", "reposts", "follows"]:
            bucket[k] += int(round(metrics_map.get(k, 0.0)))

    # 新しい投稿順
    posts.sort(key=lambda x: x.get("sent_at") or "", reverse=True)

    output = {
        "account_name": account.get("name", "犬蝉"),
        "synced_at_jst": datetime.now(JST).strftime("%Y-%m-%d %H:%M JST"),
        "channels": [
            {"service": c.get("service"), "name": c.get("name"), "displayName": c.get("displayName")}
            for c in channels
        ],
        "totals": totals,
        "by_service": by_service,
        "posts": posts,
    }

    out_path = Path("data/buffer_metrics.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Buffer同期完了: {out_path} ({totals['posts']}投稿 / 総Views: {totals['views']} / 総反応: {totals['reactions']} / コメント: {totals['comments']})")
    for svc, b in by_service.items():
        print(f"  - {svc}: {b['posts']}投稿 | views={b['views']} reach={b['reach']} reactions={b['reactions']} comments={b['comments']} shares={b['shares']} saves={b['saves']}")


if __name__ == "__main__":
    main()
