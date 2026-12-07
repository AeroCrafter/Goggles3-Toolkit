"""Verify the native Annex-B stream with FFmpeg's independent H.264 parser and decoder.

With --sglf the input is the record stream that macos-native/sgl-capture writes to stdout. The
records are checked here, then their access units go through the same Annex-B and FFmpeg checks.
With --expect-ids, also compare the decoded synthetic markers with a JSON array of uint32 identities
in expected emitted-picture order (one per FRAMES). The list is supplied by the caller. This checks
picture identity and order against that list. Submitted-slot accounting requires separate evidence.
"""
import argparse
import json
import re
import statistics
import struct
import subprocess
import tempfile
from pathlib import Path

# The record layout of macos-native/sgl-capture (also read by NativeDemuxer in eyepiece-pc/flvdemux.py):
# "SGLF", u32 length (LE), u8 flags (bit0 = keyframe), u64 time in microseconds (LE), then `length`
# bytes of one Annex-B access unit. Written out again here so the check does not reuse the sender's parser.
SGLF = struct.Struct('<4sIBQ')
SGLF_KEY = 0x01
SGLF_MAX = 8 * 1024 * 1024     # the sender's MAX_TAG limit for one record
START = b'\0\0\0\1'
ADJACENT_IDR = ('two IDR access units in a row (pictures {} and {}); '
                'pass --allow-adjacent-idr if the stream is meant to be like that')


def require(condition, message):
    if not condition:
        raise SystemExit(message)


def read_sglf(data):
    """Split SGLF records into (offset, flags, time_us, access unit); stop at the first broken record."""
    records = []
    offset = 0
    while offset < len(data):
        where = f'SGLF record {len(records)} at byte {offset}'
        require(len(data) - offset >= SGLF.size,
                f'{where}: truncated header ({len(data) - offset} of {SGLF.size} bytes)')
        magic, length, flags, time_us = SGLF.unpack_from(data, offset)
        require(magic == b'SGLF', f'{where}: bad magic {magic!r}, expected b\'SGLF\'')
        require(0 < length <= SGLF_MAX, f'{where}: length {length} outside 1..{SGLF_MAX}')
        require(not flags & ~SGLF_KEY, f'{where}: unknown flag bits 0x{flags & ~SGLF_KEY:02x} (only bit0 = keyframe)')
        body = offset + SGLF.size
        require(len(data) - body >= length,
                f'{where}: truncated access unit ({len(data) - body} of {length} bytes)')
        records.append((offset, flags, time_us, data[body:body + length]))
        offset = body + length
    require(records, 'no SGLF records')
    return records


def check_sglf(records, allow_adjacent_idr=False):
    """Each record holds one access unit whose keyframe flag matches its IDR slices.

    The layout follows what sgl-capture writes and NativeDemuxer in eyepiece-pc/flvdemux.py reads: one AUD first,
    AUD, SPS, PPS in front of a keyframe, at least one slice. Two keyframe records in a row fail
    unless allow_adjacent_idr.
    """
    previous_key = False
    for index, (offset, flags, _, au) in enumerate(records):
        where = f'SGLF record {index} at byte {offset}'
        require(au.startswith(START + b'\x09'), f'{where}: access unit does not start with a four-byte AUD')
        nals = au.split(START)[1:]
        require(all(nals), f'{where}: empty NAL unit')
        types = [nal[0] & 0x1F for nal in nals]
        require(types.count(9) == 1, f'{where}: {types.count(9)} AUDs, expected one per access unit')
        require(1 in types or 5 in types, f'{where}: no slice')
        key = bool(flags & SGLF_KEY)
        require(key or 5 not in types, f'{where}: IDR slice but the keyframe flag is not set')
        require(not key or 5 in types, f'{where}: keyframe flag set but no IDR slice')
        require(not key or types[:3] == [9, 7, 8], f'{where}: keyframe must start with AUD, SPS, PPS')
        require(not (key and previous_key) or allow_adjacent_idr,
                f'{where}: two keyframes in a row (records {index - 1} and {index}); '
                'pass --allow-adjacent-idr if the stream is meant to be like that')
        previous_key = key
    keys = sum(flags & SGLF_KEY for _, flags, _, _ in records)
    print(f'{len(records)} SGLF records, {keys} keyframes, {sum(len(r[3]) for r in records)} access-unit bytes')


