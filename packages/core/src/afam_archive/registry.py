import json
from importlib.metadata import entry_points
from importlib.resources import files
from urllib.parse import urlsplit

from .model import Provider


class Registry:
    def __init__(self) -> None:
        self.providers: dict[str, Provider] = {}
        for entry in entry_points(group="afam_archive.providers"):
            self.providers[entry.name] = entry.load()()

    def detect(self, url: str) -> tuple[str, bool]:
        for name, provider in self.providers.items():
            if provider.detect(url):
                return name, True
        host = urlsplit(url).hostname or ""
        catalog = json.loads(
            files("afam_archive")
            .joinpath("provider-signatures.json")
            .read_text(encoding="utf-8")
        )
        for name, domains in catalog.items():
            if any(host == domain or host.endswith("." + domain) for domain in domains):
                return name, False
        return "unknown", False
