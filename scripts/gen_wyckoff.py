#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从 pushData.json 提取每日「威科夫 v5 扫描」与「模拟盘复盘」推送，生成工作台 wyckoff 分类文件。"""
import json, os

BASE = '/home/sandbox/.openclaw/workspace/简报工作台'
PUSH = '/home/sandbox/.openclaw/pushData.json'
OUT = os.path.join(BASE, 'data', 'wyckoff')

TITLES = {'威科夫v5每日扫描': 'scan', '模拟盘每日复盘与计划': 'paper'}


def main():
    if not os.path.exists(PUSH):
        print('pushData.json 不存在')
        return 1
    d = json.load(open(PUSH, encoding='utf-8'))
    days = {}
    for e in d:
        t = e.get('cronTitle')
        if t not in TITLES:
            continue
        tm = str(e.get('time', ''))
        if len(tm) < 8 or not tm[:8].isdigit():
            continue
        dt = tm[:4] + '-' + tm[4:6] + '-' + tm[6:8]
        # 同一天同一类取最新一条（pushData 按时间追加，后者覆盖前者）
        days.setdefault(dt, {})[TITLES[t]] = (e.get('dataDetail') or '').strip()
    os.makedirs(OUT, exist_ok=True)
    n = 0
    for dt, parts in sorted(days.items()):
        lines = ['# 威科夫 v5 · %s' % dt, '']
        if parts.get('scan'):
            lines += ['## 威科夫 v5 扫描', '', parts['scan'], '']
        if parts.get('paper'):
            lines += ['## 模拟盘复盘', '', parts['paper'], '']
        with open(os.path.join(OUT, dt + '.md'), 'w', encoding='utf-8') as f:
            f.write('\n'.join(lines).strip() + '\n')
        n += 1
    print('已生成 %d 天威科夫/模拟盘报告' % n)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
