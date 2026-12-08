"""Peer sets for the healthcare vertical.

Peers are deliberately simple and reviewable: same archetype, same market-cap
bucket when there are enough names, otherwise the archetype, otherwise the whole
vertical. The fallback is stored with the set so the UI can label it honestly.
"""

from __future__ import annotations

import logging
from datetime import date
from typing import Any

from . import db
from .fundamentals import load_config

log = logging.getLogger(__name__)


def _companies(conn) -> list[dict[str, Any]]:
    return db.fetch_all(
        conn,
        """
        select c.company_id, c.ticker, c.name,
               coalesce(c.archetype, u.archetype_hint, 'pending') as archetype,
               c.market_cap_bucket, s.market_cap_usd
          from company c
          join universe_mapping u on u.cik = c.cik
          left join universe_seed s on s.seed_id = u.seed_id
         where u.in_vertical
         order by s.market_cap_usd desc nulls last, c.name
        """,
    )


def build(conn, *, as_of: date | None = None) -> dict[str, Any]:
    config = load_config()
    peer_min = int(config.get("valuation", {}).get("peer_min", 5))
    as_of = as_of or date.today()
    companies = _companies(conn)
    by_archetype: dict[str, list[dict[str, Any]]] = {}
    for company in companies:
        by_archetype.setdefault(company["archetype"], []).append(company)

    payload_sets: list[tuple[Any, ...]] = []
    payload_members: list[tuple[Any, ...]] = []
    methods: dict[str, int] = {}
    for company in companies:
        archetype = company["archetype"]
        same_archetype = [row for row in by_archetype.get(archetype, []) if row["company_id"] != company["company_id"]]
        same_size = [
            row
            for row in same_archetype
            if company["market_cap_bucket"]
            and row["market_cap_bucket"] == company["market_cap_bucket"]
        ]
        if len(same_size) >= peer_min:
            method, peers = "archetype_size", same_size
        elif len(same_archetype) >= peer_min:
            method, peers = "archetype", same_archetype
        else:
            method = "vertical"
            peers = [row for row in companies if row["company_id"] != company["company_id"]]
        peers = peers[:20]
        methods[method] = methods.get(method, 0) + 1
        payload_sets.append((company["company_id"], as_of, method, len(peers)))
        for index, peer in enumerate(peers, start=1):
            payload_members.append((company["company_id"], peer["company_id"], index))

    with conn.cursor() as cur:
        cur.execute("delete from peer_member")
        cur.execute("delete from peer_set")
        cur.executemany(
            """
            insert into peer_set (company_id, as_of, method, member_count)
            values (%s, %s, %s, %s)
            """,
            payload_sets,
        )
        cur.executemany(
            """
            insert into peer_member (company_id, peer_company_id, rank)
            values (%s, %s, %s)
            """,
            payload_members,
        )
    conn.commit()
    return {
        "as_of": as_of,
        "companies": len(companies),
        "members": len(payload_members),
        "methods": methods,
    }


def for_company(conn, company_id: str) -> dict[str, Any] | None:
    row = db.fetch_one(
        conn,
        """
        select s.company_id, s.as_of, s.method, s.member_count
          from peer_set s where s.company_id = %s
        """,
        (company_id,),
    )
    if not row:
        return None
    members = db.fetch_all(
        conn,
        """
        select c.company_id, c.ticker, c.name,
               coalesce(c.archetype, u.archetype_hint, 'pending') as archetype,
               s.market_cap_usd, m.rank
          from peer_member m
          join company c on c.company_id = m.peer_company_id
          left join universe_mapping u on u.cik = c.cik
          left join universe_seed s on s.seed_id = u.seed_id
         where m.company_id = %s
         order by m.rank
        """,
        (company_id,),
    )
    return {**row, "members": members}
