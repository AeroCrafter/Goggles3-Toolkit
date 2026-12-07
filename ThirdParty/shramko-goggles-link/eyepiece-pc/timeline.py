"""Picture timeline for a problem report (lane t3-d, stage d1.2).

Turns the lines of a run log into a compact timeline: one row per 3 s stats line of the sender (send rate,
growth of ``shown``, drops, pauses) and the events between them in order (restarts, ``picture stopped:`` /
``picture back:``, capture restarts, pauses, step-downs, the 360 lines, user marks ``user mark HH:MM:SS``).

Pure functions over text: no file, no network, no import of the sender or the launcher. The stats line is
PARSED as the sender writes it (contract C1 of ``t3-00-common.md``; ``eyepiece_pc.py`` builds it after
``if now - last >= 3:`` and ``stats_tail``); this module never changes it. A malformed or cut line never
raises: it is skipped and counted in ``skipped``.

Run log lines carry no clock, so ``t_s`` is seconds since the first stats line, counted as ``period_s`` per
logged stats line: 30 s by default (``LOGGED_PERIOD_S``: the launcher logs one stats line in ten), 3 s when
the caller passes the console stream. Approximate by design. Event text is the raw log text cut to ``TEXT_MAX`` chars,
except that the 360 player's file name is dropped; the report code still runs its sanitiser over the
rendered timeline like over any log text.
"""
import re

STATS_PERIOD_S = 3.0      # the sender writes one stats line every 3 s
LOG_EVERY = 10            # the launcher's on_stats logs line 1, 11, 21, ... (`state['n'] % 10 == 1`)
LOGGED_PERIOD_S = STATS_PERIOD_S * LOG_EVERY
TEXT_MAX = 160
LINE_MAX = 4000

_NUM = r'(-?\d+(?:\.\d+)?)'
STATS_HEAD = re.compile(
    r'send\s+' + _NUM + r' fps avg \|\s*' + _NUM + r' Mbit/s \| keys (\d+) \| late-dropped (\d+) \| '
    r'shown (\d+) dropped (\d+) decode (\d+)us')
STATS_TAIL = re.compile(
    r'\| send ' + _NUM + r' fps \| lat p50 ' + _NUM + r' p95 ' + _NUM + r' ms \| shown ' + _NUM
    + r' fps \| paused (\S+)(?: \| health (\S+))?\s*$')
MARK = re.compile(r'\buser mark (\d{2}:\d{2}:\d{2})\b')
WEB360_STATUS = re.compile(r'^web360: \S+ \d+p \| view ')

# (kind, test) in order; the first match names the event. Tests see the stripped line.
_EVENTS = (
    ('picture_stopped', lambda s: s.startswith('picture stopped:')),
    ('retry', lambda s: s.startswith('The goggles stopped showing the picture')),
    ('picture_back', lambda s: s.startswith('picture back:')),
    ('capture_restart', lambda s: s.startswith('Screen capture stopped (')
        or s.startswith('Restarting the screen capture')),
    ('capture_ended', lambda s: s.startswith('Capture ended after')),
    ('step', lambda s: s.startswith('autotune step-down') or s.startswith('autotune step-up')),
    ('restart', lambda s: 'restarting the pipeline' in s or 'restarting the encoder' in s
        or s.startswith('encoder stalled:')),
    ('encoder_next', lambda s: 'but showed none with this encoder' in s),
    ('session360_stopped', lambda s: s.startswith('The 360 session stopped')),
    ('picture_confirmed', lambda s: s.startswith('picture confirmed:')),
    ('connection', lambda s: ('connection' in s.lower() and ('lost' in s.lower() or 'reconnect' in s.lower()))
        or s.startswith('Connecting once more')),
    ('web360', lambda s: s.startswith('web360:') and not WEB360_STATUS.match(s)),
)


def _f(x):
    return float(x)


