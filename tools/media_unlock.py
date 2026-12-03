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

from html.parser import HTMLParser
from urllib.parse import urlencode, urlsplit

VERSION = "2026.12.03.4"


class Text(HTMLParser):
    def __init__(self):
        super().__init__(); self.hidden = 0; self.parts = []
    def handle_starttag(self, tag, attrs):
        if tag in ('script', 'style', 'head'): self.hidden += 1
    def handle_endtag(self, tag):
        if tag in ('script', 'style', 'head'): self.hidden = max(0, self.hidden - 1)
    def handle_data(self, data):
        if not self.hidden: self.parts.append(data)


def visible(body):
    p = Text(); p.feed(body); return ' '.join(p.parts)


def obj(r):
    try:
        data = json.loads(r['body'])
        return data if isinstance(data, dict) else {}
    except (ValueError, TypeError): return {}


def at(data, *keys):
    for key in keys:
        if not isinstance(data, dict): return None
        data = data.get(key)
    return data


def region(value):
    return ' (Region: %s)' % value.upper() if isinstance(value, str) and re.fullmatch('[A-Za-z]{2}', value) else ''


def collect(work):
    records = []
    for p in sorted(Path(work).glob('request-*.json')):
        data = json.loads(p.read_text())
        data['body'] = Path(work, data.pop('body_file')).read_text(errors='replace')
        records.append(data)
    return records


def request(args):
    cleaned = []; output = None; writeout = None; i = 0
    while i < len(args):
        arg = args[i]
        if arg in ('-o', '--output', '-w', '--write-out'):
            if i + 1 >= len(args): return 2
            if arg in ('-o', '--output'): output = args[i + 1]
            else: writeout = args[i + 1]
            i += 2; continue
        if arg in ('--fail', '--fail-with-body'):
            i += 1; continue
        if re.fullmatch('-[fsSL]+', arg):
            arg = arg.replace('f', '')
            if arg == '-': i += 1; continue
        cleaned.append(arg); i += 1
    stem = 'request-%03d' % len(list(Path('.').glob('request-*.json')))
    bodyfile = stem + '.body'; family = os.environ.get('FAMILY', '4')
    if family not in ('4', '6'): return 2
    command = ['curl', '-q', '--connect-timeout', '5', '--max-time', '15', '--max-filesize', '4194304',
               '--proto', '=https', '--proto-redir', '=https', '-' + family] + cleaned + [
               '--output', bodyfile, '--write-out', '%{http_code}\n%{url_effective}']
    try:
        p = subprocess.run(command, capture_output=True, timeout=20)
        status, _, effective = p.stdout.decode(errors='replace').partition('\n')
        status = int(status) if re.fullmatch('[0-9]{3}', status) else 0
        code = p.returncode
    except subprocess.TimeoutExpired: status, effective, code = 0, '', 28
    body = Path(bodyfile).read_bytes() if Path(bodyfile).exists() else b''
    if not Path(bodyfile).exists(): Path(bodyfile).write_bytes(b'')
    Path(stem + '.json').write_text(json.dumps({'status': status, 'url': effective.strip(), 'curl_code': code, 'body_file': bodyfile}))
    if output:
        if output != '/dev/null': Path(output).write_bytes(body)
    else: sys.stdout.buffer.write(body)
    if writeout:
        sys.stdout.buffer.write(writeout.replace('%{http_code}', '%03d' % status).replace('%{url_effective}', effective.strip()).replace('\\n', '\n').replace('\\r', '\r').replace('\\t', '\t').encode())
    return code


def challenge(r):
    u = urlsplit(r.get('url', ''))
    return (u.hostname == 'sorry.google.com' or u.path.startswith('/sorry/') or bool(re.search(
        r'_cf_chl_opt|<title>\s*(Just a moment|Access Denied)|id=[\"\']challenge-(?:running|stage)|verify you are human|unusual traffic from your computer network', r['body'], re.I)))


