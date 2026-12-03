# 检测工具来源与改动

## 来源与许可

节点检测函数选自 https://github.com/lmc999/RegionRestrictionCheck ，其 README 说明基于 CoiaPrant/MediaUnlock_Test 修改。采集日期：2026-12-02。上游 check.sh SHA-256：

`9c0ec7f81a39743c91df9636924f7b308b96fbc038b84b95040d6eb48f8da8cd`

节点检测工具按 AGPL-3.0 发布，完整许可证在同目录 LICENSE。Disney 数据模板仅保留上游 cookies 文件第 1、8 行；它们是协议请求模板，不是本项目用户凭据。工具不在运行时下载或执行上游代码。

主要改动：提取所需函数，去掉完整入口的依赖安装、访问统计和广告；删除 Netflix 示例会话 Cookie；增加未知页面和挑战页保护、超时、私有临时目录、并发控制、运行锁、JSON 编码以及 URL 编码上报。YouTube 先判断地区拒绝再判断可用标记。Gemini 缺少可用标记时返回 Unknown。面板 PHP 改动继续使用项目原有许可。

## 2026-12-03 判定修正：2026.12.03.1

此次保留上游的请求编排，并独立实现统一 HTTP 记录及保守判定，运行时不下载其他开发者的代码。HTTP 状态、错误正文和最终重定向一起用于判定；响应仅留在私有临时目录，结束自动删除。`--diagnose` 只显示服务主机、HTTP 状态、curl 错误码及是否遇到验证，不打印 URL 查询参数、正文、Cookie 或鉴权头。

| 项目 | 修正后的证据与边界 |
| --- | --- |
| ChatGPT | 使用 chatgpt.com 正式入口，识别标题与应用引导标记；支持结果明确标注仅网页入口，不证明实际登录或对话。取消用 OpenAI API／iOS 辅助接口泛化判断 ChatGPT 网页。普通 JSON 错误不能判 Yes。 |
| Gemini | 在 Gemini 应用页面结构中识别两种已观察到的可用标记，明确仅网页地区信号、未验证账户。标记缺失或为 false 都不直接判 No，不使用固定地区黑名单。 |
| Claude | 识别 claude.ai、claude.com、anthropic.com 的明确地区不可用路径，忽略 URL 片段。普通 200 或登录页为 Unknown，不再视为完整支持。 |
| YouTube Premium | 明确地区拒绝优先；支持需要站点应用结构、地区字段及实际页面文本中的 ad-free 信号，普通关键字不足。 |
| Netflix | 通用错误页不再当作仅限自制。两个测试标题都具备标题页证据才显示受限的页面可用结果，不证明完整播放。目录差异、字段缺失为 Unknown。 |
| 港澳台／台湾 B站 | code=0 还需有效播放地址数据；-10403 需明确地区说明才判地区拒绝，会员／登录／单片限制为 Unknown。 |
| Disney+ | 需要会话中明确的地区字段与布尔支持标记；取消日本直接放行、缺字段判 No，GraphQL 错误为 Unknown。 |
| MyTVSuper | 有效 country_code 才判断香港地区；缺失／异常字段为 Unknown，仅判断地区，不验证会员播放。 |
| Abema | 有效 isoCountryCode 才判断日本地区；缺字段为 Unknown，不再凭非日本地区推断海外内容可用。 |
| Discovery+ | 不再以亚太 realm 直接判 No，也不以 relationships 或可访问目录判 Yes；需要明确 API playbackAllowed 标记，仍不是完整播放验证。 |
| Paramount+ | 首页 200、国际站重定向不再判 Yes／No；无额外可用性证据时 Unknown。 |
| 巴哈姆特动画疯 | 需测试集授权字段及地区信息；缺 animeSn 不再直接判 No，缺明确授权信息为 Unknown。 |
| TikTok | 当前没有检测器，继续报告未检测，不伪造结果。 |

第三方页面与匿名接口不是服务可用性的稳定契约，因此 Unknown 可能增多；这是避免误判，而非将检测失败重新命名成支持。AI 地区／入口信号与账户使用资格、Web／App／API、真人验证、实际对话分别看待。

### 对照审查的开发者实现

- [oneclickvirt/UnlockTests ChatGPT](https://github.com/oneclickvirt/UnlockTests/blob/main/transnation/ChatGPT.go)：参考正式网页入口结构确认、429 与地区错误分开处理；未采用辅助接口结果泛化全部端的策略。
- [oneclickvirt/UnlockTests Gemini](https://github.com/oneclickvirt/UnlockTests/blob/main/transnation/Gemini.go)：对照两种页面标记；未采用标记缺失直接判 No 或仅按地区表推断可用的兜底。
- [Clash Verge Rev 检测代码](https://github.com/clash-verge-rev/clash-verge-rev/tree/dev/crates/clash-verge-media-unlock)：对照地区提取；未采用固定 Gemini 地区黑名单，也未以缺少 unsupported_country 字样认定支持。
- [vernette/ipregion](https://github.com/vernette/ipregion)：参考区分地区、IP 拦截和未知证据的思路；不把 API 未授权错误当作网页能对话，不直接借其他网站 GeoIP 推断 Gemini 的实际访问结果。

上述项目中同样存在启发式方法，不能仅凭项目名称保证准确。这里仅参考方法和证据边界，未引入其安装器、遥测、账号、公共示例会话凭据或执行依赖。

### 升级与回归验证

重新执行公开仓库的一键安装命令即可升级；默认保留面板地址、MU key、节点 ID、已有定时任务。`--cron 6h/off/keep` 可显式选择，`--reconfigure` 才重新录入配置。旧安装器既有六文件清单仍可升级本版；新版逻辑合并在已有 tools/media_unlock.py 中。下载、校验或语法检查失败不切换 current，旧版本仍保留。

验证包括全平台通用错误／验证页／HTTP 状态／DNS／TLS／超时、已知成功与明确地区拒绝、标记缺失、错误 JSON、旧安装器升级、重复安装、配置与定时任务保留、损坏文件回退。只使用隔离模拟数据，不带真实节点或账户凭据。真实节点的实际播放或对话需要另行从同一出口确认。
