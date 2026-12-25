#!/usr/bin/env python3
"""Export standalone tiddlers from a TiddlyWiki HTML URL or local file.

Examples:
  python3 bin/extract-tw-tiddlers.py https://kookma.github.io/TW-Kashi/ \
      --tag '$:/tags/Palette' -o palettes.json
  python3 bin/extract-tw-tiddlers.py wiki.html --prefix '$:/palettes/' --list

Without filters, exports all stored tiddlers. Repeated values within a filter
are alternatives; different filters are combined with AND. Does not unpack
plugin/theme bundles or execute TiddlyWiki filter expressions.
"""

import argparse
import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen


class TiddlerStoreParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.in_store = False
        self.parts = []
        self.tiddlers = []
        self.stores = 0

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "script" and "tiddlywiki-tiddler-store" in attrs.get("class", "").split():
            self.in_store = True
            self.parts = []

    def handle_data(self, data):
        if self.in_store:
            self.parts.append(data)

    def handle_endtag(self, tag):
        if tag == "script" and self.in_store:
            store = json.loads("".join(self.parts))
            if not isinstance(store, list) or not all(
                isinstance(t, dict) and isinstance(t.get("title"), str) for t in store
            ):
                raise ValueError("Expected a JSON array of tiddler objects with titles")
            self.tiddlers.extend(store)
            self.stores += 1
            self.in_store = False


def extract_tiddlers(html):
    store = TiddlerStoreParser()
    store.feed(html)
    store.close()
    if store.in_store:
        raise ValueError("Incomplete JSON tiddler store")
    if not store.stores:
        raise ValueError(
            "No JSON tiddler store found. Legacy, encrypted, or externally loaded "
            "stores are not supported."
        )
    return store.tiddlers


def parse_tags(value):
    # TiddlyWiki string lists enclose tags containing spaces in [[double brackets]].
    if isinstance(value, list):
        return value
    return [bracketed or bare for bracketed, bare in re.findall(r"\[\[(.*?)\]\]|(\S+)", value, re.DOTALL)]


def matches(tiddler, titles, prefixes, tags):
    title = tiddler["title"]
    return (
        (not titles or title in titles)
        and (not prefixes or any(title.startswith(prefix) for prefix in prefixes))
        and (not tags or any(tag in parse_tags(tiddler.get("tags", "")) for tag in tags))
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("source", help="Published HTML URL (HTTP/HTTPS) or local HTML file")
    parser.add_argument("-o", "--output", type=Path, default=Path("tiddlers.json"))
    parser.add_argument("--title", action="append", default=[], help="Exact title to select (repeatable)")
    parser.add_argument("--prefix", action="append", default=[], help="Title prefix to select (repeatable)")
    parser.add_argument("--tag", action="append", default=[], help="Exact tag to select (repeatable)")
    parser.add_argument("--field", nargs=2, action="append", default=[], metavar=("NAME", "VALUE"),
                        help="Set a field on each exported tiddler (repeatable)")
    parser.add_argument("--comment", action="append", default=[], metavar="TEXT",
                        help="Prepend a # comment line to each exported tiddler (dictionary tiddlers only; repeatable)")
    parser.add_argument("--list", action="store_true", help="List matching titles without writing a file")
    args = parser.parse_args()

    try:
        if urlsplit(args.source).scheme in ("http", "https"):
            request = Request(args.source, headers={"User-Agent": "TiddlyWiki-tiddler-export/1.0"})
            with urlopen(request, timeout=60) as response:
                html = response.read().decode("utf-8-sig")
        else:
            html = Path(args.source).read_text(encoding="utf-8-sig")
        tiddlers = [
            t for t in extract_tiddlers(html)
            if matches(t, args.title, args.prefix, args.tag)
        ]
        if not tiddlers:
            raise ValueError("No tiddlers matched the selected filters")
        if not args.list:
            for tiddler in tiddlers:
                tiddler.update(args.field)
                if args.comment:
                    if tiddler.get("type") != "application/x-tiddler-dictionary":
                        raise ValueError("--comment requires application/x-tiddler-dictionary tiddlers")
                    comments = "".join(f"# {line}\n" for comment in args.comment for line in comment.splitlines())
                    tiddler["text"] = comments + tiddler.get("text", "")
            args.output.write_text(json.dumps(tiddlers, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except (OSError, URLError, ValueError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1

    for tiddler in tiddlers:
        print(tiddler["title"])
    if not args.list:
        print(f"Exported {len(tiddlers)} tiddlers to {args.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
