"""把事故前旧库（C:\\reagent\\data\\web.db）里的模型配置补回真实库。

只补 model 表：按 (model, base_url) 去重，已存在的不动；保留真实库现有默认模型。
必须在服务停机时执行（产品用 sql.js，运行中改磁盘库会被下一次刷盘覆盖）。
"""
import sqlite3

SRC = r'C:\reagent\data\web.db'
DST = r'D:\ReagentData66\web.db'

# 目标库多出来的列及其默认值（旧库没有）
EXTRA = {'platform_id': None, 'platform_model_id': None, 'platform_order': 0,
         'enabled': 1, 'parameter_override': 0}


def main():
    src = sqlite3.connect(f'file:{SRC}?mode=ro', uri=True)
    src.row_factory = sqlite3.Row
    dst = sqlite3.connect(DST)
    try:
        dst_cols = [r[1] for r in dst.execute('PRAGMA table_info(model)')]
        existing = {(r[0], r[1]) for r in dst.execute('select model, base_url from model')}
        existing_ids = {r[0] for r in dst.execute('select id from model')}
        added = skipped = 0
        for row in src.execute('select * from model'):
            d = dict(row)
            if d['id'] in existing_ids or (d['model'], d['base_url']) in existing:
                print(f"跳过（已存在）：{d['name']}")
                skipped += 1
                continue
            rec = {k: d[k] for k in dst_cols if k in d}
            for k, v in EXTRA.items():
                rec.setdefault(k, v)
            rec['is_default'] = 0          # 保持真实库现有默认模型不变
            cols = ', '.join(rec)
            marks = ', '.join('?' * len(rec))
            dst.execute(f'insert into model ({cols}) values ({marks})', list(rec.values()))
            print(f"补回模型：{d['name']}  ({d['model']} @ {d['base_url']})")
            added += 1
        dst.commit()
        print(f'model 表：新增 {added} 行，跳过 {skipped} 行，现有 '
              f"{dst.execute('select count(*) from model').fetchone()[0]} 行")
    finally:
        dst.close()
        src.close()


if __name__ == '__main__':
    main()
