# Security Policy

This application can switch physical relay outputs. Treat protocol and UI
defects as potentially safety-relevant even when they do not affect the host
computer itself.

## Supported versions

Security and protocol-integrity fixes are applied to the latest `1.1.x`
release. Older source archives should be upgraded before field use.

## Reporting a problem

- For ordinary bugs, open a GitHub issue with the application version,
  protocol mode, Ubuntu version and a sanitized TX/RX excerpt.
- Do not publish real device credentials, public IP addresses, confidential
  site names or unredacted production logs.
- For a vulnerability that should not be public immediately, use the
  repository's private vulnerability-reporting channel when available.

Do not reproduce a suspected defect on an energized hazardous load. Use the
included local simulator or a disconnected low-risk test circuit first.

## Deployment boundaries

- Legacy TCP/UDP and Modbus TCP are plaintext device protocols without
  application-level authentication. Keep ports `50000` and `502` on an
  isolated control network or a trusted VPN; never expose them directly to the
  public internet.
- “紧急全部关闭” is a software command, not a hard-wired emergency stop. It
  cannot replace physical interlocks, contactors or an independently verified
  safety circuit.
- Dependency auto-install can be disabled with `CORX_AUTO_INSTALL=0` when the
  host's change-control policy forbids package installation.
