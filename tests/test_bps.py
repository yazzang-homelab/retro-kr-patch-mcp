#!/usr/bin/env python3
"""BPS 생성·적용이 공식 규격(beat/Flips/RomPatcher.js와 같은 형식)을 따르는지 검증한다.

결함(2026-11-30 실측): `_create_bps`/`_apply_bps`가 규격과 다른 자체 형식이었다.
  - 가변 길이 정수를 LEB128(계속 비트 0x80)로 썼다. 규격은 마지막 바이트에 0x80을
    세우고 바이트마다 1을 빼는 바이어스 인코딩이다.
  - 명령을 '액션 바이트 + 길이'로 따로 썼다. 규격은 `((length-1) << 2) | action` 한 개다.
  - 액션 1을 XOR SourceCopy로 썼다. 규격의 1은 TargetRead, 2·3은 상대 오프셋 복사다.
  - 패치 CRC를 원본·대상 CRC를 붙이기 전에 계산했다. 규격은 마지막 4바이트를 뺀 전체다.
그 결과 build_patch(format=bps)가 만든 파일은 표준 적용기로 적용되지 않았고, 표준 BPS를
apply_patch에 넣으면 1,130,583 B여야 할 결과가 24,852 B로 나왔다(ALttP 3DS ko.bps).

고정 벡터 EXTERNAL은 이 저장소 밖의 독립 생성기(zelda-alttp-3ds
`tools/languages/make_pack_bps.py`의 `make`)가 만든 바이트다.

실행: /opt/retro-kr-patch-venv/bin/python tests/test_bps.py
"""
import os
import sys
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import tools_server as ts  # noqa: E402

FAIL = []


def case(name, ok):
    print(('  ok   ' if ok else '  FAIL ') + name)
    if not ok:
        FAIL.append(name)


def raises(fn, *a):
    try:
        fn(*a)
    except ValueError:
        return True
    return False


SOURCE = b'ABCDEFGH' * 4
EXTERNAL = bytes.fromhex(
    '42505331a0ad80fcb168656c6c6f5a434e50050000009137b55952d4b7b058812ae2')
EXTERNAL_TARGET = SOURCE + b'helloZCNP\x05\x00\x00\x00'

print('외부 생성기가 만든 BPS를 적용한다')
case('외부 BPS 적용 결과가 대상과 바이트 일치',
     ts._apply_bps(SOURCE, EXTERNAL) == EXTERNAL_TARGET)
case('원본이 다르면 원본 CRC 불일치로 거부',
     raises(ts._apply_bps, b'X' + SOURCE[1:], EXTERNAL))
broken = bytearray(EXTERNAL)
broken[12] ^= 0xFF
case('패치 본문이 깨지면 거부', raises(ts._apply_bps, SOURCE, bytes(broken)))

print('생성한 BPS가 규격 형식이고 왕복한다')
rng = __import__('random').Random(7)
base = bytes(rng.randrange(256) for _ in range(5000))
grow = bytearray(base)
grow[100:110] = b'0123456789'
grow[4000] ^= 1
grow += b'tail-bytes'
shrink = bytearray(base[:3000])
shrink[0] ^= 0x55
pairs = {
    '같은 크기 일부 변경': (base, bytes(grow[:5000])),
    '대상이 더 김': (base, bytes(grow)),
    '대상이 더 짧음': (base, bytes(shrink)),
    '변경 없음': (base, base),
    '원본 비어 있음': (b'', b'new content'),
    '대상 비어 있음': (base, b''),
}
for name, (src, dst) in pairs.items():
    p = ts._create_bps(src, dst)
    crc_ok = (p[:4] == b'BPS1'
              and int.from_bytes(p[-4:], 'little') == zlib.crc32(p[:-4])
              and int.from_bytes(p[-12:-8], 'little') == zlib.crc32(src)
              and int.from_bytes(p[-8:-4], 'little') == zlib.crc32(dst))
    case(f'{name}: 꼬리 CRC 세 개가 규격 위치에 있다', crc_ok)
    case(f'{name}: 적용 결과가 대상과 같다', ts._apply_bps(src, p) == dst)

print('가변 길이 정수가 규격 인코딩이다')
for n in (0, 1, 127, 128, 129, 16511, 16512, 1130583, 2 ** 40):
    enc = ts._bps_encode_num(n)
    dec, end = ts._bps_decode_num(enc, 0)
    case(f'{n} 왕복, 마지막 바이트만 0x80',
         dec == n and end == len(enc) and enc[-1] & 0x80
         and all(not b & 0x80 for b in enc[:-1]))
case('128은 규격대로 00 80으로 쓴다', ts._bps_encode_num(128) == b'\x00\x80')

if FAIL:
    print()
    for f in FAIL:
        print('  FAILED:', f)
sys.exit(1 if FAIL else 0)
