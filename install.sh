#!/usr/bin/env bash
# Keep Python text I/O independent of minimal Linux C/ASCII locales.
export PYTHONUTF8=1
# SPDX-License-Identifier: AGPL-3.0-only
set -euo pipefail
umask 077
REPOSITORY=Laosixok/SSPanel-MediaUnlock
PREFIX=/opt/sspanel-media
REF=main
CRON=ask
CONFIGURE=auto
RUN=1
DEPS=1
usage() {
    cat <<'HELP'
SSPanel 节点流媒体检测工具一键安装 / 更新（Linux root）
用法：bash install.sh [选项]
  --prefix PATH       安装目录，默认 /opt/sspanel-media（不含空格）
  --ref REF           分支、标签或提交，默认 main
  --cron 6h|off|keep   每 6 小时检测 / 移除本工具定时任务 / 保持原样
  --reconfigure       重新录入面板配置
  --no-configure      保留配置，不进行交互配置
  --no-run            安装后不立即检测
  --no-deps           不自动安装缺失的系统依赖
  -h, --help          显示帮助
首次默认交互配置，询问是否每 6 小时检测；升级保留原配置和定时任务。
面板 MU key 只存于本机 0600 配置文件，不会上传 GitHub。
HELP
}
while (($#)); do
    case "$1" in
        --prefix|--ref|--cron)
            (($# >= 2)) || { echo '选项缺少参数' >&2; exit 1; }
            case "$1" in --prefix) PREFIX=$2 ;; --ref) REF=$2 ;; --cron) CRON=$2 ;; esac
            shift 2 ;;
        --reconfigure) CONFIGURE=yes; shift ;;
        --no-configure) CONFIGURE=no; shift ;;
        --no-run) RUN=0; shift ;;
        --no-deps) DEPS=0; shift ;;
        -h|--help) usage; exit 0 ;;
        *) echo '未知选项，请使用 --help' >&2; exit 1 ;;
    esac
done
[[ $(uname -s) == Linux ]] || { echo '安装器仅支持 Linux 节点。' >&2; exit 1; }
[[ $(id -u) == 0 ]] || { echo '请使用 root 运行安装器。' >&2; exit 1; }
[[ $PREFIX =~ ^/[A-Za-z0-9_./-]+$ && $PREFIX != / && $PREFIX != */../* && $PREFIX != */.. ]] || { echo '安装路径无效。' >&2; exit 1; }
[[ $REF =~ ^[A-Za-z0-9_./-]+$ ]] || { echo '版本参数无效。' >&2; exit 1; }
case "$CRON" in ask|6h|off|keep) ;; *) echo '定时参数无效。' >&2; exit 1 ;; esac
ask() {
    local answer=''
    printf '%s [Y/n] ' "$1" > /dev/tty
    IFS= read -r answer < /dev/tty || return 1
    [[ -z $answer || $answer == y || $answer == Y ]]
}
install_packages() {
    if [[ $DEPS == 0 ]]; then echo '缺少依赖，请安装后重试。' >&2; exit 1; fi
    if command -v apt-get >/dev/null; then
        apt-get update
        DEBIAN_FRONTEND=noninteractive apt-get install -y "$@"
    elif command -v dnf >/dev/null; then
        dnf install -y "$@"
    elif command -v yum >/dev/null; then
        yum install -y "$@"
    elif command -v apk >/dev/null; then
        apk add --no-cache "$@"
    else
        echo '无法自动安装依赖，请手动安装 curl、ca-certificates、python3、grep、sed、gawk、coreutils。' >&2
        exit 1
    fi
}
missing=0
for tool in curl python3 grep sed awk md5sum; do command -v "$tool" >/dev/null || missing=1; done
if command -v grep >/dev/null && ! printf x | grep -P x >/dev/null 2>&1; then missing=1; fi
if [[ $missing == 1 ]]; then install_packages curl ca-certificates python3 grep sed gawk coreutils; fi
for tool in curl python3 grep sed awk md5sum; do command -v "$tool" >/dev/null || { echo "缺少 $tool" >&2; exit 1; }; done
printf x | grep -P x >/dev/null 2>&1 || { echo 'GNU grep 不支持 -P。' >&2; exit 1; }
python3 -c 'import sys; sys.exit(sys.version_info < (3, 8))' || { echo '需要 Python 3.8 或更新版本。' >&2; exit 1; }
UPGRADING=0
[[ ! -f "$PREFIX/current/VERSION" ]] || UPGRADING=1
mkdir -p "$PREFIX/releases"
# Kernel-held lock is automatically released even if the installer is interrupted.
python3 - "$PREFIX" "$REPOSITORY" "$REF" <<'PY'
import ast, fcntl, hashlib, json, os, re, shutil, subprocess, sys, tempfile, urllib.parse
from pathlib import Path
prefix, repo, ref = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
lock = open(prefix / '.install.lock', 'a')
try:
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
except BlockingIOError:
    sys.exit('另一个安装进程正在运行，请稍后重试。')