def failed(records):
    for r in records:
        code, status = r.get('curl_code', 0), r.get('status', 0)
        if code:
            reason = {6: 'DNS resolution', 7: 'Connection', 28: 'Timeout', 35: 'TLS handshake', 60: 'TLS certificate', 63: 'Response too large'}.get(code, 'Network error')
            return 'Failed (%s; curl=%s)' % (reason, code)
        if status == 429: return 'Failed (HTTP 429; rate limited)'
        if challenge(r): return 'Failed (Challenge / access verification)'
        if status in (401, 403): return 'Failed (HTTP %s; authentication or access denied)' % status
        if not 200 <= status < 300: return 'Failed (HTTP %s)' % status
    return ''


def blocked(r):
    if r.get('curl_code') or challenge(r) or r.get('status') not in (200, 400, 403, 451): return False
    data = obj(r); code = at(data, 'error', 'code') or data.get('code')
    codes = [code] + [e.get('code') for e in data.get('errors', []) if isinstance(e, dict)] if isinstance(data.get('errors', []), list) else [code]
    if any(c in ('unsupported_country', 'unsupported_country_region_territory', 'region_not_supported', 'forbidden-location', 'GEO_BLOCKED', 'geolocation') for c in codes): return True
    return bool(re.search(r"(?:not available|not supported|isn't available|isn.t currently supported|not yet available) in your (?:country|region)|所在(?:地区|地區|区域|區域).{0,15}(?:无法|無法|不支持)", visible(r['body']), re.I))


DOMAINS = {'YouTube': ('youtube.com',), 'Netflix': ('netflix.com',), 'DisneyPlus': ('bamgrid.com', 'disneyplus.com'),
    'BilibiliHKMCTW': ('bilibili.com',), 'BilibiliTW': ('bilibili.com',), 'MyTVSuper': ('mytvsuper.com',),
    'BBC': ('bbc.co.uk',), 'Abema': ('abema.io',), 'DiscoveryPlus': ('disco-api.com', 'discoveryplus.com'),
    'ParamountPlus': ('paramountplus.com',), 'BahamutAnime': ('gamer.com.tw',), 'OpenAI': ('chatgpt.com',),
    'Gemini': ('gemini.google.com',), 'Claude': ('claude.ai', 'claude.com', 'anthropic.com')}


