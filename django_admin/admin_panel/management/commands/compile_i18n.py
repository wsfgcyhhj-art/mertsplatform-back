import array
import ast
import struct
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand


def _unquote(raw: str) -> str:
    return ast.literal_eval(raw)


def parse_po(po_path: Path) -> dict[str, str]:
    """Parse a .po file into {key: value} suitable for GNU gettext .mo compilation."""
    messages: dict[str, str] = {}
    msgctxt = None
    msgid_parts: list[str] = []
    msgid_plural_parts: list[str] = []
    msgstr_map: dict[int, list[str]] = {}
    state = None
    plural_idx = 0
    fuzzy = False

    def flush():
        nonlocal msgctxt, msgid_parts, msgid_plural_parts, msgstr_map, state, plural_idx, fuzzy
        if msgid_parts and not fuzzy:
            mid = ''.join(msgid_parts)
            if msgid_plural_parts:
                mid_full = mid + '\x00' + ''.join(msgid_plural_parts)
                val = '\x00'.join(''.join(msgstr_map.get(i, [])) for i in sorted(msgstr_map))
            else:
                mid_full = mid
                val = ''.join(msgstr_map.get(0, []))
            if msgctxt is not None:
                mid_full = f'{msgctxt}\x04{mid_full}'
            if mid_full == '' or val != '':
                messages[mid_full] = val
        msgctxt = None
        msgid_parts = []
        msgid_plural_parts = []
        msgstr_map = {}
        state = None
        plural_idx = 0
        fuzzy = False

    for raw_line in po_path.read_text(encoding='utf-8').splitlines():
        line = raw_line.strip()
        if not line:
            flush()
            continue
        if line.startswith('#,'):
            if 'fuzzy' in line:
                fuzzy = True
            continue
        if line.startswith('#'):
            continue
        if line.startswith('msgctxt '):
            if msgid_parts:
                flush()
            msgctxt = _unquote(line[8:].strip())
            state = 'msgctxt'
        elif line.startswith('msgid_plural '):
            msgid_plural_parts.append(_unquote(line[13:].strip()))
            state = 'msgid_plural'
        elif line.startswith('msgid '):
            if msgid_parts:
                flush()
            msgid_parts.append(_unquote(line[6:].strip()))
            state = 'msgid'
        elif line.startswith('msgstr['):
            end_idx = line.index(']')
            plural_idx = int(line[7:end_idx])
            msgstr_map.setdefault(plural_idx, []).append(_unquote(line[end_idx + 1:].strip()))
            state = 'msgstr_plural'
        elif line.startswith('msgstr '):
            msgstr_map.setdefault(0, []).append(_unquote(line[7:].strip()))
            state = 'msgstr'
        elif line.startswith('"'):
            piece = _unquote(line)
            if state == 'msgctxt':
                msgctxt = (msgctxt or '') + piece
            elif state == 'msgid':
                msgid_parts.append(piece)
            elif state == 'msgid_plural':
                msgid_plural_parts.append(piece)
            elif state == 'msgstr':
                msgstr_map.setdefault(0, []).append(piece)
            elif state == 'msgstr_plural':
                msgstr_map.setdefault(plural_idx, []).append(piece)

    flush()
    return messages


def write_mo(messages: dict[str, str], mo_path: Path) -> None:
    keys = sorted(messages.keys(), key=lambda s: s.encode('utf-8'))
    offsets = []
    ids = b''
    strs = b''
    for k in keys:
        kb = k.encode('utf-8')
        vb = messages[k].encode('utf-8')
        offsets.append((len(ids), len(kb), len(strs), len(vb)))
        ids += kb + b'\x00'
        strs += vb + b'\x00'

    keystart = 7 * 4 + 16 * len(keys)
    valuestart = keystart + len(ids)
    koffsets = []
    voffsets = []
    for o1, l1, o2, l2 in offsets:
        koffsets += [l1, o1 + keystart]
        voffsets += [l2, o2 + valuestart]

    output = struct.pack(
        'Iiiiiii',
        0x950412DE,
        0,
        len(keys),
        7 * 4,
        7 * 4 + len(keys) * 8,
        0,
        0,
    )
    output += array.array('i', koffsets).tobytes()
    output += array.array('i', voffsets).tobytes()
    output += ids + strs
    mo_path.write_bytes(output)


class Command(BaseCommand):
    help = 'Compile locale/*/LC_MESSAGES/django.po to django.mo using Python stdlib.'

    def handle(self, *args, **options):
        compiled = 0
        for locale_dir in getattr(settings, 'LOCALE_PATHS', []):
            base = Path(locale_dir)
            if not base.exists():
                continue
            for po_path in sorted(base.glob('*/LC_MESSAGES/*.po')):
                messages = parse_po(po_path)
                mo_path = po_path.with_suffix('.mo')
                write_mo(messages, mo_path)
                compiled += 1
                self.stdout.write(f'Compiled {po_path.relative_to(base.parent)} ({len(messages)} entries)')
        self.stdout.write(self.style.SUCCESS(f'Compiled {compiled} translation catalog(s).'))