def report_sglf_times(records):
    """Print what the time field does. Informational only: nothing here fails the stream."""
    times = [time_us for _, _, time_us, _ in records]
    steps = [b - a for a, b in zip(times, times[1:])]
    if not steps:
        print('SGLF time: one record, no intervals')
        return
    equal = sum(step == 0 for step in steps)
    back = [i + 1 for i, step in enumerate(steps) if step < 0]
    forward = sorted(step for step in steps if step > 0)
    line = (f'SGLF time (not checked): span {(times[-1] - times[0]) / 1000:.1f} ms, '
            f'{equal} equal and {len(back)} backward steps')
    if forward:
        line += f', interval median {statistics.median(forward) / 1000:.3f} ms max {forward[-1] / 1000:.3f} ms'
    print(line)
    if back:
        print(f'  first backward step at record {back[0]}: {times[back[0] - 1]} -> {times[back[0]]} us')


def validate_annexb(path):
    start = b'\0\0\0\1'
    first, *nals = Path(path).read_bytes().split(start)
    require(not first and nals, 'expected a four-byte Annex-B start code')
    forbidden = re.compile(rb'\x00\x00[\x00-\x02]|\x00\x00\x03[\x04-\xff]')
    escapes = 0
    for nal in nals:
        require(nal and not (nal[0] & 0x80), 'invalid NAL header')
        require(not forbidden.search(nal[1:]), 'invalid emulation prevention')
        escapes += nal[1:].count(b'\0\0\3')
    print(f'{len(nals)} Annex-B NAL units, {escapes} emulation-prevention bytes')


def validate_trace(lines, expected, allow_adjacent_idr=False):
    field = re.compile(r'\]\s+\d+\s+(\w+)\s+([01]+)\s+=\s+(\d+)\s*$')
    nal = None
    picture = -1
    frames = keys = wraps = 0
    last_idr = False
    seen = []
    sps = pps = None

    for line in lines:
        match = field.search(line)
        if not match:
            continue
        name, bits, value = match.groups()
        value = int(value)
        if name == 'nal_unit_type':
            nal = value
            if nal == 9:
                require(frames == 0 or picture >= 0, 'access unit has no slices')
                frames += 1
                picture = -1
                seen.clear()
            if frames:
                seen.append(nal)
        elif name == 'seq_parameter_set_id':
            if nal == 7:
                sps = value
            elif nal == 8:
                require(value == sps, 'PPS references unknown SPS')
        elif name == 'pic_parameter_set_id':
            if nal == 8:
                pps = value
            elif nal in (1, 5):
                require(value == pps, 'slice references unknown PPS')
        elif name in ('log2_max_frame_num_minus4', 'max_num_ref_frames',
                      'frame_mbs_only_flag', 'num_ref_idx_l0_default_active_minus1'):
            require(value == int(name in ('max_num_ref_frames', 'frame_mbs_only_flag')), name)
        elif name == 'slice_type':
            require(value % 5 in (0, 2), 'unexpected slice type')
        elif name == 'frame_num':
            if picture < 0:
                require(nal != 5 or not last_idr or allow_adjacent_idr, ADJACENT_IDR.format(frames - 2, frames - 1))
                last_idr = nal == 5
                if nal == 5:
                    require(seen[:3] == [9, 7, 8], 'IDR must have preceding AUD, SPS and PPS')
                    keys += 1
                    since_idr = 0
                else:
                    require(keys > 0, 'stream did not begin with an IDR')
                    since_idr += 1
                    wraps += since_idr % 16 == 0
                picture = since_idr
            require(len(bits) == 4 and value == picture % 16, 'frame number mismatch')
        elif name == 'pic_order_cnt_lsb':
            require(picture >= 0 and value == picture % (1 << len(bits)), 'picture order mismatch')

    require(frames == expected and picture >= 0 and keys > 0, 'incomplete stream')
    print(f'{frames} Annex-B access units, {keys} IDRs, {wraps} frame-number wraps')


