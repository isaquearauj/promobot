# Project Guidelines for Agents

These rules apply specifically to this repository and take precedence over general agent defaults when they conflict.

## Language and Consistency

To stay consistent with the upstream repository (`lsstomas/telegram-smart-search`), all repository artifacts must be written in **English**:

- **Git commits:** Write all commit messages in English, using clear, concise imperative phrasing with Conventional Commits prefixes (e.g., `feat: add optional ntfy health alerts`, `fix: ignore coupon values when extracting price`, `docs: document local post archive`).
- **Branches and pull requests:** Use English for branch names (e.g., `feat/local-post-archive`, `fix/coupon-parsing`), PR titles, and PR descriptions.
- **Documentation:** Keep `README.md`, `CONTRIBUTING.md`, `SECURITY.md`, files in `docs/`, code comments, and this file in English.
- **Code and tests:** Keep all identifiers, docstrings, test names, and fixtures in English.

### Exception

- **Bot user-facing text:** Messages, menus, and labels shown by the bot to Telegram users stay in **Brazilian Portuguese**, since the deal channels it monitors are Brazilian (see [CONTRIBUTING.md](CONTRIBUTING.md)).

## Quality and Privacy

Follow [CONTRIBUTING.md](CONTRIBUTING.md) before committing or opening a PR:

- Never commit or share real Telegram sessions (`*.session`), tokens, API keys, exports (`result.json`), archives (`*.jsonl`), or SQLite state (`watch.sqlite3`).
- Keep tests offline using synthetic fixtures and fake clients only.
- Run checks before finishing code changes:
  - `ruff check .`
  - `ruff format --check .`
  - `pytest`
