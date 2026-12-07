"""Copy gui/ui/i18n/en.json into shell.html's inline English table (the fallback that needs no file).

Run after editing en.json:  python scripts/sync_shell_i18n.py   (tests/test_gui_i18n.py checks they are equal).
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SHELL = ROOT / 'gui' / 'ui' / 'shell.html'
EN = ROOT / 'gui' / 'ui' / 'i18n' / 'en.json'
BEGIN, END = '<!-- i18n-en:begin -->', '<!-- i18n-en:end -->'


def block():
    table = json.loads(EN.read_text(encoding='utf-8'))
    body = json.dumps(table, ensure_ascii=False, separators=(',', ':')).replace('<', '\\u003c')
    return BEGIN + '\n<script type="application/json" id="i18n-en">' + body + '</script>\n' + END


def main():
    text = SHELL.read_text(encoding='utf-8', newline='')
    nl = '\r\n' if '\r\n' in text else '\n'
    new = block().replace('\n', nl)
    pat = re.compile(re.escape(BEGIN) + r'.*?' + re.escape(END), re.S)
    if not pat.search(text):
        sys.exit('markers not found in shell.html')
    out = pat.sub(lambda m: new, text, count=1)
    if out != text:
        SHELL.write_text(out, encoding='utf-8', newline='')
        print('shell.html updated')


if __name__ == '__main__':
    main()
