"""Listing parsers, one per board layout."""
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from .base import ListingItem, Source


def parse_board_a(html: str, page_url: str) -> list[ListingItem]:
    soup = BeautifulSoup(html, "html.parser")
    items = []
    for card in soup.select("article.job-card[data-job-id]"):
        link = card.select_one(".job-title a[href]")
        if link:
            items.append(ListingItem(card["data-job-id"], urljoin(page_url, link["href"])))
    return items


def parse_board_b(html: str, page_url: str) -> list[ListingItem]:
    soup = BeautifulSoup(html, "html.parser")
    items = []
    for row in soup.select("tr.posting[data-ref]"):
        link = row.select_one("td.role a[href]")
        if link:
            items.append(ListingItem(row["data-ref"], urljoin(page_url, link["href"])))
    return items


SOURCES = [
    Source("board-a", "InternHub", "/board-a", parse_board_a),
    Source("board-b", "CampusCareers", "/board-b", parse_board_b),
]