def fetch(url, path):
    command = ['curl', '-q', '--fail', '--silent', '--show-error', '--location',
        '--proto', '=https', '--proto-redir', '=https', '--connect-timeout', '10',
        '--max-time', '45', '--retry', '2', '--retry-max-time', '60', '--max-filesize', '2097152',
        '--header', 'User-Agent: SSPanel-MediaUnlock-Installer', '--output', str(path),
        '--write-out', '%{http_code}', url]
    try:
        p = subprocess.run(command, capture_output=True, timeout=75)
    except subprocess.TimeoutExpired:
        raise RuntimeError('下载超时：' + url + '；原安装未切换。')
    if p.returncode:
        status = p.stdout.decode(errors='replace').strip()
        status = status if re.fullmatch('[0-9]{3}', status) else '未知'
        reason = {5: '代理 DNS 解析失败', 6: 'DNS 解析失败', 7: '连接失败',
                  22: 'HTTP 请求被拒绝', 28: '连接或传输超时', 35: 'TLS 握手失败',
                  60: 'TLS 证书校验失败'}.get(p.returncode, '传输失败')
        hint = '；GitHub API 403/429 可能是共享出口限流，可用 --ref 完整提交号绕过 API' if 'api.github.com/' in url and status in ('403', '429') else ''
        raise RuntimeError('下载失败：' + url + '；HTTP=' + status + '；curl=' + str(p.returncode)
                           + '（' + reason + '）' + hint + '。原安装未切换。')

stage = Path(tempfile.mkdtemp(prefix='.staging-', dir=prefix / 'releases'))
try:
    if re.fullmatch('[0-9a-f]{40}', ref):
        # A pinned revision needs no unauthenticated GitHub API request.
        sha = ref
    else:
        fetch('https://api.github.com/repos/' + repo + '/commits/' + urllib.parse.quote(ref, safe=''), stage / 'commit.json')
        sha = json.loads((stage / 'commit.json').read_text())['sha']
    if not re.fullmatch('[0-9a-f]{40}', sha):
        raise RuntimeError('GitHub 返回了无效的提交号。')
    base = 'https://raw.githubusercontent.com/' + repo + '/' + sha + '/'
    fetch(base + 'SHA256SUMS', stage / 'SHA256SUMS')
    expected = {}
    for line in (stage / 'SHA256SUMS').read_text().splitlines():
        digest, name = line.split('  ', 1)
        if not re.fullmatch('[0-9a-f]{64}', digest) or name in expected:
            raise RuntimeError('校验清单格式错误。')
        expected[name] = digest
    files = ['media_unlock.sh', 'tools/media_unlock.py', 'docs/media-unlock/cookies',
             'docs/media-unlock/LICENSE', 'docs/media-unlock/README.md', 'install.sh']
    for name in files:
        target = stage / name
        target.parent.mkdir(parents=True, exist_ok=True)
        fetch(base + name, target)
        if hashlib.sha256(target.read_bytes()).hexdigest() != expected.get(name):
            raise RuntimeError('文件校验失败，原安装未切换。')
    subprocess.run(['bash', '-n', str(stage / 'media_unlock.sh')], check=True)
    subprocess.run(['bash', '-n', str(stage / 'install.sh')], check=True)
    ast.parse((stage / 'tools/media_unlock.py').read_text())
    subprocess.run(['bash', str(stage / 'media_unlock.sh'), '--help'], check=True, stdout=subprocess.DEVNULL)
    (stage / 'commit.json').unlink(missing_ok=True)
    (stage / 'VERSION').write_text(sha + '\n')
    release = prefix / 'releases' / sha
    if release.exists():
        # Existing releases are never edited in place while a detector may use them.
        release = prefix / 'releases' / (sha + '-' + stage.name[len('.staging-'):])
    stage.rename(release)
    link = prefix / '.current-new'
    if link.is_symlink(): link.unlink()
    link.symlink_to(release.relative_to(prefix))
    os.replace(link, prefix / 'current')
    runner = prefix / '.runner-new'
    # Fixed installation path has already been constrained by the shell parser.
    runner.write_text('#!/usr/bin/env bash\nexport SSPANEL_MEDIA_LOCK="' + str(prefix) + '/.media_unlock.lock"\nexec /bin/bash "' + str(prefix) + '/current/media_unlock.sh" "$@"\n')
    runner.chmod(0o700)
    os.replace(runner, prefix / 'media_unlock.sh')
    print('工具安装完成，版本：' + sha[:12])
