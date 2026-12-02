"""安装/卸载测试的环境守卫：保护「宿主实例」不被测试连带打死。

本机事实（2026-11-09）：
1. 安装包 `bin\\killall.cmd` 会按端口杀掉监听进程，默认端口 `8787 8001 8799`。
   而开发实例（C:\\reagent，跑在 8787）就是**当前 agent 的宿主**，
   杀它 = 杀 agent 自己（agent 进程是宿主的子进程，taskkill /T 连带）。
2. 安装器会 `WriteRegExpandStr HKCU "Environment" "REAGENT_WEB_DATA_DIR" "<DATADIR>"`，
   卸载器会 `DeleteRegValue` 同一个值。测试跑完会**改掉/删掉真实数据目录指向**，
   宿主下次重启就换到空目录 —— 看起来又像"数据全没了"。

用法：

    from _envguard import guarded_install_env, snapshot_env, restore_env

    snap = snapshot_env()                     # 进测试前
    try:
        env = guarded_install_env('8769')     # REAGENT_KILL_PORTS 只留测试端口
        subprocess.run([EXE, '/S', ...], env=env)
    finally:
        restore_env(snap)                     # 出测试后无条件还原

`guarded_install_env` 还会把快照落盘到固定文件，万一测试进程被杀死，
可以手动 `python -c "from _envguard import restore_env, load_snapshot; restore_env(load_snapshot())"` 还原。
"""
import json
import os
import subprocess
import sys

KEY = r'HKCU\Environment'
NAME = 'REAGENT_WEB_DATA_DIR'
SNAPSHOT = r'D:\Backup-reagent-20261109\env-snapshot.json'


def _query():
    r = subprocess.run(['reg', 'query', KEY, '/v', NAME],
                       capture_output=True, text=True, encoding='utf-8', errors='replace')
    if r.returncode != 0:
        return None
    for line in (r.stdout or '').splitlines():
        parts = line.split()
        if len(parts) >= 3 and parts[0].upper() == NAME:
            return ' '.join(parts[2:])
    return None


def snapshot_env():
    value = _query()
    snap = {'key': KEY, 'name': NAME, 'value': value, 'when': __import__('time').strftime('%Y-%m-%dT%H:%M:%S')}
    os.makedirs(os.path.dirname(SNAPSHOT), exist_ok=True)
    with open(SNAPSHOT, 'w', encoding='utf-8') as fh:
        json.dump(snap, fh, ensure_ascii=False, indent=2)
    return snap


def load_snapshot():
    with open(SNAPSHOT, encoding='utf-8') as fh:
        return json.load(fh)


def restore_env(snap=None):
    snap = snap or load_snapshot()
    value = snap.get('value')
    if value:
        r = subprocess.run(['reg', 'add', KEY, '/v', NAME, '/t', 'REG_EXPAND_SZ',
                            '/d', value, '/f'], capture_output=True, text=True)
    else:
        r = subprocess.run(['reg', 'delete', KEY, '/v', NAME, '/f'],
                           capture_output=True, text=True)
    now = _query()
    ok = (now == value) if value else (now is None)
    print(f'[envguard] 还原 {NAME} -> {value!r} {"OK" if ok else "失败，当前=" + repr(now)}',
          file=sys.stderr)
    return ok


def guarded_install_env(ports='8769'):
    """返回给安装器用的 env：killall 只处理测试端口，绝不碰宿主的 8787。"""
    live = _query()
    if live:
        print(f'[envguard] 宿主数据目录（测试结束后会还原）：{live}', file=sys.stderr)
    print(f'[envguard] REAGENT_KILL_PORTS={ports}（安装/卸载只会杀这些端口的进程）',
          file=sys.stderr)
    env = dict(os.environ)
    env['REAGENT_KILL_PORTS'] = ports
    return env