def validate_trace_default(lines, expected, allow_adjacent_idr=False):
    """Check a stream as the encoder emits it, without the PR #11 SPS/slice rewrite.

    validate_trace() above checks the rewritten stream (4-bit frame_num, an AUD before every
    access unit, one reference frame). The default path sends the VideoToolbox stream as is,
    so here only what any H.264 decoder, the goggles included, relies on is required: the
    stream starts with an IDR, SPS and PPS come before every IDR, only I and P slices,
    frame_num counts reference pictures since the IDR modulo its own bit width, and the
    picture order count of each picture is new within its IDR period. An access unit starts
    at a slice with first_mb_in_slice == 0, so AUDs are optional. Two IDR pictures in a row
    fail unless allow_adjacent_idr: one keyframe source must not add a second IDR next to another.
    """
    field = re.compile(r'\]\s+\d+\s+(\w+)\s+([01]+)\s+=\s+(\d+)\s*$')
    nal = ref_idc = None
    prefix = []
    frames = keys = refs = 0
    picture_ref = last_idr = False
    pocs = {}
    sps = pps = None

    for line in lines:
        match = field.search(line)
        if not match:
            continue
        name, bits, value = match.groups()
        value = int(value)
        if name == 'nal_ref_idc':
            ref_idc = value
        elif name == 'nal_unit_type':
            nal = value
            if nal not in (1, 5):
                prefix.append(nal)
        elif name == 'seq_parameter_set_id':
            if nal == 7:
                sps = value
            elif nal == 8:
                require(value == sps, 'PPS references unknown SPS')
        elif name == 'pic_parameter_set_id':
            if nal == 8:
                pps = value
            elif nal in (1, 5):
                require(value == pps, 'slice references unknown PPS')
        elif name == 'first_mb_in_slice' and nal in (1, 5) and value == 0:
            if frames and picture_ref:
                refs += 1
            frames += 1
            require(nal != 5 or not last_idr or allow_adjacent_idr, ADJACENT_IDR.format(frames - 2, frames - 1))
            last_idr = nal == 5
            if nal == 5:
                require(7 in prefix and 8 in prefix, 'IDR must be preceded by SPS and PPS')
                keys += 1
                refs = 0
            else:
                require(keys > 0, 'stream did not begin with an IDR')
            picture_ref = bool(ref_idc)
            prefix.clear()
        elif name == 'slice_type' and nal in (1, 5):
            require(value % 5 in (0, 2), 'unexpected slice type')
        elif name == 'frame_num' and nal in (1, 5):
            require(keys > 0 and value == refs % (1 << len(bits)), 'frame number mismatch')
        elif name == 'pic_order_cnt_lsb' and nal in (1, 5):
            # Slices of one picture share a POC; the next picture needs another one. Only the
            # previous picture is compared, since the LSB wraps inside a long IDR period.
            if pocs.get('frame') != frames:
                require(pocs.get('value') != value or nal == 5, 'picture order count repeated')
                pocs.update(frame=frames, value=value)
            else:
                require(pocs['value'] == value, 'slices of one picture disagree on POC')

    require(frames == expected and keys > 0, 'incomplete stream')
    print(f'{frames} access units, {keys} IDRs (default path, no rewrite)')


def read_expected_ids(path, frames):
    """Read a nonempty JSON array of exactly one uint32 identity per expected picture."""
    try:
        identities = json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError, RecursionError) as exc:
        raise ValueError(f'cannot read expected identities: {exc}') from None
    if not isinstance(identities, list):
        raise ValueError('expected identities must be a JSON array')
    if frames < 1 or len(identities) != frames:
        raise ValueError(f'expected {frames} identities (FRAMES must be positive), got {len(identities)}')
    for index, identity in enumerate(identities):
        if type(identity) is not int or not 0 <= identity <= 0xffffffff:
            raise ValueError(f'identity at index {index} must be an integer from 0 through 4294967295')
    return identities


def check_markers(pixels, expected_ids):
    """Check the #119 luma marker shared with TN000's #182 synthetic checker."""
    width = 40
    require(len(pixels) % width == 0, 'incomplete decoded marker row')
    count = len(pixels) // width
    require(count == len(expected_ids), f'marker decoder returned {count} pictures, expected {len(expected_ids)}')
    for index, expected in enumerate(expected_ids):
        row = pixels[index * width:(index + 1) * width]
        bits = ''.join('1' if sample >= 126 else '0' for sample in row)
        require(bits[:4] == '1010' and bits[-4:] == '0101', f'unreadable marker in decoded picture {index}')
        actual = int(bits[4:-4], 2)
        require(actual == expected, f'decoded picture {index} has identity {actual}, expected {expected}')


