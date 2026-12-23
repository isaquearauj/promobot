"""Offers and alerts that must survive: price blocks, links, restarts and old alerts."""

from __future__ import annotations

import asyncio
import json
import sqlite3
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from tgsearch import cli, promo_ai, promo_archive, promo_delivery, promo_health, promo_menu, watch
from tgsearch.models import Message
from tgsearch.payment import parse_terms
from tgsearch.search import Query

NOW = datetime.now(timezone.utc)


def user_alert(label, ceiling, **filters):
    return promo_menu.Alert(1, f"custom:{label.lower()}", label, ceiling, 0, json.dumps(filters))


def price(text, alert):
    message = Message(
        "Offers", 1, None, text, urls=("https://loja.example/p",), link="https://t.me/offers/1"
    )
    found = list(watch.promo_matches(message, "channel", [(alert, watch.profile_for_alert(alert))]))
    return found[0].price if found else None


CARD = "Placa de Vídeo RTX 5060 8GB\nR$ 2.500 no cartão"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (f"{CARD}\n\nNo Pix: R$ 1.900\nhttps://loja.example/a", 190000),
        (f"{CARD}\n\n🎟 Cupom: GPU10\n\n💵 R$ 1.900 à vista no Pix com cupom GPU10", 190000),
        # Another product's price is still not this alert's, named with it or right above it.
        (f"{CARD}\n\nMouse Logitech G203\nR$ 99 no Pix", 250000),
        (f"{CARD}\n\nPlaca de Vídeo RTX 4060 8GB\n\nR$ 1.700 no Pix", 250000),
        (f"{CARD}\n\nMouse Gamer Logitech\n\nR$ 99 no Pix", 250000),
        (f"{CARD}\n\nR$ 99 com cupom\nMouse", 250000),
    ],
)
def test_price_only_block_belongs_to_the_product_above_it(text, expected):
    assert price(text, user_alert("RTX 5060", 300000)) == expected


@pytest.mark.parametrize(
    "text",
    [
        "RTX 5060 por R$ 1.900 no Pix 👉 https://t.me/loja/123",
        "RTX 5060 Palit 👉 https://t.me/loja/123\nR$ 1.900 no Pix",
    ],
)
def test_offer_on_the_same_line_as_a_telegram_link_is_kept(text):
    assert price(text, user_alert("RTX 5060", 200000)) == 190000


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ("R$ 1.900 parcelado sem juros em 10x", 190000),
        ("R$ 1.900 parcelado sem juros", 190000),
        ("R$ 300 parcelado", None),  # one installment, not the card's price
        ("R$ 300 parcelado\nR$ 1.850 no Pix", 185000),
    ],
)
def test_uncounted_installments_count_only_when_they_can_be_the_full_price(line, expected):
    assert price(f"RTX 5060 8GB\n{line}", user_alert("RTX 5060", 200000)) == expected


def test_uncounted_installments_respect_the_alerts_minimum_price():
    alert = user_alert("RTX 5060", 200000, min_price=100000)
    assert price("RTX 5060 8GB\nR$ 900 parcelado", alert) is None
    alert = user_alert("RTX 5060", 200000, min_price=10000)
    assert price("RTX 5060 8GB\nR$ 300 parcelado", alert) is None


def test_one_payment_price_does_not_take_the_next_options_installments():
    (one, plan) = sorted(
        parse_terms("R$ 1.500 no cartão sem juros ou 12x de R$ 140 com juros").points,
        key=lambda p: p.amount,
    )
    assert (one.amount, one.installments) == (1500, None)
    assert (plan.amount, plan.installments) == (1680, 12)


@pytest.mark.parametrize("method", ["boleto", "Pix"])
def test_amounts_below_the_minimum_are_ignored(method):
    alert = user_alert("iPhone 17", 500000, min_price=250000)
    text = f"iPhone 17 256GB\nR$ 4.599 no Pix\nCapa oficial: R$ 199 no {method}"
    assert price(text, alert) == 459900
    message = Message("Offers", 1, None, "Capa iPhone 17\nR$ 199 no Pix")
    result = watch.evaluate_alert(message, "channel", alert, watch.profile_for_alert(alert))
    assert (result.code, result.price) == ("min_price", 19900)


@pytest.mark.parametrize(
    "text",
    [
        "Monitor LG\nR$ 500 no Pix\nPlacas RTX 5060 por até R$ 2.000: t.me/placas",
        "Mouse R$ 50 no Pix\nOfertas de RTX 5060: https://t.me/joinchat/9AbCd",
        "Mouse R$ 50 no Pix\nOfertas de RTX 5060: https://t.me/addlist/1abc",
    ],
)
def test_ads_for_other_groups_are_not_the_offer(text):
    assert price(text, user_alert("RTX 5060", 200000)) is None


def test_ad_with_a_price_does_not_block_the_offer():
    text = "RTX 5060 8GB\nR$ 1.900 no Pix\nNotebooks a partir de R$ 1.999: t.me/notes"
    assert price(text, user_alert("RTX 5060", 200000, exclude=["notebook"])) == 190000