def parse_stats(line):
    """One stats line -> dict, or None when the line is not a complete stats line.

    Keys: ``avg_fps``, ``mbit``, ``keys``, ``late_dropped``, ``shown``, ``dropped``, ``decode_us``,
    ``send_fps``, ``lat_p50_ms``, ``lat_p95_ms``, ``shown_fps``, ``paused`` (str: ``False``, ``True``,
    ``health``, ``idle``), ``health`` (str or None), ``player360`` (None, ``playing``, ``paused``, ``end``)."""
    try:
        s = str(line)[:LINE_MAX]
        h = STATS_HEAD.search(s)
        t = STATS_TAIL.search(s) if h else None
        if not h or not t or t.start() < h.end():
            return None
        prefix = s[:h.start()].strip()
        p360 = None
        if prefix.startswith('360:'):
            head = prefix.split('|', 1)[0]
            p360 = 'end' if head.rstrip().endswith(' end') else ('paused' if ' paused' in head else 'playing')
        return {'avg_fps': _f(h.group(1)), 'mbit': _f(h.group(2)), 'keys': int(h.group(3)),
                'late_dropped': int(h.group(4)), 'shown': int(h.group(5)), 'dropped': int(h.group(6)),
                'decode_us': int(h.group(7)), 'send_fps': _f(t.group(1)), 'lat_p50_ms': _f(t.group(2)),
                'lat_p95_ms': _f(t.group(3)), 'shown_fps': _f(t.group(4)), 'paused': t.group(5),
                'health': t.group(6), 'player360': p360}
    except Exception:  # noqa: BLE001 - a bad line is skipped, never raised
        return None


def _is_paused(value):
    return value not in (None, 'False')


def _event_kind(s):
    for kind, test in _EVENTS:
        if test(s):
            return kind
    return None


def _lines(lines):
    if lines is None:
        return []
    if isinstance(lines, (str, bytes)):
        if isinstance(lines, bytes):
            lines = lines.decode('utf-8', 'replace')
        return lines.splitlines()
    return lines


def build(lines, period_s=LOGGED_PERIOD_S):
    """Run log lines (an iterable of str, or one str) -> timeline dict (see the contract in the lane status).

    {'intervals': [row], 'events': [event], 'summary': {...}, 'skipped': int}"""
    rows, events = [], []
    skipped = 0
    prev_shown = None
    prev_paused = False
    prev_360 = None
    for raw in _lines(lines):
        try:
            if isinstance(raw, bytes):
                raw = raw.decode('utf-8', 'replace')
            if not isinstance(raw, str):
                skipped += 1
                continue
            s = raw[:LINE_MAX].strip()
            if not s:
                continue
            t_now = len(rows) * period_s
            if 'fps avg' in s:
                st = parse_stats(s)
                if st is None:
                    skipped += 1
                    continue
                if prev_shown is None or st['shown'] < prev_shown:
                    growth = st['shown']                # first line, or the counter began again (new session)
                else:
                    growth = st['shown'] - prev_shown
                reset = prev_shown is not None and st['shown'] < prev_shown
                prev_shown = st['shown']
                paused = _is_paused(st['paused'])
                if paused != prev_paused:
                    events.append({'i': len(rows), 't_s': t_now, 'kind': 'pause' if paused else 'resume',
                                   'text': 'paused %s' % st['paused']})
                    prev_paused = paused
                if st['player360'] != prev_360:
                    if st['player360'] is not None:
                        events.append({'i': len(rows), 't_s': t_now, 'kind': 'player360',
                                       'text': '360 player %s' % st['player360']})
                    prev_360 = st['player360']
                row = dict(st)
                row.update(i=len(rows), t_s=t_now, shown_growth=growth, counter_reset=reset)
                rows.append(row)
                continue
            m = MARK.search(s)
            if m:
                events.append({'i': len(rows), 't_s': t_now, 'kind': 'mark', 'text': 'user mark ' + m.group(1)})
                continue
            kind = _event_kind(s)
            if kind:
                events.append({'i': len(rows), 't_s': t_now, 'kind': kind, 'text': s[:TEXT_MAX]})
        except Exception:  # noqa: BLE001 - never raise on a log line
            skipped += 1
    return {'intervals': rows, 'events': events, 'summary': _summary(rows, events, period_s), 'skipped': skipped}


