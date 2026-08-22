from __future__ import annotations

import asyncio
import time

import pytest

from gateway.config import PlatformConfig
from plugins.platforms.email import adapter as email_adapter


@pytest.mark.asyncio
async def test_email_connect_does_not_block_event_loop(monkeypatch):
    monkeypatch.setenv("EMAIL_ADDRESS", "agent@example.test")
    monkeypatch.setenv("EMAIL_PASSWORD", "dummy-password")
    monkeypatch.setenv("EMAIL_IMAP_HOST", "imap.example.test")
    monkeypatch.setenv("EMAIL_SMTP_HOST", "smtp.example.test")

    adapter = email_adapter.EmailAdapter(PlatformConfig(enabled=True))

    def slow_imap(*args, **kwargs):
        time.sleep(0.20)
        raise TimeoutError("synthetic IMAP timeout")

    monkeypatch.setattr(email_adapter.imaplib, "IMAP4_SSL", slow_imap)

    loop = asyncio.get_running_loop()
    started = loop.time()
    connect_task = asyncio.create_task(adapter.connect())
    await asyncio.sleep(0.02)
    elapsed = loop.time() - started

    assert elapsed < 0.10, f"email connect blocked event loop for {elapsed:.3f}s"
    assert await connect_task is False


@pytest.mark.asyncio
async def test_email_smtp_probe_does_not_block_event_loop(monkeypatch):
    monkeypatch.setenv("EMAIL_ADDRESS", "agent@example.test")
    monkeypatch.setenv("EMAIL_PASSWORD", "dummy-password")
    monkeypatch.setenv("EMAIL_IMAP_HOST", "imap.example.test")
    monkeypatch.setenv("EMAIL_SMTP_HOST", "smtp.example.test")

    class FastImap:
        def login(self, *args): return "OK", []
        def xatom(self, *args): return "OK", []
        def select(self, *args): return "OK", []
        def uid(self, *args): return "OK", [b""]
        def logout(self): return "BYE", []

    monkeypatch.setattr(email_adapter.imaplib, "IMAP4_SSL", lambda *a, **k: FastImap())
    adapter = email_adapter.EmailAdapter(PlatformConfig(enabled=True))

    def slow_smtp():
        time.sleep(0.20)
        raise TimeoutError("synthetic SMTP timeout")

    monkeypatch.setattr(adapter, "_connect_smtp", slow_smtp)
    loop = asyncio.get_running_loop()
    started = loop.time()
    connect_task = asyncio.create_task(adapter.connect())
    await asyncio.sleep(0.02)
    elapsed = loop.time() - started

    assert elapsed < 0.10, f"email SMTP probe blocked event loop for {elapsed:.3f}s"
    assert await connect_task is False
