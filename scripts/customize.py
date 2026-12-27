"""Set the required LAN default and add an optional LuCI release link."""

import datetime
import ipaddress
import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GENERATOR = "package/base-files/files/bin/config_generate"
SYSTEM = "feeds/luci/modules/luci-mod-status/htdocs/luci-static/resources/view/status/include/10_system.js"
VERSION = "(L.isObject(boardinfo.release) ? boardinfo.release.description + ' / ' : '') + (luciversion || '')"


def default_ip():
    return str(ipaddress.IPv4Address((ROOT / "configs/default-ip").read_text().strip()))


def project_url():
    host = os.environ.get("GITHUB_SERVER_URL", "https://github.com")
    repo = os.environ.get("GITHUB_REPOSITORY", "BlackHu-art/openwrt-ci")
    return f"{host}/{repo}"


def apply(root):
    generator = root / GENERATOR
    text = generator.read_text()
    address = default_ip()
    lan = re.compile(r'(?m)^(\s*lan\)\s+ipad=\$\{ipaddr:-")([0-9.]+)("\})')
    matches = lan.findall(text)
    if len(matches) != 1 or matches[0][1] not in ("192.168.1.1", address):
        raise ValueError(f"Cannot identify the expected LAN address in {generator}")
    text = lan.sub(lambda m: m[1] + address + m[3], text)
    generator.write_text(re.sub(r"hostname='[^'\n]*'", "hostname='Roc'", text))
    if lan.findall(generator.read_text())[0][1] != address:
        raise ValueError(f"Failed to apply LAN address {address}")

    system = root / SYSTEM
    anchor = f"_('Firmware Version'), {VERSION},"
    js = system.read_text() if system.is_file() else ""
    if js.count(anchor) != 1:
        print(f"::warning::LuCI layout changed or absent. Skipping the optional release link in {system}.")
        return
    date = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    link = f"""_('Firmware Version'), E('span', {{}}, [
                {VERSION} + ' / ',
                E('a', {{ href: '{project_url()}/releases', target: '_blank',
                    rel: 'noopener noreferrer' }}, [ 'Built by Roc {date}' ])
            ]),"""
    system.write_text(js.replace(anchor, link))


if __name__ == "__main__":
    apply(Path.cwd())
