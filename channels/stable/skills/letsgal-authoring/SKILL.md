---
name: letsgal-authoring
description: 制作和修改 LetsGal Studio 的剧情、分支、演出、UI 与扩展，处理工程格式及运行排错；一般创作讨论不自动写入工程。
metadata:
  version: 3.5.1
  channel: stable
  revision: 20261204-authoring351
---

# LetsGal Studio 创作

3.5 正式版使用[插图、音频、自动存档与游戏壳](references/studio-3-5.md)，3.0 正式版查[兼容资料](references/current-capabilities.md)。2.9／2.8 Beta 选 Beta 载荷。

## 接受任务

- 讨论、改写、整合反馈用[创作协作](references/production.md)及已有上下文。收到工程操作委托，再读项目规则、当前状态与目标原文，核对宿主当前工程。
- 会话首次处理创作，核[个人包](references/customization.md)启停。启用则读实际用户区 `preferences/user.md`（兼容旧入口），按需取记忆、指南及引用。优先级为当前要求及作品约定、个人包、可选参考。已读且仍有效即可复用。
- 使用或维护已有插件，按[插件知识](references/plugin-skills.md)核 ID、所用版本并读用户区指南，即使用户未点名或 Agent 未单列。比较创作方案才取已启用且选定版本的[创作参考](references/creation-references.md)，方案已定直接执行。[包状态](references/package-management.md)决定 AI 是否加载；手册可单独展示暂停包。

## 操作工程

1. 按[版本检查](references/version-compatibility.md#低频静默开工检查)核宿主主次版本与 Stable／Beta 身份。同一有效实例及任务复用结果；匹配静默，同系列补丁免确认，避免重复联网。失配暂停目标操作，仅凭当前使用者对本次例外的明确同意继续。纯讨论跳过。
2. 优先官方 MCP。断连按[恢复流程](references/troubleshooting.md#工具消失或断连)重连一次，界面托底须有本次明确许可。遵守宿主确认、只读与拒绝。
3. 写前留足范围的恢复点。保留已有、已采用及后来编辑的内容；可持续迭代受托草稿，部分采用只整合所选部分。独有内容删除、不可逆覆盖、外部发布须有[具体授权](references/safety.md)。
4. 局部写入，保留稳定 ID、富文本及非目标字段，遵循[序列化与保真](references/json.md#序列化与保真)。写后从目标读回，验证受影响行为，交付结果、验证范围及未决项。

## 按需取用

| 任务 | 专题 |
| --- | --- |
| 确认能力与选型 | [研究与选型](references/research.md#先确认能力再选择做法) |
| 工程读写、批量修改、字段 | [MCP 操作](references/mcp-workflow.md) · [JSON](references/json.md) |
| 剧情、分支、变量、语言与配音 | [剧情与配音](references/story-and-voice.md) |
| 立绘、口型、镜头与媒体 | [舞台与素材](references/stage-and-assets.md) |
| 演出时间轴、并行循环与控制 | [演出段](references/performance.md) |
| UI、主题与数据表 | [UI 与数据](references/ui-and-data.md) |
| 预览、调试与导出 | [预览与构建](references/preview-and-build.md) |
| 扩展开发 | [扩展](references/extensions.md) |
| 撤销、恢复、多人修改范围 | [恢复与协作](references/collaboration-git.md) |
| 临时文件与素材占用清理 | [精确清理](references/asset-cleanup.md) |

重置设置先核[默认态](references/extensions.md#设置存档与资源)，修改调度先核[完整恢复](references/collaboration-git.md#限定恢复与读回)，官方文件会话写入先核[校验与空差异处理](references/mcp-workflow.md#外部编辑与无-mcp-回退)。

作品决定归工程，偏好和插件知识归用户区。主 Skill 用主包安装。更新主包或总 Wiki 时[复核原挂载与书签](references/studio-3-5.md#更新工作台并保留挂载)。
