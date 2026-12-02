# 检测工具来源与改动

## 来源与许可

节点检测函数选自 https://github.com/lmc999/RegionRestrictionCheck ，其 README 说明基于 CoiaPrant/MediaUnlock_Test 修改。采集日期：2026-12-02。上游 check.sh SHA-256：

`9c0ec7f81a39743c91df9636924f7b308b96fbc038b84b95040d6eb48f8da8cd`

节点检测工具按 AGPL-3.0 发布，完整许可证在同目录 LICENSE。Disney 数据模板仅保留上游 cookies 文件第 1、8 行；它们是协议请求模板，不是本项目用户凭据。工具不在运行时下载或执行上游代码。

主要改动：提取所需函数，去掉完整入口的依赖安装、访问统计和广告；删除 Netflix 示例会话 Cookie；增加未知页面和挑战页保护、超时、私有临时目录、并发控制、运行锁、JSON 编码以及 URL 编码上报。YouTube 先判断地区拒绝再判断可用标记。Gemini 缺少可用标记时返回 Unknown。面板 PHP 改动继续使用项目原有许可。