def _summary(rows, events, period_s):
    longest, longest_at, run, run_start = 0, None, 0, None
    for r in rows[1:]:                         # the first row has no earlier count to grow from
        if r['shown_growth'] <= 0 and not _is_paused(r['paused']):
            if run == 0:
                run_start = r['t_s']
            run += 1
            if run > longest:
                longest, longest_at = run, run_start
        else:
            run = 0
    count = {}
    for e in events:
        count[e['kind']] = count.get(e['kind'], 0) + 1
    send = [r['send_fps'] for r in rows]
    return {
        'stats_lines': len(rows),
        'period_s': period_s,
        'duration_s': len(rows) * period_s,
        'send_fps_mean': round(sum(send) / len(send), 1) if send else None,
        'send_fps_min': min(send) if send else None,
        'shown_growth_total': sum(r['shown_growth'] for r in rows),
        'dropped_last': rows[-1]['dropped'] if rows else None,
        'late_dropped_last': rows[-1]['late_dropped'] if rows else None,
        'restarts': count.get('restart', 0) + count.get('capture_restart', 0),
        'picture_stopped': count.get('picture_stopped', 0),
        'picture_back': count.get('picture_back', 0),
        'pauses': count.get('pause', 0),
        'marks': count.get('mark', 0),
        'longest_no_shown_s': longest * period_s,
        'longest_no_shown_at_s': longest_at,
        'events_by_kind': count,
    }


def render(tl, max_rows=120):
    """Timeline dict -> compact text for the report (rows and events merged in order)."""
    sm = tl.get('summary', {})
    out = ['picture timeline: %d stats lines (~%.0f s), send mean %s fps, shown +%s, restarts %s, '
           'picture stopped %s, longest without new shown frames %.0f s%s, marks %s, skipped lines %s'
           % (sm.get('stats_lines', 0), sm.get('duration_s', 0), sm.get('send_fps_mean'),
              sm.get('shown_growth_total', 0), sm.get('restarts', 0), sm.get('picture_stopped', 0),
              sm.get('longest_no_shown_s', 0),
              '' if sm.get('longest_no_shown_at_s') is None else ' at +%.0f s' % sm['longest_no_shown_at_s'],
              sm.get('marks', 0), tl.get('skipped', 0))]
    rows = tl.get('intervals', [])
    keep = set(range(len(rows)))
    if len(rows) > max_rows:
        half = max_rows // 2
        keep = set(range(half)) | set(range(len(rows) - half, len(rows)))
        for e in tl.get('events', []):            # rows next to an event stay
            keep |= {e['i'] - 1, e['i']}
    by_row = {}
    for e in tl.get('events', []):
        by_row.setdefault(e['i'], []).append(e)
    gap = False
    for i in range(len(rows) + 1):
        for e in by_row.get(i, []):
            out.append('  +%5.0f s  %-17s %s' % (e['t_s'], e['kind'], e['text']))
        if i == len(rows):
            break
        if i not in keep:
            if not gap:
                out.append('  ...')
                gap = True
            continue
        gap = False
        r = rows[i]
        out.append('  +%5.0f s  send %5.1f fps %5.1f Mbit/s  shown +%-5d (%5.1f fps) dropped %d late %d paused %s%s'
                   % (r['t_s'], r['send_fps'], r['mbit'], r['shown_growth'], r['shown_fps'], r['dropped'],
                      r['late_dropped'], r['paused'], ' 360 %s' % r['player360'] if r['player360'] else ''))
    return '\n'.join(out) + '\n'
