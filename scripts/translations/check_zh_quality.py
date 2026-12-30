#!/usr/bin/env python3
# Licensed to the Apache Software Foundation (ASF) under one
# or more contributor license agreements.  See the NOTICE file
# distributed with this work for additional information
# regarding copyright ownership.  The ASF licenses this file
# to you under the Apache License, Version 2.0 (the
# "License"); you may not use this file except in compliance
# with the License.  You may obtain a copy of the License at
#
#   http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing,
# software distributed under the License is distributed on an
# "AS IS" BASIS, WITHOUT WARRANTIES OR CONDITIONS OF ANY
# KIND, either express or implied.  See the License for the
# specific language governing permissions and limitations
# under the License.
"""Quality checks for the zh (Simplified Chinese) catalog.

Checks structural guarantees the standard CI jobs do not cover:
- placeholder / brace parity between msgid and msgstr;
- plural form count (zh has nplurals=1);
- do-not-translate registry entries stay untranslated;
- glossary terms (scripts/translations/glossaries/zh.json);
- no traditional-only characters and consistent formal register;
- warns about untranslated entries and fuzzy counts.

Usage:
    python scripts/translations/check_zh_quality.py
    python scripts/translations/check_zh_quality.py --po PATH --glossary PATH
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

try:
    import polib  # type: ignore[import-untyped]
except ImportError:  # pragma: no cover
    print("polib is required. Run: pip install -r superset/translations/requirements.txt", file=sys.stderr)
    sys.exit(2)

ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_PO = ROOT / "superset/translations/zh/LC_MESSAGES/messages.po"
DEFAULT_GLOSSARY = Path(__file__).resolve().parent / "glossaries/zh.json"
DEFAULT_DNT = ROOT / "superset/translations/do-not-translate.txt"

NAMED = re.compile(r"%\(([^)]+)\)[sdfr]")
POS = re.compile(r"%(?:\d+\$)?[sdfr]")
BRACE = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}")
TRADITIONAL = set(
    "資圖錶覽詢設為與個從開關顯選擇儲載連檢匯變權帳號碼單據庫刪這無語頁鍵項時間問題錯誤試輸處應僅會後裡過還進麼嗎請讓對將給"
)


def placeholders(text: str) -> set[str]:
    out = {f"%({m.group(1)})" for m in NAMED.finditer(text)}
    out |= {m.group(0) for m in POS.finditer(text)}
    out |= {f"{{{m.group(1)}}}" for m in BRACE.finditer(text)}
    return out


def value(entry: polib.POEntry) -> str:
    if entry.msgid_plural:
        return next((v for v in entry.msgstr_plural.values() if v), "")
    return entry.msgstr


def load_dnt(path: Path) -> set[str]:
    if not path.exists():
        return set()
    return {
        line.strip()
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--po", type=Path, default=DEFAULT_PO)
    parser.add_argument("--glossary", type=Path, default=DEFAULT_GLOSSARY)
    parser.add_argument("--dnt", type=Path, default=DEFAULT_DNT)
    args = parser.parse_args(argv)

    import json

    glossary = json.loads(args.glossary.read_text(encoding="utf-8"))
    terms: dict[str, str] = glossary.get("terms", {})
    keep_english: list[str] = glossary.get("keep_english", [])
    exceptions: dict[str, str] = glossary.get("exceptions", {})
    register: str = glossary.get("register", "您")
    dnt = load_dnt(args.dnt)

    po = polib.pofile(str(args.po))
    entries = [e for e in po if e.msgid and not e.obsolete]
    errors: list[str] = []
    warnings: list[str] = []
    untranslated = 0
    fuzzy = 0

    for e in entries:
        msgstr = value(e)
        if not msgstr:
            untranslated += 1
            continue
        if "fuzzy" in e.flags:
            fuzzy += 1
        is_dnt = e.msgid in dnt or "do-not-translate" in (e.comment or "")
        if is_dnt:
            if msgstr != e.msgid:
                errors.append(f"do-not-translate entry translated: {e.msgid!r} -> {msgstr!r}")
            continue
        src_parts = [e.msgid] + ([e.msgid_plural] if e.msgid_plural else [])
        src_ph: set[str] = set()
        for part in src_parts:
            src_ph |= placeholders(part)
        dst_ph = placeholders(msgstr)
        if src_ph != dst_ph:
            errors.append(f"placeholder mismatch {e.msgid!r}: src={sorted(src_ph)} dst={sorted(dst_ph)}")
        if e.msgid_plural and len(e.msgstr_plural) != 1:
            errors.append(f"zh must have 1 plural form: {e.msgid!r} has {len(e.msgstr_plural)}")
        trad = sorted({c for c in msgstr if c in TRADITIONAL})
        if glossary.get("rules", {}).get("forbid_traditional_chars", True) and trad:
            errors.append(f"traditional chars {trad}: {e.msgid!r} -> {msgstr!r}")
        if e.msgid not in exceptions:
            for term, zh_term in terms.items():
                if e.msgid == term and zh_term not in msgstr:
                    errors.append(f"term {term!r} should use {zh_term!r}: {e.msgid!r} -> {msgstr!r}")
            for term in keep_english:
                if e.msgid == term and term not in msgstr:
                    errors.append(f"term {term!r} should stay English: {e.msgid!r} -> {msgstr!r}")
            if "SQL Lab" in e.msgid and "SQL Lab" not in msgstr:
                errors.append(f"'SQL Lab' should stay English: {e.msgid!r} -> {msgstr!r}")
        if register == "您" and e.msgid != "hello" and re.search(r"(?<!迷)你", msgstr):
            warnings.append(f"informal 你 used: {e.msgid!r} -> {msgstr!r}")
        if len(re.findall(r"[A-Za-z]{2,}", msgstr)) >= 8 and not re.search(r"[\u4e00-\u9fff]", msgstr):
            warnings.append(f"possible untranslated English: {e.msgid!r}")

    print(
        f"zh entries={len(entries)} untranslated={untranslated} fuzzy={fuzzy} "
        f"errors={len(errors)} warnings={len(warnings)}"
    )
    for item in errors[:100]:
        print("ERROR:", item)
    for item in warnings[:50]:
        print("WARN:", item)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
