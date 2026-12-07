#!/usr/bin/env python3
"""spec.tsv 를 끼워 넣은 브라우저 실행용 코드를 출력한다.  사용: python3 scripts/ten/make_js.py kb|listings"""
import os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
name = sys.argv[1] if len(sys.argv) > 1 else ''
if name not in ('kb', 'listings'):
    sys.exit(__doc__)
spec = open(os.path.join(HERE, 'spec.tsv'), encoding='utf-8').read().replace('\\', '\\\\').replace('`', '\\`').replace('${', '\\${')
js = open(os.path.join(HERE, name + '.js'), encoding='utf-8').read().replace('__SPEC__', spec)
sys.stdout.write(js)