def classify_base(service, records, legacy=''):
    if not records:
        return 'Unknown (Detector does not support IPv6)' if 'IPv6 Is Not Currently Supported' in legacy else 'Failed (No HTTP evidence)'
    if any(r.get('curl_code') for r in records):
        return failed(records)
    def own(r):
        host = (urlsplit(r.get('url', '')).hostname or '').lower()
        return any(host == d or host.endswith('.' + d) for d in DOMAINS[service])
    relevant = [r for r in records if own(r)]
    if service == 'Claude':
        for r in relevant:
            if not r.get('curl_code') and r.get('status') in (200, 403) and not challenge(r) and urlsplit(r['url']).path.rstrip('/') == '/app-unavailable-in-region':
                return 'No (Explicit unavailable-region redirect)'
    if service not in ('Netflix', 'BilibiliHKMCTW', 'BilibiliTW') and any(blocked(r) for r in relevant):
        return 'No (Explicit country / region restriction)'
    if service == 'Netflix' and relevant and len(relevant) == len(records) and all(blocked(r) for r in relevant):
        return 'No (Explicit title region restrictions)'
    for r in relevant:
        if r.get('curl_code') or challenge(r) or r.get('status') not in (200, 400, 403, 451):
            continue
        d = obj(r)
        if service == 'BBC' and (d.get('result') == 'geolocation' or at(d, 'error', 'id') == 'geolocation'):
            return 'No (BBC geolocation restriction)'
        if service in ('BilibiliHKMCTW', 'BilibiliTW') and d.get('code') == -10403 and re.search('地区|地區|区域|區域|region|country', str(d.get('message', '')), re.I):
            return 'No (Episode region restriction)'
    error = failed(records)
    if error: return error
    if len(relevant) != len(records):
        return 'Unknown (Consent / unexpected redirect; service not verified)'
    last = records[-1]; data = obj(last); body = last['body']
    if service == 'OpenAI':
        title = re.search(r'<title[^>]*>\s*ChatGPT(?:\s*[-|].*?)?\s*</title>', body, re.I)
        app = '__reactRouterContext' in body or 'https://chatgpt.com/auth/login' in body
        if title and app and not data and re.match(r'\s*(?:<!doctype html[^>]*>\s*)?<html\b', body, re.I):
            return 'Yes (ChatGPT web entry only; login and chat not verified)'
        return 'Unknown (ChatGPT entry not verified; generic page / error)'
    if service == 'Claude':
        return 'Unknown (Web entry reachable; sign-in and chat not verified)'
    if service == 'Gemini':
        # Internal numeric experiment flags are not a stable region contract.
        # Recognize the actual web app, reporting the same scope as ChatGPT.
        title = re.search(r'<title[^>]*>[^<]*Gemini[^<]*</title>', body, re.I)
        bootstrap = 'WIZ_global_data' in body or 'AF_initDataCallback' in body
        shell = re.search(r'<(?:chat-app-orchestrator|bard-app|chat-app)\b', body, re.I)
        bundle = re.search(r'<script\b[^>]*\bsrc=[\"\']https://gemini\.gstatic\.com/[^\"\']*boq-gemini-web-uiserver[^\"\']*[\"\']', body, re.I)
        html = re.match(r'\s*(?:<!doctype html[^>]*>\s*)?<html\b', body, re.I)
        if not data and html and title and bootstrap and shell and bundle:
            return 'Yes (Gemini web entry only; region, login and chat not verified)'
        return 'Unknown (Gemini app entry not recognized; region and account not verified)'
    if service == 'YouTube':
        if re.search('Premium is not available in your country', visible(body), re.I): return 'No (Premium country restriction)'
        match = re.search(r'"INNERTUBE_CONTEXT_GL"\s*:\s*"([A-Z]{2})"', body)
        if match and ('ytcfg.set' in body or '"INNERTUBE_CONTEXT"' in body) and re.search('ad-free', visible(body), re.I): return 'Yes' + region(match[1])
        return 'Unknown (Premium availability not confirmed)'
    if service == 'Netflix':
        available = 0; refused = 0
        for r in records:
            title = urlsplit(r['url']).path.rstrip('/').split('/')[-1]
            if blocked(r): refused += 1
            elif title.isdigit() and re.search(r'<title[^>]*>[^<]*Netflix', r['body'], re.I) and (re.search(r'"(?:videoId|titleId)"\s*:\s*"?' + re.escape(title) + r'\b', r['body']) or
                (re.search(r'"@type"\s*:\s*"(?:Movie|TVSeries)"', r['body']) and title in r['body'])): available += 1
        if refused == len(records): return 'No (Explicit title region restrictions)'
        if len(records) >= 2 and available == len(records): return 'Yes (Test title pages available; playback not verified)'
        return 'Unknown (Title availability / playback not confirmed)'
    if service in ('BilibiliHKMCTW', 'BilibiliTW'):
        code, payload = data.get('code'), data.get('data')
        if type(code) is int and code == 0 and isinstance(payload, dict):
            urls = payload.get('durl')
            videos = at(payload, 'dash', 'video')
            if (isinstance(urls, list) and any(isinstance(v, dict) and isinstance(v.get('url'), str) and v['url'].startswith(('http://', 'https://')) for v in urls)) or (isinstance(videos, list) and any(isinstance(v, dict) and isinstance(v.get('baseUrl'), str) and v['baseUrl'].startswith(('http://', 'https://')) for v in videos)):
                return 'Yes (Test episode API available)'
        if code == -10403 and re.search('地区|地區|区域|區域|region|country', str(data.get('message', '')), re.I): return 'No (Episode region restriction)'
        return 'Unknown (Episode / account response not confirmed)'
    if service in ('MyTVSuper', 'Abema'):
        key, wanted = ('country_code', 'HK') if service == 'MyTVSuper' else ('isoCountryCode', 'JP')
        if data.get('error') or data.get('errors'): return 'Unknown (Service error response)'
        value = data.get(key)
        if not region(value): return 'Unknown (Missing / invalid %s)' % key
        return ('Yes' if value.upper() == wanted else 'No') + region(value) + ' [location only]'
    if service == 'DisneyPlus':
        graphs = [obj(r) for r in records if '/graphql' in urlsplit(r['url']).path]
        if not graphs or graphs[-1].get('errors'): return 'Unknown (Disney session response not confirmed)'
        session = at(graphs[-1], 'extensions', 'sdk', 'session')
        support, code = at(session, 'inSupportedLocation'), at(session, 'location', 'countryCode')
        if type(support) is not bool or not region(code): return 'Unknown (Missing supported-location fields)'
        return ('Yes' if support else 'No') + region(code) + ' [location only]'
    if service == 'BBC':
        if not data:
            match = re.fullmatch(r'[A-Za-z0-9_]+\((\{.*\})\);?', body.strip(), re.S)
            if match:
                try: data = json.loads(match[1])
                except ValueError: pass
        if not isinstance(data, dict): return 'Unknown (Invalid media response)'
        if data.get('result') == 'geolocation' or at(data, 'error', 'id') == 'geolocation': return 'No (BBC geolocation restriction)'
        for media in data.get('media', []) if isinstance(data.get('media'), list) else []:
            for connection in media.get('connection', []) if isinstance(media, dict) and isinstance(media.get('connection'), list) else []:
                href = connection.get('href', '') if isinstance(connection, dict) else ''
                if isinstance(href, str) and href.startswith('https://') and 'vs-hls-push-uk' in (urlsplit(href).hostname or ''): return 'Yes (Test stream URL provided)'
        return 'Unknown (No confirmed media connection)'
    if service == 'DiscoveryPlus':
        attrs = at(data, 'data', 'attributes')
        if not data.get('errors') and isinstance(attrs, dict) and attrs.get('playbackAllowed') is True: return 'Yes' + region(attrs.get('mainTerritoryCode')) + ' [API playback flag only]'
        return 'Unknown (Catalogue / regional API only; playback not confirmed)'
    if service == 'ParamountPlus': return 'Unknown (Landing page / redirect only; playback not confirmed)'
    if service == 'BahamutAnime':
        tokens = [obj(r) for r in records if '/token.php' in urlsplit(r['url']).path]
        if tokens:
            token = tokens[-1]
            if token.get('animeSn') and (token.get('canPlay') is True or isinstance(token.get('token'), str) and token.get('token')):
                match = re.search(r'data-geo="([A-Z]{2})"', body)
                if match: return 'Yes' + region(match[1]) + ' [episode authorization only]'
        return 'Unknown (Episode authorization not confirmed)'
    return 'Unknown (Unrecognized service result)'


