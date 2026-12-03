# SSPanel-MediaUnlock

Linux 节点流媒体地区检测及 SSPanel 上报工具。参考 lmc999/RegionRestrictionCheck，提供一键安装、交互配置、结果上报和可选定时检测。

## 一键安装 / 更新

在运行 XrayR 或 Soga 的 Linux 节点上，以 root 执行：

```bash
bash <(curl -fsSL https://raw.githubusercontent.com/Laosixok/SSPanel-MediaUnlock/main/install.sh)
```

安装器自动补全缺失依赖，安装到 `/opt/sspanel-media`。按提示填写面板 HTTPS 地址、MU key、该节点对应的面板节点 ID；首次安装随后选择是否每 6 小时检测。不同节点随机错开分钟。最后立即检测并上报一次。

重复执行同一命令更新工具，会保留现有配置及定时任务；升级时默认不重新询问或改写 cron。更新下载固定到同一个 Git 提交，逐文件校验 SHA-256，通过语法检查后才切换版本；旧版本保留在 `releases`。安装器不会覆盖网站文件、节点核心配置或修改 DNS。

依赖：Bash、curl、CA 证书、Python 3.8+、GNU grep（支持 `-P`）、sed、awk、md5sum。支持 apt、dnf、yum、apk 自动补全缺失依赖；Python 版本过旧时提示手动升级。自动检测依赖系统 cron 服务。安装引导本身需要节点已有 Bash 和 curl。

## 常用命令

```bash
# 查看检测器版本
bash /opt/sspanel-media/media_unlock.sh --version

# 立即检测并上报
bash /opt/sspanel-media/media_unlock.sh

# 只检测，不上报
bash /opt/sspanel-media/media_unlock.sh --no-upload

# 只检测选定服务
bash /opt/sspanel-media/media_unlock.sh --no-upload --services YouTube Netflix Gemini

# 诊断 AI 检测（只输出服务主机、HTTP 状态和错误类型）
bash /opt/sspanel-media/media_unlock.sh --no-upload --diagnose --services OpenAI Gemini Claude

# 重新录入配置（密钥隐藏输入）
bash /opt/sspanel-media/media_unlock.sh --configure

# IPv6 检测
bash /opt/sspanel-media/media_unlock.sh -M 6

# 安装器选项
bash /opt/sspanel-media/current/install.sh --help
```

安装器支持 `--cron 6h`、`--cron off`、`--cron keep`；首次默认询问，升级默认保留。重复设置只替换本工具带标记的任务，其他任务保留。`--cron off` 移除本工具任务。首次自动任务使用 IPv4；IPv6 需按实际需要手动调整 cron 参数，同一节点 ID 在面板只展示最近一次结果，不同时保存两套展示结果。

非交互更新并保留配置、定时任务，且不立即检测：

```bash
bash /opt/sspanel-media/current/install.sh --no-configure --cron keep --no-run
```

配置保存在运行用户的 `~/.sspanel-media.json`，权限 0600。GitHub 不需要 Token。MU key 仅保存于节点并发送给填写的面板，不发送到工具仓库。不要公开该配置文件。

## 面板兼容

使用现有 `/mod_mu/media/saveReport` 接口：查询参数 `key`、`node_id`，POST 表单 `content` 为 Base64 JSON；成功响应为 `ok`。面板需开启对应 WebAPI，并允许本节点上报来源；安装器不会放宽鉴权。

面板需具备兼容的流媒体结果接口及显示功能。旧版面板可能只显示部分服务，建议先部署相应的面板兼容补丁。本公开仓库不包含面板源码、站点配置、MU key、用户数据或节点凭据。

## 检测与限制

检测 14 项：YouTube Premium、Netflix、Disney+、港澳台/台湾 B站、MyTVSuper、BBC iPlayer、Abema、Discovery+、Paramount+、巴哈姆特动画疯、ChatGPT、Gemini、Claude。TikTok 暂标记未检测。部分检测器暂不支持 IPv6，会明确提示。