def test_blocked_number_does_not_block_a_price():
    monitor = user_alert("Monitor LG", 500000, exclude=["4k", "4000"])
    assert price("Monitor LG 27 QHD\nR$ 4.000 no Pix", monitor) == 400000
    assert price("Monitor LG 27 4K\nR$ 3.000 no Pix", monitor) is None
    assert not Query(terms=["windfree"], exclude=["9000"]).matches("Windfree 9.000 BTUs R$ 1.500")


# --- restart ------------------------------------------------------------------------------


class _Client:
    """Chat 1 fails while `broken`; chat 2 has the posts in `posts`."""

    def __init__(self, posts):
        self.posts = posts
        self.broken = True

    async def iter_messages(self, entity, *, min_id=0, reverse=True, **_kw):
        if entity.id == 1 and self.broken:
            raise ConnectionError("network")
        for item in self.posts if entity.id == 2 else ():
            if item.id > min_id:
                yield item


def _live_db():
    db = sqlite3.connect(":memory:")
    db.executescript(watch.SCHEMA)
    db.executescript(promo_delivery.SCHEMA)
    promo_menu.init(db)
    with db:
        db.execute(
            "INSERT INTO promo_alerts (product, label, ceiling) VALUES ('custom:s', 'SSD', 50000)"
        )
        db.executemany("INSERT INTO cursors VALUES (?, 10)", [("channel:1",), ("channel:2",)])
    return db


def _chat(cid):
    return SimpleNamespace(id=cid, broadcast=True, username=f"c{cid}", title=f"C{cid}")


def _post(mid, reais):
    return SimpleNamespace(
        id=mid, message=f"SSD {mid}\nR$ {reais} no Pix\nhttps://loja{mid}.example/p", date=NOW
    )


def _cursor(db, chat):
    return db.execute("SELECT last_id FROM cursors WHERE chat = ?", (chat,)).fetchone()[0]


def test_one_failing_chat_does_not_lose_the_posts_missed_in_the_others():
    db, sent = _live_db(), []
    bot = SimpleNamespace(message=lambda text, *a, **k: sent.append(text) or {"message_id": 1})
    client = _Client([_post(11, 300), _post(12, 310)])
    monitored = {c: (_chat(c), "channel", f"channel:{c}") for c in (1, 2)}
    caught_up: set[str] = set()

    asyncio.run(watch._catchup_monitored(client, db, monitored, bot, caught_up=caught_up))

    assert caught_up == {"channel:2"}
    assert (_cursor(db, "channel:1"), _cursor(db, "channel:2")) == (10, 12)
    assert len(db.execute("SELECT * FROM promo_notice").fetchall()) == 2


def test_live_post_does_not_skip_what_was_missed_before_the_catch_up():
    db = _live_db()
    bot = SimpleNamespace(message=lambda *a, **k: {"message_id": 1})
    missed, live = [_post(11, 300), _post(12, 310)], _post(13, 320)
    entry = (_chat(2), "channel", "channel:2")

    # The live post alerts at once, but leaves the cursor for the catch-up.
    assert watch._process_realtime_item(db, bot, *entry, live, caught_up=False) == 1
    assert _cursor(db, "channel:2") == 10
    asyncio.run(watch._catchup_monitored(_Client([*missed, live]), db, {2: entry}, bot))

    assert _cursor(db, "channel:2") == 13
    notices = db.execute("SELECT notified_price FROM promo_notice ORDER BY 1").fetchall()
    assert notices == [(30000,), (31000,), (32000,)]  # the live post is not sent twice


# --- archive ------------------------------------------------------------------------------


def _archive(tmp_path, chats):
    db = promo_archive.connect(tmp_path / "posts.sqlite3")
    promo_archive.set_monitored(db, chats)
    return db


def test_an_unreadable_chat_does_not_stop_the_download_of_the_others(tmp_path):
    db = _archive(tmp_path, (1, 2))
    item = SimpleNamespace(
        id=5, date=NOW - timedelta(days=1), message="SSD R$ 300", entities=None, fwd_from=None
    )

    class Client:
        tries = 0

        async def iter_messages(self, entity, **_kw):
            if entity.id == 1:
                self.tries += 1
                raise ValueError("private chat")
            yield item

    client = Client()
    monitored = {c: (_chat(c), "channel", f"channel:{c}") for c in (1, 2)}
    retry_at: dict[int, float] = {}
    for _ in range(4):
        asyncio.run(watch._backfill_step(client, db, monitored, retry_at))

    assert db.execute("SELECT chat_id FROM backfill WHERE done = 1").fetchall() == [(2,)]
    assert client.tries == 1  # tried again later, not every minute
    retry_at[1] = 0.0
    asyncio.run(watch._backfill_step(client, db, monitored, retry_at))
    assert client.tries == 2


def test_pruning_gives_the_space_back(tmp_path):
    db = _archive(tmp_path, (1,))
    for i in range(400):
        text = f"SSD {i} " + "x" * 2000
        promo_archive.add(
            db, Message("C", i + 1, NOW - timedelta(days=170), text, chat_id=1), "channel"
        )
    assert promo_archive.prune(db, now=NOW + timedelta(days=20)) == 400
    assert db.execute("PRAGMA freelist_count").fetchone()[0] == 0