# These are service response hints, not an account eligibility verdict.
REGION_ALIASES = {'CHN': 'CN', 'HKG': 'HK', 'MAC': 'MO', 'TWN': 'TW',
    'JPN': 'JP', 'SGP': 'SG', 'USA': 'US', 'GBR': 'GB', 'KOR': 'KR',
    'CAN': 'CA', 'AUS': 'AU', 'DEU': 'DE', 'FRA': 'FR', 'NLD': 'NL',
    'IND': 'IN', 'RUS': 'RU', 'IRN': 'IR', 'BLR': 'BY', 'CUB': 'CU',
    'PRK': 'KP', 'SYR': 'SY'}


def service_region(service, records):
    codes = set()
    for r in records:
        host = (urlsplit(r.get('url', '')).hostname or '').lower()
        if r.get('curl_code') or r.get('status') != 200 or challenge(r):
            continue
        body = r['body']
        if service == 'Gemini' and host == 'gemini.google.com':
            if not re.search(r'<title[^>]*>[^<]*Gemini', body, re.I) or not ('WIZ_global_data' in body or 'AF_initDataCallback' in body):
                continue
            found = re.findall(r',2,1,200,"([A-Z]{3})"', body)
        elif service == 'YouTube' and (host == 'youtube.com' or host.endswith('.youtube.com')):
            if 'ytcfg.set' not in body and '"INNERTUBE_CONTEXT"' not in body:
                continue
            found = re.findall(r'"INNERTUBE_CONTEXT_GL"\s*:\s*"([A-Z]{2})"', body)
        else:
            continue
        codes.update(REGION_ALIASES.get(code, code) for code in found)
    # Do not pick one arbitrary region if responses disagree.
    return next(iter(codes)) if len(codes) == 1 else ''


