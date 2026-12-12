"""Unit tests for the syslog message format and framing of journal2syslog.py."""

from __future__ import annotations

import logging
import os
import socket
import sys
import time
import unittest
from importlib import util
from pathlib import Path
from types import ModuleType
from unittest import mock

HOSTNAME = "haos.example"
MODULE_PATH = Path(__file__).resolve().parent.parent / "syslog" / "journal2syslog.py"


def load_module() -> ModuleType:
    """Import journal2syslog.py without a journal and without the app environment."""
    environment = {
        "SYSLOG_HOST": "127.0.0.1",
        "SYSLOG_PORT": "514",
        "SYSLOG_PROTO": "udp",
        "SYSLOG_SSL": "false",
        "SYSLOG_SSL_VERIFY": "true",
        "SYSLOG_FORMAT": "rfc3164",
        "HAOS_HOSTNAME": HOSTNAME,
    }
    systemd = ModuleType("systemd")
    systemd.journal = ModuleType("systemd.journal")
    modules = {"systemd": systemd, "systemd.journal": systemd.journal}
    with (
        mock.patch.dict(os.environ, environment),
        mock.patch.dict(sys.modules, modules),
    ):
        spec = util.spec_from_file_location("journal2syslog", MODULE_PATH)
        module = util.module_from_spec(spec)
        spec.loader.exec_module(module)
    return module


j2s = load_module()


def make_record(
    month: int = 12,
    day: int = 6,
    hour: int = 1,
    minute: int = 2,
    second: int = 3,
    message: str = "hello world",
    level: int = logging.INFO,
) -> logging.LogRecord:
    """Create a record for the given local time, independent of the local timezone."""
    record = logging.LogRecord("test", level, __file__, 1, message, None, None)
    record.created = time.mktime((2026, month, day, hour, minute, second, 0, 0, -1))
    record.prog = "homeassistant"
    record.pid = 42
    return record


