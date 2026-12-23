"""The former TGSEARCH_* names keep working and never outlive the switch to TGPB_*."""

import os

from tgsearch import cli, envnames, promo_ai


def test_old_names_are_adopted_and_removed(monkeypatch):
    env = {"TGSEARCH_SESSION": "/old", "TGSEARCH_SOURCES": "/a", "TGPB_SOURCES": "/b", "HOME": "/h"}
    env |= {"TGSEARCH_AI_CMD": "mycmd", "TGPB_AI_CMD": ""}
    monkeypatch.setattr(os, "environ", env)
    envnames.adopt_old_names()
    assert env == {
        "TGPB_SESSION": "/old",
        "TGPB_SOURCES": "/b",
        "TGPB_AI_CMD": "mycmd",
        "HOME": "/h",
    }


def test_a_secret_set_under_its_old_name_stays_away_from_the_ai_command(monkeypatch, tmp_path):
    env = {"TGSEARCH_PROMOBOT_TOKEN": "1:secret", "HOME": str(tmp_path), "PATH": ""}
    monkeypatch.setattr(os, "environ", env)
    cli.main(["export", "-f", str(tmp_path / "missing.json"), "ssd"])
    assert env["TGPB_PROMOBOT_TOKEN"] == "1:secret"
    assert "1:secret" not in {v for k, v in env.items() if k not in promo_ai.SCRUBBED_ENV}
