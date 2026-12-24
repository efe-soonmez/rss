#!/usr/bin/env python3
"""Nesin Köyleri e-Kütüphane sayfasından RSS 2.0 feed'i üretir.

Kullanım: python3 nesin_rss.py [-o feed.xml] [--self-url https://.../feed.xml]
Yalnızca Python standart kütüphanesini kullanır.
"""
import argparse
import json
import os
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import format_datetime, parsedate_to_datetime
from html.parser import HTMLParser
from urllib.parse import quote, urljoin

HOME = "https://nesinkoyleri.org/e-kutuphane/"
PAGES = [HOME, HOME + "dokumanlar-listesi/"]
MEDIA = ("https://nesinkoyleri.org/wp-json/wp/v2/media?mime_type=application/pdf"
         "&per_page=100&_fields=date_gmt,source_url&page=")
DOC = re.compile(r"\.(pdf|djvu|epub|docx?|zip)$", re.I)
ATOM = "http://www.w3.org/2005/Atom"


def fetch(url, method="GET"):
    url = quote(url, safe=":/?&=%#")
    req = urllib.request.Request(url, method=method, headers={"User-Agent": "e-kutuphane-rss/1.0"})
    return urllib.request.urlopen(req, timeout=30)


def clean(text):
    return re.sub(r"\s+", " ", text).strip()


class Library(HTMLParser):
    """h4 başlıklarını kategori, li/tr içindeki belge linklerini öğe olarak toplar."""

    def __init__(self, base):
        super().__init__(convert_charrefs=True)
        self.base, self.items = base, []
        self.category, self.heading = "", None
        self.li, self.li_items, self.link = None, [], None

    def handle_starttag(self, tag, attrs):
        if tag == "h4":
            self.heading = ""
        elif tag in ("li", "tr"):
            self.end_li()
            self.li = ""
        elif tag == "br":
            self.handle_data(" ")
        elif tag == "a" and self.li is not None:
            url = urljoin(self.base, dict(attrs).get("href") or "")
            if DOC.search(url):
                self.link = {"url": url, "title": "", "category": self.category}

    def handle_endtag(self, tag):
        if tag == "h4" and self.heading is not None:
            self.category, self.heading = clean(self.heading.split("/")[0]), None
        elif tag == "a" and self.link:
            self.li_items.append(self.link)
            self.link = None
        elif tag == "td":
            self.handle_data(" · ")
        elif tag in ("li", "ul", "tr", "table"):
            self.end_li()

    def handle_data(self, data):
        if self.heading is not None:
            self.heading += data
        if self.li is not None:
            self.li += data
        if self.link:
            self.link["title"] += data

    def end_li(self):
        text = clean(self.li or "").strip(" ·")
        for item in self.li_items:
            item["title"] = clean(item["title"]) or item["url"].rsplit("/", 1)[-1]
            # "Lecture 1" gibi başlıklar tek başına anlamsız: satırın tamamını kullan
            if re.fullmatch(r"Lecture \d+", item["title"]):
                item["title"] = f"{self.category} – {text}"
            elif " · " in text:  # tablo satırı: makale · konu · kitap
                item["title"] = f"{self.category} – {item['title']}"
            item["description"] = text
            self.items.append(item)
        self.li, self.li_items = None, []


def upload_dates():
    """WordPress medya kayıtlarından {dosya adresi: yüklenme tarihi}."""
    dates, page, total = {}, 1, 1
    try:
        while page <= total:
            with fetch(MEDIA + str(page)) as r:
                total = int(r.headers["X-WP-TotalPages"])
                for m in json.load(r):
                    dates[m["source_url"]] = datetime.fromisoformat(m["date_gmt"]).replace(tzinfo=timezone.utc)
            page += 1
    except Exception as e:
        print(f"uyarı: medya kayıtları okunamadı ({e})", file=sys.stderr)
    return dates


def fallback_date(url):
    """Medya kaydı yoksa: Last-Modified, adresteki /YYYY/AA/ ile uyuşuyorsa; yoksa o ayın ilk günü.

    Last-Modified tek başına güvenilmez: eski dosyalarda sunucu taşıma tarihini (Nisan 2023) gösteriyor.
    """
    m = re.search(r"/uploads/(\d{4})/(\d{2})/", url)
    month = datetime(int(m[1]), int(m[2]), 1, tzinfo=timezone.utc) if m else None
    try:
        with fetch(url, "HEAD") as r:
            modified = parsedate_to_datetime(r.headers["Last-Modified"])
        if not month or (modified.year, modified.month) == (month.year, month.month):
            return modified
    except Exception as e:
        print(f"uyarı: tarih alınamadı: {url} ({e})", file=sys.stderr)
    return month


def build(items, self_url):
    ET.register_namespace("atom", ATOM)
    rss = ET.Element("rss", version="2.0")
    ch = ET.SubElement(rss, "channel")

    def add(parent, tag, text, **attrs):
        ET.SubElement(parent, tag, attrs).text = text

    add(ch, "title", "Nesin Köyleri – e-Kütüphane")
    add(ch, "link", HOME)
    add(ch, "description", "Nesin Köyleri e-Kütüphanesine eklenen ders notları ve kitaplar (resmî olmayan feed)")
    add(ch, "language", "tr")
    add(ch, "lastBuildDate", format_datetime(datetime.now(timezone.utc), usegmt=True))
    if self_url:
        ET.SubElement(ch, f"{{{ATOM}}}link", href=self_url, rel="self", type="application/rss+xml")
    for it in items:
        el = ET.SubElement(ch, "item")
        add(el, "title", it["title"])
        add(el, "link", quote(it["url"], safe=":/?&=%#"))
        add(el, "guid", it["url"], isPermaLink="false")
        if it["category"]:
            add(el, "category", it["category"])
        add(el, "description", it["description"])
        if it["date"]:
            add(el, "pubDate", format_datetime(it["date"].astimezone(timezone.utc), usegmt=True))
    ET.indent(rss)
    return ET.tostring(rss, encoding="utf-8", xml_declaration=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("-o", "--output", default="feed.xml")
    ap.add_argument("--self-url", help="feed'in yayınlanacağı adres")
    args = ap.parse_args()

    items = {}
    for page in PAGES:
        parser = Library(page)
        with fetch(page) as r:
            parser.feed(r.read().decode("utf-8"))
        parser.end_li()
        if not parser.items:  # sayfa yapısı değiştiyse eski feed'i bozma
            sys.exit(f"hata: {page} içinde belge bulunamadı, feed yazılmadı")
        for it in parser.items:
            items.setdefault(it["url"], it)

    items = list(items.values())
    dates = upload_dates()
    for it in items:
        it["date"] = dates.get(it["url"]) or fallback_date(it["url"])
    oldest = datetime.min.replace(tzinfo=timezone.utc)
    items.sort(key=lambda i: i["date"] or oldest, reverse=True)

    tmp = args.output + ".tmp"
    with open(tmp, "wb") as f:
        f.write(build(items, args.self_url))
    os.replace(tmp, args.output)
    print(f"{len(items)} öğe yazıldı: {args.output}")


if __name__ == "__main__":
    main()