def classify(service, records, legacy=''):
    result = classify_base(service, records, legacy)
    if service not in ('Gemini', 'YouTube'):
        return result
    code = service_region(service, records)
    if code:
        # Keep location visible even if availability is unknown or refused.
        result = re.sub(r' \(Region: [A-Z]{2,3}\)', '', result)
        if service == 'YouTube' and code == 'CN' and not result.startswith('Failed'):
            result = 'No (Premium country restriction; location signal only)'
        suffix = ' (Region: %s) [%s]' % (code, 'Suspected CN routing' if code == 'CN' else 'Non-CN region signal')
    else:
        suffix = ' [Region unknown; CN check inconclusive]'
    # Report values are limited to 200 characters by existing panels.
    return result[:200 - len(suffix)] + suffix


def diagnostics(records):
    return [{'host': urlsplit(r.get('url', '')).hostname or '', 'http_status': r.get('status', 0),
             'curl_code': r.get('curl_code', 0), 'challenge': challenge(r)} for r in records]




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


def detect(script, service, family, directory, diagnose=False):
    work = directory / service
    work.mkdir()
    try:
        run = subprocess.run(['bash', str(script), '--worker', service, str(family),
                              str(script.parent / 'docs/media-unlock/cookies')],
                             cwd=work, capture_output=True, timeout=180)
        if run.returncode:
            return service, 'Failed (Detector process error)'
        output = re.sub(r'\x1b\[[0-9;]*[A-Za-z]', '', run.stdout.decode('utf-8', 'replace'))
        lines = [x.strip() for x in output.replace('\r', '').splitlines() if ':' in x]
        value = lines[-1].split(':', 1)[1].strip() if lines else ''
        if not value or len(value) > 200:
            value = 'Unknown (Unrecognized result)'
        records = collect(work)
        result = classify(service, records, value)
        if diagnose:
            print(json.dumps({'service': service, 'result': result, 'requests': diagnostics(records)}, ensure_ascii=False), file=sys.stderr)
        return service, result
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
    parser.add_argument('--version', action='version', version=VERSION)
    parser.add_argument('--configure', action='store_true')
    parser.add_argument('--config', type=Path, default=Path.home() / '.sspanel-media.json')
    parser.add_argument('-M', '--family', type=int, choices=[4, 6], default=4)
    parser.add_argument('-S', action='store_true', help='兼容静默运行参数；默认无交互')
    parser.add_argument('--no-upload', action='store_true')
    parser.add_argument('--diagnose', action='store_true', help='输出不含凭据的 HTTP 状态及诊断')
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
                futures = [pool.submit(detect, script, s, args.family, directory, args.diagnose) for s in dict.fromkeys(args.services)]
                results = dict(f.result() for f in futures)
            results['TikTok'] = '未检测（当前检测器未提供）'
            print(json.dumps(results, ensure_ascii=False, indent=2))
            if config:
                upload(config, results, directory)


if __name__ == '__main__':
    try:
        if len(sys.argv) > 1 and sys.argv[1] == '--http-request':
            sys.exit(request(sys.argv[2:]))
        main()
    except (OSError, ValueError, KeyError, RuntimeError, subprocess.TimeoutExpired) as error:
        # Do not echo config contents, response bodies or credential-bearing URLs.
        if isinstance(error, RuntimeError):
            print(str(error), file=sys.stderr)
        else:
            print('运行失败：请检查依赖、配置格式和文件权限。', file=sys.stderr)
        sys.exit(1)
