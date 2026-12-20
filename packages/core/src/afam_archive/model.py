from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from typing import Protocol


@dataclass(frozen=True)
class Source:
    url: str
    institution: str
    section: str


@dataclass(frozen=True)
class Query:
    start: date
    end: date  # inclusive


@dataclass(frozen=True)
class Document:
    source: Source
    native_id: str
    title: str
    published: str
    category: str
    url: str
    category_code: str = ""


@dataclass(frozen=True)
class Download:
    content: bytes
    content_type: str
    filename: str
    final_url: str = ""
    kind: str = "file"


class Provider(Protocol):
    name: str

    def detect(self, url: str) -> bool: ...
    def capabilities(self) -> set[str]: ...
    def institutions(self) -> dict[str, str]: ...
    def sources(self, institution: str) -> Iterable[Source]: ...
    def list_documents(self, source: Source, query: Query) -> Iterable[Document]: ...
    def download(self, document: Document) -> Download: ...
