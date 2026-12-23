"""One-time upgrade of alerts saved when some products still had rules in code.

Those alerts stored only a product key and a display label. Every alert is now a user rule
matched by its words, so each of them becomes the rule that catches the same offers. New
alerts never use this table.
"""

from __future__ import annotations

import json

_CARD_BLOCKS = [
    *("rtx", "gtx", "rx 5", "rx 6", "rx 77", "rx 78", "rx 79", "rx 9", "rx9", "arc a", "arc b"),
    *("notebook", "laptop", "pc gamer", "computador", "pc completo", "mini pc"),
    *("kit upgrade", "combo", "placa mae", "processador", "ryzen"),
]
_PHONE_BLOCKS = [
    *("17 pro", "17pro", "17 plus", "17 air", "17 max", "iphone air"),
    *("iphone 13", "iphone 14", "iphone 15", "iphone 16"),
    *("128gb", "128 gb", "512gb", "512 gb", "1tb", "1 tb", "2tb", "2 tb"),
    *("capinha", "capa para", "capa iphone", "capas", "case", "pelicula", "suporte"),
    *("carregador", "powerbank", "cabo usb"),
]
_PHONE_RESTRICTIONS = [
    *("cashback", "trade in", "trade-in", "na troca", "com troca", "plano de operadora"),
    *("plano vivo", "plano claro", "plano tim", "retirada obrigatoria"),
]
_RAM_BLOCKS = [
    *("ddr4", "ddr 4", "2x8", "2 x 8", "2x16", "2 x 16", "8gb x2", "16gb x2"),
    *("32gb", "32 gb", "48gb", "48 gb", "64gb", "64 gb", "96gb", "96 gb", "128gb", "128 gb"),
    *("sodimm", "so-dimm", "so dimm", "notebook", "laptop", "macbook", "mini pc"),
    *("placa de video", "geforce", "radeon", "rtx", "rx", "pc gamer", "pc completo"),
    *("computador", "kit upgrade", "placa mae", "placa-mae", "motherboard", "smartphone"),
    *("celular", "tablet", "rog ally", "steam deck", "console", "servidor", "rdimm"),
]

# product key -> (aliases, blocked words, minimum price in centavos)
_RULES: dict[str, tuple[list[str], list[str], int]] = {
    "rx7600": (
        ["rx7600"],
        ["7600 xt", "7600xt", "7600-xt", "rx7600xt", "rx7600 xt", *_CARD_BLOCKS],
        70000,
    ),
    "rx7600xt": (["rx 7600xt", "rx7600xt", "rx7600 xt"], _CARD_BLOCKS, 70000),
    "17e": (["iphone 17e 256", "iphone17e 256", "iphone 17-e 256"], _PHONE_BLOCKS, 250000),
    "17": (["iphone 17 256", "iphone17 256"], ["17e", "17 e", "17-e", *_PHONE_BLOCKS], 250000),
    "ddr5_16gb": (
        ["ddr5 16gb", "ddr5 16 gb", "ddr 5 16gb", "ddr-5 16gb"],
        _RAM_BLOCKS,
        25000,
    ),
}


def upgraded_filters(product: str, filters: str) -> str | None:
    """The stored filters as a user rule, or None when the alert already is one."""
    if product not in _RULES:
        return None
    try:
        old = json.loads(filters or "{}")
    except ValueError:
        old = {}
    if not isinstance(old, dict):
        old = {}
    # The old menu saved a "mode": "smart" used the product's rule in code and "broad" matched
    # by words already. The current menu saves no mode, and always "aliases".
    if old.get("mode", "" if "aliases" in old else "smart") != "smart":
        return None
    aliases, blocks, min_price = _RULES[product]
    is_phone = product in {"17", "17e"}
    if is_phone and old.get("block_restrictions", True):
        blocks = [*blocks, *_PHONE_RESTRICTIONS]
    include = list(old.get("include") or [])
    if old.get("require_sealed"):
        include.append("lacrado")
    rule = {
        "block_used": bool(old.get("block_used", True)),
        "require_url": bool(old.get("require_url", is_phone)),
        "min_price": int(old.get("min_price") or min_price),
        "aliases": aliases,
        "include": include,
        "exclude": list(dict.fromkeys([*(old.get("exclude") or []), *blocks])),
    }
    return json.dumps(rule, ensure_ascii=False)
