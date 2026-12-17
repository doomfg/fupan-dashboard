#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
高分红科技股估值监控（瑞芯微模板）
流程：拉行情 + 拉扣非利润 → 推 2026E → 按合理 PE/PB 区间算三档点位 → 按距买点排序 → 写 data/watchlist/<日期>.md
用法：python3 watchlist_screen.py [--date YYYY-MM-DD] [--print]
配置中的 pe_low/pe_high 为人工维护的合理估值区间，季度复核。
"""
import json, sys, os, gzip, urllib.request, datetime
from concurrent.futures import ThreadPoolExecutor

BASE = '/home/sandbox/.openclaw/workspace/简报工作台'
OUT_DIR = os.path.join(BASE, 'data', 'watchlist')

# code, name, 类型, pe_low, pe_high, normal_profit(亿, 可选, 周期股用正常化利润), note
STOCKS = [
    ('300866', '安克创新', '成长', 20, 25, None, '2026E按Q4持平修正(31.5亿)，现价中枢偏上'),
    ('002415', '海康威视', '周期成长', 15, 18, None, '蓝筹，股息率支撑'),
    ('688188', '柏楚电子', '成长', 28, 35, None, '高毛利；现价处5年PE 3%分位'),
    ('300628', '亿联网络', '成熟', 16, 20, None, '2026E按Q3增速+6%修正(27.8亿)'),
    ('300033', '同花顺', '成熟', 23, 30, None, '2026E按Q4+50%修正(48.3亿)；利润含牛市成分'),
    ('600563', '法拉电子', '成熟', 18, 22, None, '增速 5%，等深度回调'),
    ('002138', '顺络电子', '成长', 22, 26, None, '2026E按Q3+27%上修(10.9亿)'),
    ('300458', '全志科技', '成长', 35, 45, None, '2026E按Q4持平修正(7.8亿)，买入位已上移'),
    ('603893', '瑞芯微', '成长', 40, 50, None, '现价处5年PE 9%分位，等 40x 深度回调'),
    ('688008', '澜起科技', '成长', 40, 48, None, '2026E按Q3+167%上修(34亿)；现价5年PE 2%分位'),
    ('600183', '生益科技', '周期成长', 15, 18, 65.0, '2026 利润含周期成分，按正常化 65 亿'),
    ('300327', '中颖电子', 'PB', 2.0, 2.8, None, '业绩未反转，PB 体系，不建议'),
]

# 人工修正：2026E 扣非（亿），用于年化明显偏乐观的标的（如 Q4 占比高但 Q3 增速放缓）
EST_OVERRIDE = {
    '300866': 31.5,   # 安克：Q4 环比持平修正（原年化 33.49 偏乐观）
    '300458': 7.8,    # 全志：2025Q4 亏损(-0.15亿)致年化失真，改 Q4 持平 Q3(1.65)
    '300628': 27.8,   # 亿联：Q3 单季增速仅+5.7%，原年化 28.57 偏乐观
    '300033': 48.3,   # 同花顺：Q4 占全年 61.6%，原年化需 Q4+71% 不可靠，改 Q4+50%
    '002138': 10.9,   # 顺络：Q3 单季+27% 加速，原年化 10.39 偏保守
    '688008': 34.0,   # 澜起：Q3 单季+167%，原年化 32.07 偏保守
    '300327': 1.1,    # 中颖：2025Q4 亏损致年化失真，改 Q4 持平 Q3
}

H = {'User-Agent': 'Mozilla/5.0', 'Referer': 'https://data.eastmoney.com/'}

def fetch(url):
    for _ in range(2):
        try:
            r = urllib.request.urlopen(urllib.request.Request(url, headers=H), timeout=20)
            b = r.read()
            if r.headers.get('Content-Encoding') == 'gzip':
                b = gzip.decompress(b)
            return b.decode('utf-8-sig', 'ignore')
        except Exception:
            pass
    return None

def quotes(codes):
    q = ','.join(('sh' if c.startswith(('6', '9')) else 'sz') + c for c in codes)
    t = fetch('http://qt.gtimg.cn/q=' + q) or ''
    out = {}
    for line in t.strip().split(';'):
        if '=' not in line:
            continue
        v = line.split('=')[1].strip('"').split('~')
        if len(v) < 50:
            continue
        try:
            out[v[2]] = dict(name=v[1], price=float(v[3]), pe=float(v[39] or 0),
                             pb=float(v[46] or 0), mcap=float(v[45] or 0))
        except Exception:
            pass
    return out

def deduct(code):
    u = ('https://datacenter-web.eastmoney.com/api/data/v1/get?reportName=RPT_DMSK_FN_INCOME'
         '&columns=ALL&filter=(SECURITY_CODE%%3D%%22%s%%22)&pageSize=40&pageNumber=1'
         '&sortColumns=REPORT_DATE&sortTypes=-1' % code)
    t = fetch(u)
    res = {}
    if not t:
        return res
    try:
        d = json.loads(t)
        for x in d['result']['data']:
            rd = (x.get('REPORT_DATE') or '')[:10]
            if rd in ('2025-09-30', '2025-12-31', '2026-09-30'):
                res[rd] = (x.get('DEDUCT_PARENT_NETPROFIT') or 0) / 1e8
    except Exception:
        pass
    return res

def est_2026(d):
    q3_25, fy25, q3_26 = d.get('2025-09-30'), d.get('2025-12-31'), d.get('2026-09-30')
    if q3_25 and fy25 and q3_26:
        return q3_26 * fy25 / q3_25
    return None

def main():
    args = sys.argv[1:]
    dt = datetime.date.today().isoformat()
    if '--date' in args:
        dt = args[args.index('--date') + 1]
    codes = [s[0] for s in STOCKS]
    q = quotes(codes)
    with ThreadPoolExecutor(max_workers=6) as ex:
        dfs = list(ex.map(deduct, codes))
    rows = []
    for s, d in zip(STOCKS, dfs):
        code, name, typ, lo, hi, normal, note = s
        qq = q.get(code)
        if not qq or qq['price'] <= 0:
            continue
        price, mcap, pb = qq['price'], qq['mcap'], qq['pb']
        shares = mcap / price if price else 0
        e = EST_OVERRIDE.get(code) or est_2026(d)
        if typ == 'PB':
            bv = mcap / pb if pb else 0
            buy = lo * bv / shares if shares else 0
            watch = hi * bv / shares if shares else 0
            pe_show = '-'
        else:
            base = normal if normal else e
            if not base or base <= 0 or not shares:
                continue
            buy = base * lo / shares
            watch = base * hi / shares
            pe_show = '%.0f' % (mcap / e) if e else '-'
        heavy = buy * 0.88
        dist = (price / buy - 1) * 100 if buy else 999
        rows.append(dict(code=code, name=name, typ=typ, price=price, buy=buy, watch=watch,
                         heavy=heavy, dist=dist, pe=pe_show, pe_range='%s-%sx' % (lo, hi), note=note))
    rows.sort(key=lambda x: x['dist'])
    lines = []
    lines.append('# 高分红科技股估值监控 · 优先级排序（%s）' % dt)
    lines.append('')
    lines.append('> 瑞芯微模板：持续盈利 + 愿意分红 + 低融资 + 仍在成长。点位为估值锚，非价格预测；需配合基本面验证。')
    lines.append('')
    lines.append('| 优先级 | 公司 | 现价 | 买入位 | 距买点 | 重仓位 | 合理PE | 2026E PE | 说明 |')
    lines.append('|---|---|---|---|---|---|---|---|---|')
    for i, r in enumerate(rows, 1):
        lines.append('| %d | %s | %.2f | **%.2f** | %+.1f%% | %.2f | %s | %s | %s |' % (
            i, r['name'], r['price'], r['buy'], r['dist'], r['heavy'], r['pe_range'], r['pe'], r['note']))
    lines.append('')
    lines.append('*数据源：腾讯行情 / 东方财富。技术参考，不构成投资建议。*')
    md = '\n'.join(lines)
    if '--print' in args:
        print(md)
        return
    os.makedirs(OUT_DIR, exist_ok=True)
    p = os.path.join(OUT_DIR, dt + '.md')
    with open(p, 'w', encoding='utf-8') as f:
        f.write(md)
    print('written', p)
    print(md)

if __name__ == '__main__':
    main()