def decode_markers(ffmpeg, stream):
    # Require the full marker extent before applying the shared crop. FFmpeg otherwise clamps
    # the crop offset on a short frame. Both crops apply again if the decoder changes dimensions.
    marker_filter = 'crop=1280:48:0:0,crop=1280:32:0:16,scale=40:1:flags=area,format=gray'
    command = [
        ffmpeg, '-nostdin', '-v', 'error', '-xerror', '-err_detect', 'explode',
        '-threads', '1', '-c:v', 'h264', '-f', 'h264', '-i', str(stream), '-map', '0:v:0',
        '-fps_mode', 'passthrough', '-filter_threads', '1', '-vf', marker_filter,
        '-f', 'rawvideo', '-threads', '1', '-',
    ]
    try:
        return subprocess.check_output(command)
    except OSError as exc:
        raise SystemExit(f'cannot run marker decoder: {exc}') from None
    except subprocess.CalledProcessError as exc:
        if exc.returncode < 0:
            raise SystemExit(f'marker decoder stopped by signal {-exc.returncode}') from None
        raise SystemExit(f'strict marker decode failed (FFmpeg exit status {exc.returncode}; '
                         'its messages are above)') from None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stream')
    parser.add_argument('frames', type=int)
    parser.add_argument('--ffmpeg', default='ffmpeg')
    parser.add_argument('--rewritten', action='store_true',
                        help='the stream went through the PR #11 SPS/slice rewrite: require the '
                             '4-bit frame_num, an AUD per access unit and one reference frame')
    parser.add_argument('--size', default='1920x1080', help='expected decoded size, WxH')
    parser.add_argument('--sglf', action='store_true',
                        help='the input is SGLF records from macos-native/sgl-capture: check each record, '
                             'then check the access units inside them like an Annex-B stream')
    parser.add_argument('--allow-adjacent-idr', action='store_true',
                        help='accept two IDR access units in a row (refused by default)')
    parser.add_argument('--expect-ids', metavar='PATH',
                        help='require exact decoded synthetic identities from a JSON array of uint32 values '
                             'in expected emitted-picture order (one per FRAMES)')
    args = parser.parse_args()
    if args.expect_ids is not None:
        try:
            args.expect_ids = read_expected_ids(args.expect_ids, args.frames)
        except ValueError as exc:
            parser.error(str(exc))
        if not re.fullmatch(r'[1-9][0-9]*x[1-9][0-9]*', args.size):
            parser.error('--size needs positive dimensions in WxH form')
    if not args.sglf and args.expect_ids is None:
        validate_stream(args, args.stream)
        return
    if args.sglf:
        records = read_sglf(Path(args.stream).read_bytes())
        check_sglf(records, args.allow_adjacent_idr)
        require(len(records) == args.frames, f'{len(records)} SGLF records, expected {args.frames}')
        report_sglf_times(records)
        data = b''.join(au for _, _, _, au in records)
    else:
        # All three passes must inspect the same captured bytes.
        data = Path(args.stream).read_bytes()
    with tempfile.TemporaryDirectory() as folder:
        stream = Path(folder) / 'access-units.h264'
        stream.write_bytes(data)
        validate_stream(args, stream)


def validate_stream(args, stream):
    validate_annexb(stream)
    check = validate_trace if args.rewritten else validate_trace_default
    with subprocess.Popen([args.ffmpeg, '-nostdin', '-v', 'info', '-xerror', '-i', str(stream),
                           '-map', '0:v:0', '-c:v', 'copy', '-bsf:v', 'trace_headers', '-f', 'null', '-'],
                          stderr=subprocess.PIPE, stdout=subprocess.DEVNULL, text=True) as proc:
        check(proc.stderr, args.frames, args.allow_adjacent_idr)
        require(proc.wait() == 0, 'FFmpeg header parsing failed')
    try:
        decoded = subprocess.check_output(
            [args.ffmpeg, '-nostdin', '-v', 'error', '-xerror', '-c:v', 'h264', '-i', str(stream),
             '-map', '0:v:0', '-f', 'framehash', '-'], text=True)
    except subprocess.CalledProcessError as exc:
        if exc.returncode < 0:
            raise SystemExit(f'FFmpeg was stopped by signal {-exc.returncode} during the software decode') from None
        raise SystemExit(f'software decoder rejected the stream (FFmpeg exit status {exc.returncode}; '
                         'its messages are above)') from None
    require(f'#dimensions 0: {args.size}' in decoded, 'unexpected decoded dimensions')
    pictures = [line for line in decoded.splitlines() if line and not line.startswith('#')]
    require(len(pictures) == args.frames, 'software decoder frame count mismatch')
    result = dict(decoded=len(pictures), distinct=len({line.rsplit(',', 1)[-1] for line in pictures}))
    expected_ids = getattr(args, 'expect_ids', None)
    if expected_ids is not None:
        require(len(expected_ids) == args.frames and args.frames > 0, 'invalid expected identity count')
        width, height = map(int, args.size.split('x'))
        require(width >= 1280 and height >= 48, 'decoded dimensions are too small for the 1280x48 marker extent')
        check_markers(decode_markers(args.ffmpeg, stream), expected_ids)
        result['verified_identities'] = len(expected_ids)
    print(json.dumps(result))


if __name__ == '__main__':
    main()
