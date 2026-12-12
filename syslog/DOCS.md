# Syslog Home Assistant app

## How to use

This app allows you to send your HAOS logs to a remote syslog server.

## Configuration

App configuration:

```yaml
syslog_host: syslog.local
syslog_port: 514
syslog_protocol: udp
syslog_ssl: false
syslog_ssl_verfify: false
syslog_format: rfc3164
```

| key | name | description |
| --- | ---- | ----------- |
| `syslog_host` | Syslog host | The hostname or IP address of the remote syslog server to send HAOS logs to. |
| `syslog_port` | Syslog port | The port of the remote syslog server to send HAOS logs to. |
| `syslog_protocol` | Transfer protocol | The protocol to be used to send HAOS logs. |
| `syslog_ssl` | SSL encryption | Whether or not to to use ssl encryption (only supported with tcp). |
| `syslog_ssl_verfify` | SSL verify | Whether or not to verify ssl certificate. |
| `syslog_format` | Syslog format | The syslog message format, either `rfc3164` (BSD syslog) or `rfc5424` (ISO 8601 timestamps, structured data header). |

## Message format

The `syslog_format` option selects how each journal entry is sent.

| | `rfc3164` (BSD syslog) | `rfc5424` |
| --- | --- | --- |
| Timestamp | local time as `Mmm dd hh:mm:ss`, with the day of the month padded with a space (`Dec  6`, `Dec 12`) | ISO 8601 with microseconds and timezone offset |
| UDP | one message per datagram, no trailing NUL byte | one message per datagram, no trailing NUL byte |
| TCP | messages are terminated by a NUL byte | octet counting framing ([RFC6587 section 3.4.1][rfc6587-octet]) |

Example `rfc3164` messages:

```text
<14>Dec  6 01:02:03 haos homeassistant: example message
<14>Dec 12 01:02:03 haos homeassistant: example message
```

Receivers that strictly follow [RFC3164 section 4.1.2][rfc3164-timestamp] reject a zero-padded day (`Dec 06`), which is why it is padded with a space.

## Support

In case you've found a bug, please [open an issue on GitHub][issue].

[issue]: https://github.com/mib1185/ha-addon-syslog/issues
[rfc3164-timestamp]: https://datatracker.ietf.org/doc/html/rfc3164#section-4.1.2
[rfc6587-octet]: https://datatracker.ietf.org/doc/html/rfc6587#section-3.4.1

# You like my work?

<a href="https://www.buymeacoffee.com/mib1185" target="_blank"><img src="https://cdn.buymeacoffee.com/buttons/v2/default-yellow.png" alt="Buy Me A Coffee" height="41" width="174"></a>