except Exception as error:
    print(str(error) if isinstance(error, RuntimeError) else '安装失败，请检查下载、文件权限和依赖。', file=sys.stderr)
    sys.exit(1)
finally:
    if stage.exists(): shutil.rmtree(stage)
PY
if [[ $CONFIGURE == yes || ( $CONFIGURE == auto && ! -f "$HOME/.sspanel-media.json" ) ]]; then
    [[ -r /dev/tty ]] || { echo '请交互运行配置：bash 安装目录/media_unlock.sh --configure' >&2; exit 1; }
    bash "$PREFIX/media_unlock.sh" --configure < /dev/tty
else
    echo '已保留现有面板配置。'
fi
if [[ $CRON == ask ]]; then
    if [[ $UPGRADING == 1 ]]; then
        CRON=keep
        echo '更新安装：保留现有定时任务。'
    elif ask '是否设置每 6 小时自动检测？'; then CRON=6h; else CRON=keep; fi
fi
if [[ $CRON != keep ]]; then
    if ! command -v crontab >/dev/null; then
        if command -v apk >/dev/null; then install_packages dcron
        elif command -v apt-get >/dev/null; then install_packages cron
        else install_packages cronie; fi
    fi
    # Remove only this tool's marked job, preserving every other cron entry.
    old_cron=$(crontab -l 2>/dev/null) || old_cron=''
    cron_file=$(mktemp)
    trap 'rm -f "$cron_file"' EXIT
    printf '%s\n' "$old_cron" | sed '/# sspanel-media-unlock$/d' > "$cron_file"
    if [[ $CRON == 6h ]]; then
        minute=$(python3 -c 'import secrets; print(secrets.randbelow(60))')
        printf '%s */6 * * * /bin/bash %s/media_unlock.sh -S >/dev/null 2>&1 # sspanel-media-unlock\n' "$minute" "$PREFIX" >> "$cron_file"
    fi
    crontab "$cron_file"
    if [[ $CRON == 6h ]]; then
        if command -v systemctl >/dev/null; then
            if systemctl cat cron.service >/dev/null 2>&1; then systemctl enable --now cron
            elif systemctl cat crond.service >/dev/null 2>&1; then systemctl enable --now crond
            else echo '请确认 cron 守护进程正在运行。'; fi
        elif command -v rc-service >/dev/null; then
            rc-update add dcron default && rc-service dcron start
        else echo '请确认 cron 守护进程正在运行。'; fi
        echo '已设置每 6 小时检测，节点之间随机错开分钟。'
    else echo '已移除本工具的定时任务。'; fi
fi
printf '手动检测：bash %s/media_unlock.sh\n' "$PREFIX"
if [[ $RUN == 1 ]]; then
    echo '开始首次检测及上报……'
    bash "$PREFIX/media_unlock.sh" || { echo '工具已安装，但本次检测或上报失败。请检查面板配置及网络。' >&2; exit 1; }
fi
