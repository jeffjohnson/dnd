"""Search primary Core Markdown without a persistent index or JSONL access."""
from pathlib import Path
import re

SOURCE = Path(__file__).resolve().parents[1] / "books/shadowdark/sd/packets/incoming"
PAGE = re.compile(r"\{#p(\d+)[^}]*\}")
HEADING = re.compile(r"^(#{1,4}) (.+)$", re.M)


def sections(text, depth):
    headings = [m for m in HEADING.finditer(text) if len(m[1]) <= depth]
    for i, heading in enumerate(headings):
        if len(heading[1]) == depth:
            end = headings[i+1].start() if i+1 < len(headings) else len(text)
            yield PAGE.sub("", heading[2]).strip(), heading.start(), text[heading.start():end]


def mentions(text, label):
    # Match a heading's own lines, then retain its nested context once.
    headings = list(HEADING.finditer(text))
    covered = 0
    for i, heading in enumerate(headings):
        name = PAGE.sub("", heading[2]).strip()
        if heading.start() < covered or name == "CONTENTS":
            continue
        limit = headings[i+1].start() if i+1 < len(headings) else len(text)
        if label.lower() in text[heading.start():limit].lower():
            covered = next((h.start() for h in headings[i+1:] if len(h[1]) <= len(heading[1])), len(text))
            yield name, heading.start(), text[heading.start():covered]


class Reader:
    def __init__(self, cached=False):
        self.files = sorted(SOURCE.glob("*.md"))

        self.cache = [self.read(path) for path in self.files] if cached else None

    @staticmethod
    def read(path):
        text = path.read_text(encoding="utf-8").partition("## Primary Source Material")[2]
        text = text.partition("## Supporting Source Context")[0].rstrip().removesuffix("---")
        return text, text.lower()

    def fetch(self, intent, label):
        rows = []
        self.matched_files = set()
        for index, path in enumerate(self.files):
            text, folded = self.cache[index] if self.cache else self.read(path)
            if label.lower() not in folded:
                continue
            if intent == "attacks" and not re.search(r"^### "+re.escape(label.upper())+r"\b", text, re.M):
                continue
            depth = {"feature": 2, "failure": 2, "attacks": 4}.get(intent, 3)
            candidates = mentions(text, label) if intent == "impact" else sections(text, depth)
            for heading, start, block in candidates:
                if intent == "impact":
                    match = True
                elif intent == "feature":
                    match = f"**{label}.**" in block
                elif intent == "failure":
                    match = "**fail**" in block and label.lower() in block.lower()
                elif intent == "attacks":
                    match = "**ATTACK:**" in block
                elif intent == "focus":
                    match = re.search(r"\*\*Duration:\*\*\s+"+re.escape(label)+r"\b", block)
                else:
                    match = heading == label.upper() and "**Duration:**" in block
                if match:
                    self.matched_files.add(path)
                    page = PAGE.findall(text[:start] + block.splitlines()[0])
                    # A heading may inherit the final page of the preceding packet.
                    if not page and index:
                        prior, _ = self.cache[index-1] if self.cache else self.read(self.files[index-1])
                        page = PAGE.findall(prior)
                    block = re.split(r"(?m)^::: ", block)[0]
                    end = PAGE.findall(block) or page
                    rows.append([heading, int(page[-1]), int(end[-1]), PAGE.sub("", block).strip()])
        return sorted(rows)

    def close(self):
        pass