# --- health and privacy -------------------------------------------------------------------


def test_health_dry_run_does_not_silence_the_real_alert(tmp_path, monkeypatch, capsys):
    state = tmp_path / "watch.sqlite3"
    promo_archive.status_path(state).write_text(
        json.dumps({"updated_ts": 1, "posts": 1, "bytes": 1, "chats": 2, "chats_done": 2})
    )
    monkeypatch.setattr(promo_health, "services_down", lambda: [])
    assert cli.main(["promo-health", "check", "--dry-run", "--state", str(state)]) == 0
    printed = capsys.readouterr().out
    assert printed and not promo_health.health_state_path(state).exists()

    sent = []
    promo_health.check(state, lambda title, *_: sent.append(title))
    assert "Arquivo do PromoBot pronto" in sent and len(sent) >= 2


def test_the_ai_command_does_not_see_the_health_topic():
    assert "TGSEARCH_HEALTH_NTFY_TOPIC" in promo_ai.SCRUBBED_ENV


# --- alerts created before every alert became a user rule -----------------------------------

OLD_ALERTS = [
    ("rx7600", "RX 7600", 170000),
    ("rx7600xt", "RX 7600 XT", 180000),
    ("17e", "iPhone 17e 256 GB", 375000),
    ("17", "iPhone 17 256 GB", 470000),
    ("ddr5_16gb", "Memória RAM 16GB DDR5 (1x16GB)", 200000),
]


def _upgraded(filters="{}"):
    db = sqlite3.connect(":memory:")
    promo_menu.init(db)
    with db:
        db.executemany(
            "INSERT INTO promo_alerts (product, label, ceiling, filters) VALUES (?, ?, ?, ?)",
            [(*row, filters) for row in OLD_ALERTS],
        )
    promo_menu.init(db)
    return db


@pytest.mark.parametrize(
    ("text", "products"),
    [
        ("Placa de Vídeo RX7600 8GB\nR$ 1.599", ["rx7600"]),
        ("Placa de Vídeo RX 7600 XT 16GB\nR$ 1.690", ["rx7600xt"]),
        ("Placa de Vídeo RX7600XT 16GB\nR$ 1.690", ["rx7600xt"]),
        ("PC Gamer Ryzen 5 com RX 7600\nR$ 1.690", []),
        ("Processador Ryzen 5 7600 + RX 6600\nR$ 1.690", []),
        ("Apple iPhone 17 de 256GB\nR$ 4.599\nLink do produto:", ["17"]),
        ("iPhone 17 (256 GB)\nR$ 4.599", ["17"]),
        ("iPhone 17 Pro 256GB\nR$ 4.699", []),
        ("iPhone 17 512GB\nR$ 4.699", []),
        ("iPhone 17e 256GB Preto\nR$ 3.699", ["17e"]),
        ("iPhone 17 e 256GB\nR$ 3.500", []),
        ("iPhone 17-e 256GB\nR$ 3.500", ["17e"]),
        ("Capinha para iPhone 17e 256GB\nR$ 2.600", []),
        ("Memoria Macrovip Ddr5 16GB 5600mhz\nR$ 799", ["ddr5_16gb"]),
        ("Memória Fury DDR5 32GB (2x16GB)\nR$ 1.799", []),
        ("Notebook 16GB DDR5\nR$ 1.999", []),
    ],
)
def test_old_built_in_alerts_become_equivalent_rules(text, products):
    alerts = promo_menu.alerts(_upgraded())
    assert [a.product for a in alerts if price(text, a) is not None] == products


def test_upgrade_keeps_what_the_user_set_and_runs_once():
    old = {"mode": "smart", "min_price": 40000, "block_used": False, "exclude": ["corsair"]}
    db = _upgraded(json.dumps(old))
    ram = promo_menu.alerts(db)[-1]
    cfg = ram.filter_config()
    assert (cfg["min_price"], cfg["block_used"], cfg["exclude"][0]) == (40000, False, "corsair")
    assert (ram.label, ram.ceiling) == ("Memória RAM 16GB DDR5 (1x16GB)", 200000)

    # The old menu also saved "aliases"; its products still had their rule in code.
    saved = promo_menu.alerts(_upgraded('{"mode": "smart", "aliases": [], "exclude": []}'))
    assert price("Capinha iPhone 17 256 GB\nR$ 30", saved[3]) is None
    assert price("iPhone 17 256GB\nR$ 4.599", saved[3]) == 459900
    assert [a.filter_config()["require_url"] for a in saved] == [False, False, True, True, False]

    # What the user clears afterwards stays cleared; the old "broad" mode was already a rule.
    with db:
        promo_menu.save_filters(db, ram.id, {**cfg, "exclude": []})
    promo_menu.init(db)
    assert promo_menu.alerts(db)[-1].filter_config()["exclude"] == []
    broad = promo_menu.alerts(_upgraded('{"mode": "broad"}'))
    assert all(a.filter_config()["exclude"] == [] for a in broad)