class Rfc3164FormatterTest(unittest.TestCase):
    def setUp(self) -> None:
        self.formatter = j2s.Rfc3164Formatter(hostname=HOSTNAME)

    def test_single_digit_day_is_space_padded(self) -> None:
        line = self.formatter.format(make_record(day=6))
        self.assertTrue(
            line.startswith("Dec  6 01:02:03 haos.example homeassistant: "), line
        )

    def test_double_digit_day_has_single_space(self) -> None:
        line = self.formatter.format(make_record(day=12))
        self.assertTrue(
            line.startswith("Dec 12 01:02:03 haos.example homeassistant: "), line
        )

    def test_timestamp_field_width_is_constant(self) -> None:
        for day in (1, 9, 10, 31):
            with self.subTest(day=day):
                timestamp = self.formatter.formatTime(make_record(month=1, day=day))
                self.assertEqual(len(timestamp), len("Mmm dd hh:mm:ss"))
                self.assertRegex(timestamp, r"^Jan [ 123]\d \d\d:\d\d:\d\d$")

    def test_english_month_abbreviations(self) -> None:
        expected = (
            ["Jan", "Feb", "Mar", "Apr", "May", "Jun"]
            + ["Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
        )
        for month, name in enumerate(expected, start=1):
            with self.subTest(month=month):
                timestamp = self.formatter.formatTime(make_record(month=month, day=15))
                self.assertEqual(timestamp, f"{name} 15 01:02:03")

    def test_time_is_zero_padded(self) -> None:
        timestamp = self.formatter.formatTime(
            make_record(hour=0, minute=5, second=9, day=3)
        )
        self.assertEqual(timestamp, "Dec  3 00:05:09")

    def test_month_name_does_not_depend_on_locale(self) -> None:
        # %b would follow LC_TIME, the month table must not
        with mock.patch("time.strftime", side_effect=AssertionError("locale used")):
            self.assertEqual(
                self.formatter.formatTime(make_record(month=3, day=4)),
                "Mar  4 01:02:03",
            )

    def test_message_layout(self) -> None:
        line = self.formatter.format(make_record(message="some message"))
        self.assertEqual(
            line, "Dec  6 01:02:03 haos.example homeassistant: some message"
        )


class Rfc5424FormatterTest(unittest.TestCase):
    def test_iso_timestamp_and_header(self) -> None:
        line = j2s.Rfc5424Formatter(hostname=HOSTNAME).format(make_record())
        self.assertRegex(
            line,
            r"^1 2026-12-06T01:02:03\.000000[+-]\d\d:\d\d haos\.example "
            r"homeassistant 42 - - hello world$",
        )


class HandlerFramingTest(unittest.TestCase):
    """Send real records over loopback sockets and inspect the bytes on the wire."""

    def send_udp(self, syslog_format: str, record: logging.LogRecord) -> bytes:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as server:
            server.bind(("127.0.0.1", 0))
            server.settimeout(5)
            handler = j2s.create_syslog_handler(
                "127.0.0.1",
                server.getsockname()[1],
                "udp",
                False,
                syslog_format,
                HOSTNAME,
            )
            self.addCleanup(handler.close)
            handler.handle(record)
            return server.recv(65535)

    def send_tcp(self, syslog_format: str, record: logging.LogRecord) -> bytes:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as server:
            server.bind(("127.0.0.1", 0))
            server.listen(1)
            server.settimeout(5)
            handler = j2s.create_syslog_handler(
                "127.0.0.1",
                server.getsockname()[1],
                "tcp",
                False,
                syslog_format,
                HOSTNAME,
            )
            self.addCleanup(handler.close)
            handler.handle(record)
            conn, _ = server.accept()
            with conn:
                conn.settimeout(5)
                handler.close()
                data = b""
                while chunk := conn.recv(65535):
                    data += chunk
                return data

    def test_rfc3164_udp_single_digit_day_without_nul(self) -> None:
        packet = self.send_udp("rfc3164", make_record(day=6))
        self.assertEqual(
            packet, b"<14>Dec  6 01:02:03 haos.example homeassistant: hello world"
        )
        self.assertNotIn(b"\x00", packet)

    def test_rfc3164_udp_double_digit_day_without_nul(self) -> None:
        packet = self.send_udp("rfc3164", make_record(day=12))
        self.assertEqual(
            packet, b"<14>Dec 12 01:02:03 haos.example homeassistant: hello world"
        )

    def test_rfc3164_udp_priority_follows_level(self) -> None:
        packet = self.send_udp("rfc3164", make_record(level=logging.ERROR))
        self.assertTrue(packet.startswith(b"<11>"), packet)

    def test_rfc3164_udp_non_ascii_message(self) -> None:
        packet = self.send_udp("rfc3164", make_record(message="gr\u00fc\u00dfe"))
        self.assertTrue(packet.endswith("gr\u00fc\u00dfe".encode()), packet)
        self.assertNotIn(b"\x00", packet)

    def test_rfc3164_tcp_keeps_nul_trailer(self) -> None:
        # without a datagram boundary the NUL is the only message delimiter
        stream = self.send_tcp("rfc3164", make_record(day=6))
        self.assertEqual(
            stream, b"<14>Dec  6 01:02:03 haos.example homeassistant: hello world\x00"
        )

    def test_rfc5424_udp_has_no_nul(self) -> None:
        packet = self.send_udp("rfc5424", make_record())
        self.assertTrue(packet.startswith(b"<14>1 2026-12-06T01:02:03."), packet)
        self.assertTrue(packet.endswith(b" - - hello world"), packet)
        self.assertNotIn(b"\x00", packet)

    def test_rfc5424_tcp_uses_octet_counting_without_nul(self) -> None:
        stream = self.send_tcp("rfc5424", make_record())
        length, _, frame = stream.partition(b" ")
        self.assertEqual(int(length), len(frame))
        self.assertTrue(frame.startswith(b"<14>1 2026-12-06T01:02:03."), frame)
        self.assertTrue(frame.endswith(b" - - hello world"), frame)
        self.assertNotIn(b"\x00", stream)

    def test_rfc3164_handler_options(self) -> None:
        for protocol, expected_nul in (("udp", False), ("tcp", True)):
            with self.subTest(protocol=protocol):
                handler = j2s.create_syslog_handler(
                    "127.0.0.1", 514, protocol, False, "rfc3164", HOSTNAME
                )
                self.addCleanup(handler.close)
                self.assertIsInstance(handler.formatter, j2s.Rfc3164Formatter)
                self.assertFalse(handler.octet_counting)
                self.assertIs(handler.append_nul, expected_nul)

    def test_rfc5424_handler_options(self) -> None:
        for protocol in ("udp", "tcp"):
            with self.subTest(protocol=protocol):
                handler = j2s.create_syslog_handler(
                    "127.0.0.1", 514, protocol, False, "rfc5424", HOSTNAME
                )
                self.addCleanup(handler.close)
                self.assertIsInstance(handler.formatter, j2s.Rfc5424Formatter)
                self.assertTrue(handler.octet_counting)
                self.assertFalse(handler.append_nul)


class ParseLogLevelTest(unittest.TestCase):
    def test_home_assistant_level_is_parsed(self) -> None:
        message = "2026-12-06 01:02:03.456 WARNING (MainThread) [x] y"
        self.assertEqual(j2s.parse_log_level(message, "homeassistant"), logging.WARNING)

    def test_unknown_container_is_not_parsed(self) -> None:
        self.assertEqual(j2s.parse_log_level("anything", "other"), logging.NOTSET)


if __name__ == "__main__":
    unittest.main()
