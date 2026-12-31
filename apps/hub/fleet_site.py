"""Deployment-specific fleet settings supplied by the source checkout."""

import json
from pathlib import Path

try:
    _site = json.loads(Path(__file__).with_name("fleet-site.json").read_text())
except FileNotFoundError:
    _site = {}

WORKSTATION = _site.get("workstation", "example-workstation")
TERMINAL_USER = _site.get("terminal_user")
HOSTNAME_ALIASES = _site.get("hostname_aliases", {})
TERMINAL_HOSTS = ("mba", "nas", WORKSTATION, "spartan") if _site else ()

LAPTOP_BASTION = _site.get("laptop_bastion", "bastion-laptop")
STORAGE_BASTION = _site.get("storage_bastion", "bastion-storage")