结果反映接口地区可用性，不等同于持有会员账号后的完整播放验证。网络、HTTP 或挑战页异常显示 Failed；有明确地区拒绝证据才显示 No。HTTP 200、普通 JSON 错误、登录页和字段缺失不能单独作为支持或不支持依据。使用节点的系统 DNS 和实际网络出口，不伪造 X-Forwarded-For；如设置了代理环境变量，应确认探测出口。多出口节点请分别在对应出口环境运行。

最多并行 4 项，请求连接超时 5 秒、总超时 15 秒，每项总时限 180 秒；HTTP 错误正文保留在私有临时目录供判定，429 限流、403 访问拒绝、验证页面、DNS/TLS/超时分别报告，运行结束即删除。运行锁避免 cron 检测重叠，版本更新后沿用同一把锁。

## 来源与许可

检测函数选自 [lmc999/RegionRestrictionCheck](https://github.com/lmc999/RegionRestrictionCheck)，其 README 说明基于 CoiaPrant/MediaUnlock_Test 修改。按 AGPL-3.0 发布，完整许可见 LICENSE，改动和上游快照摘要见 [说明](docs/media-unlock/README.md)。所有检测实现及请求模板随仓库提供，不运行时下载上游执行代码。此次还审查了 oneclickvirt/UnlockTests、Clash Verge Rev、vernette/ipregion 的检测方式，具体采用与未采用的判定见说明。

## 已安装节点升级

更新仍运行上面的一键命令。单独运行 `/opt/sspanel-media/media_unlock.sh` 只检测，不会自动下载更新。旧安装器的六个运行文件列表仍兼容新版，旧安装器本身也会随更新替换；不增加必须由旧安装器识别的新依赖文件。配置不需要重新填写，除非显式选择 `--reconfigure`。自定义安装目录时，更新须继续传入相同的 `--prefix`。

版本 `2026.12.03.1` 修正 AI 及其他平台判定，详见 [逐项审查记录](docs/media-unlock/README.md)。HTTP 与脚本回归测试通过不等同于你的节点已经通过平台真人验证；请在对应出口核验实际登录、对话或播放。

版本 `2026.12.03.2` 修复精简 Linux 的 C／ASCII locale 导致中文帮助检查失败的问题；安装器与检测入口显式启用 Python UTF-8，不修改服务器系统 locale。

下载排查：失败时显示具体下载地址、HTTP 状态和 curl 错误类型。若 api.github.com 返回 403／429，可用 `--ref 完整40位提交号` 跳过版本 API，仍按提交下载并校验全部文件；此参数不绕过 raw.githubusercontent.com 的连接需求。不关闭 TLS 校验。

### Gemini 入口检测修正（2026.12.03.3）

不再依赖 Google 内部数字实验标记。识别 Gemini 正式应用页面的标题、启动数据、应用根组件及官方脚本，成功时表示网页入口可访问，与 ChatGPT 入口检测口径一致；不代表已验证地区资格、账号登录或实际对话。明确地区拒绝、验证码、HTTP 错误及网络异常仍分别报告。无法识别的页面保留未知，不以 HTTP 200 或静态资源连通直接判为支持。

### 平台地区与疑似送中辅助检查（2026.12.03.4）

Gemini 从其网页启动数据提取地区信号；YouTube 从自身 INNERTUBE_CONTEXT_GL 提取地区信号。CN/CHN 标记 Suspected CN routing，其他已识别地区标记 Non-CN region signal，并输出 Region 代码供面板展示。字段缺失、冲突或验证页面显示地区未知，不推断为未送中。不以一个平台的地区代替另一个平台；这些匿名响应信号不保证登录后的账号地区判断一致。移除 YouTube 请求里固定的旧访客 Cookie，避免固定会话影响地区探测。配套面板补丁显示旗帜、地区代码和中文提示，无需改数据库。
