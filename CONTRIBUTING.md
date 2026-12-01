# Contributing

Thanks for wanting to help. A few things to know before you open a pull request.

## Setup

```bash
git clone https://github.com/<you>/steam-license-cleaner
cd steam-license-cleaner
python -m venv .venv
.venv\Scripts\activate      # Windows
pip install -e ".[dev]"
python -m pytest -q
```

All 44 tests must pass before you push. They run without Steam, without
network access and without any credentials — keep it that way. If your change
needs a live account to verify, say how you verified it in the PR description
instead of adding a test that needs one.

## What belongs here

- Fixes for Steam-side changes (page markup, CDP modules, console commands).
- Better title matching — the current suffix stripping is deliberately
  conservative, and more Steam edition noise (``"Soundtrack Edition"``,
  ``"(Beta)"``, region-specific free tags) is a welcome diff.
- New channels, if you can prove they remove something the existing two cannot.
  Please include the exact request/response you used.
- Platforms other than Windows: the client channel should work wherever Steam
  ships a `steamwebhelper` with CDP available.

## What does not

- Anything that touches a package with recorded playtime.
- Anything that removes packages outside the scanned ``delete`` verdict.
- Guessing at rate limits. If you want to change the timing constants in
  ``channels.py``, show the measurement.

## Style

- Standard library only. ``websocket-client`` is the one dependency and it
  stays that way.
- Python 3.9 compatible: no ``match``, no ``X | Y`` annotations evaluated at
  runtime without ``from __future__ import annotations``.
- Every module gets a docstring explaining *why* it exists, not what it does.
- Keep functions small enough that a reviewer can read them in one screen.

## Reporting "it doesn't work"

Please attach the output of:

```bash
slc doctor
```

and say which channel failed. If ``CancelLicenseForApp`` returns something
other than ``1``, ``8`` or ``29``, that number is the interesting part — put it
in the issue title.
