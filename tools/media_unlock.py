#!/usr/bin/env python3
"""SSPanel reporter wrapper. SPDX-License-Identifier: AGPL-3.0-only."""
import argparse
import base64
import concurrent.futures
import fcntl
import getpass
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from urllib.parse import urlencode, urlsplit

SERVICES = ('YouTube Netflix DisneyPlus BilibiliHKMCTW BilibiliTW MyTVSuper BBC Abema '
            'DiscoveryPlus ParamountPlus BahamutAnime OpenAI Gemini Claude').split()


def panel_url(value):
    p = urlsplit(value.strip())
    if p.scheme != 'https' or not p.hostname or p.username or p.password or p.query or p.fragment:
        raise ValueError('面板地址必须为 HTTPS，且不包含凭据、查询参数或片段')
    return value.strip().rstrip('/')


def configure(path):
    data = {'panel': panel_url(input('面板 HTTPS 地址: ')),
            'key': getpass.getpass('MU key（不回显）: ').strip(),
            'node_id': int(input('节点 ID: '))}
    if not data['key'] or data['node_id'] < 1:
        raise ValueError('MU key 和节点 ID 无效')
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix='.media-config-', dir=path.parent)
    try:
        with os.fdopen(fd, 'w') as out:
            json.dump(data, out)
        os.chmod(name, 0o600)
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)
    print('配置已保存（权限 0600）。')


def detect(script, service, family, directory):
    work = directory / service
    work.mkdir()
    try:
        run = subprocess.run(['bash', str(script), '--worker', service, str(family),
                              str(script.parent / 'docs/media-unlock/cookies')],
                             cwd=work, capture_output=True, timeout=180)
        if (work / 'request-failed').exists() or run.returncode:
            return service, 'Failed (Network / HTTP / challenge)'
        output = re.sub(r'\x1b\[[0-9;]*[A-Za-z]', '', run.stdout.decode('utf-8', 'replace'))
        lines = [x.strip() for x in output.replace('\r', '').splitlines() if ':' in x]
        value = lines[-1].split(':', 1)[1].strip() if lines else ''
        if not value or len(value) > 200:
            value = 'Unknown (Unrecognized result)'
        return service, value
    except subprocess.TimeoutExpired:
        return service, 'Failed (Timeout)'


def upload(config, results, directory):
    url = panel_url(config['panel']) + '/mod_mu/media/saveReport?' + urlencode(
        {'key': config['key'], 'node_id': int(config['node_id'])})
    # Feed URL via stdin, keeping the key out of command-line arguments and logs.
    curl_url = json.dumps(url)
    payload = directory / 'content'
    payload.write_bytes(base64.b64encode(json.dumps(results, ensure_ascii=False).encode()))
    body = directory / 'response'
    run = subprocess.run(['curl', '-q', '--config', '-', '--silent', '--show-error',
                          '--connect-timeout', '5', '--max-time', '30', '--proto', '=https',
                          '--max-filesize', '65536', '--output', str(body),
                          '--write-out', '%{http_code}', '--data-urlencode', 'content@' + str(payload)],
                         input=('url = ' + curl_url + '\n').encode(), capture_output=True, timeout=40)
    if run.returncode or run.stdout.decode().strip() != '200' or not body.exists() or body.read_bytes().strip() != b'ok':
        raise RuntimeError('上报失败：检查面板 WebAPI、MU key、节点 ID 和请求来源白名单；未自动重试')
    print('面板上报成功。')


def main():
    script = Path(sys.argv[1]).resolve()
    parser = argparse.ArgumentParser(description='节点流媒体地区可用性检测及 SSPanel 上报')
    parser.add_argument('--configure', action='store_true')
    parser.add_argument('--config', type=Path, default=Path.home() / '.sspanel-media.json')
    parser.add_argument('-M', '--family', type=int, choices=[4, 6], default=4)
    parser.add_argument('-S', action='store_true', help='兼容静默运行参数；默认无交互')
    parser.add_argument('--no-upload', action='store_true')
    parser.add_argument('--services', nargs='+', choices=SERVICES, default=SERVICES)
    args = parser.parse_args(sys.argv[2:])
    os.umask(0o077)
    if args.configure:
        configure(args.config.expanduser())
        return
    for tool in ['bash', 'curl', 'grep', 'sed', 'awk', 'md5sum']:
        if not shutil.which(tool):
            raise RuntimeError('缺少依赖：' + tool + '（请手动安装，不会自动修改系统）')
    if subprocess.run(['grep', '-P', 'x'], input=b'x', capture_output=True).returncode:
        raise RuntimeError('需要支持 -P 的 GNU grep（目标为 Linux 节点）')
    config = None
    if not args.no_upload:
        path = args.config.expanduser()
        if path.stat().st_mode & 0o077:
            raise RuntimeError('配置文件权限过宽，请执行 chmod 600 配置文件')
        config = json.loads(path.read_text())
        panel_url(config['panel'])
        if not isinstance(config['key'], str) or not config['key'] or int(config['node_id']) < 1:
            raise ValueError('配置无效')
    # A lock next to the script avoids overlap even when cron runs frequently.
    with open(os.environ.get('SSPANEL_MEDIA_LOCK', str(script.parent / '.media_unlock.lock')), 'a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError('上一次检测尚未完成，本次跳过')
        with tempfile.TemporaryDirectory(prefix='sspanel-media-') as temporary:
            directory = Path(temporary)
            with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
                futures = [pool.submit(detect, script, s, args.family, directory) for s in dict.fromkeys(args.services)]
                results = dict(f.result() for f in futures)
            results['TikTok'] = '未检测（当前检测器未提供）'
            print(json.dumps(results, ensure_ascii=False, indent=2))
            if config:
                upload(config, results, directory)


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, KeyError, RuntimeError, subprocess.TimeoutExpired) as error:
        # Do not echo config contents, response bodies or credential-bearing URLs.
        if isinstance(error, RuntimeError):
            print(str(error), file=sys.stderr)
        else:
            print('运行失败：请检查依赖、配置格式和文件权限。', file=sys.stderr)
        sys.exit(1)
