# JSON 与离线检查

先确定目标是磁盘章节、MCP 脚本、编译 OP 还是导出文本，再按对应格式处理。活动工程使用 [MCP](mcp-workflow.md)，离线写文件前保存关闭目标工程。

## 目标结构

按任务读取章节及其角色、场景、变量引用。常见文件为 chapters/*.json、characters.json、scenes.json、project.variables.json，实际路径和 UUID 从目标工程获取。

普通章节文件名与顶层 name 一致，至少有一个 Fragment，第一项名为 main，blocks 顺序执行，空数组可作骨架。保留已有章／片段／块 ID；MCP 新结构使用宿主返回 ID。磁盘允许新块省略 ID；MCP 定位仍须使用其支持的真实标识。

新增普通章登记 chapterOrder，核 chapterTreeOrder 和实际调度；前处理 `kind=schedule-preprocessing` 留在普通章顺序外，普通章省略 kind。保留其他索引与入口。[JSON 参考](https://docs.avg-engine.com/reference/script-json) · [章节调度](https://docs.avg-engine.com/advanced/chapter-scheduling)

## 序列化与保真

| 内容 | 写法 |
| --- | --- |
| props／片段 metadata | 保持对象，局部修改目标键 |
| 对白 content | 保持内联数组及 styles、非文字项、控制标记 |
| 旧 branch.choices／if.conditions | 用序列化器生成内部数组，再存为外层 JSON 字符串 |
| 布尔／数字 | 按字段 schema 或当前有效样本保留类型 |
| setver／varOps | UI 名 Setvar 对应磁盘 setver；varOps 是数组，区分赋值与增量 |
| 扩展参数 | 按[真实声明](extensions.md#参数与校验)核字面量、变量及条件 |
| 演出时序 | 存储在块 props；MCP 操作位置及时间单位见[编排](performance.md#编排与写入) |

保留缺省、空字符串与 null 的区别；历史空旁白可没有 content，新文本使用内联数组。

**额外字段**：定向编辑保留非目标原文。新增信息使用当前格式或插件声明的扩展位置。未声明的自定义 props 不具有任意键往返承诺；依赖额外字段时先核支持方式，再安排迁移与读回。正式字段或承诺支持的数据损失才按缺陷排查。

## 引用与控制流

**3.0 新建结构**存于同一 `blocks` 数组：

| 结构 | 平铺顺序与必要字段 |
| --- | --- |
| 选择 | choiceStart → choiceOption(text) → 该项正文 → 后续 option／正文 → choiceEnd |
| 条件 | conditionStart(expression) → 正文 → 可选 conditionElse(kind=elseIf, expression)／正文 → 可选 conditionElse(kind=else)／正文 → conditionEnd |

选项可含 visibleIf，至多一个 isDefault=true；else 放最后且不携 expression 条件。起止按嵌套层配对，菜单开始后紧接首选项。完整演出段放在单条路线内，保持演出内部无控制流。脚本使用缩进结束组，磁盘使用平铺标记。移动／删除整组时包含所有路线和组尾；仅移除结构时明确保留正文并核顺序。

**旧格式**：3.0 只读取和定向维护 branch／if；branch 的 jump 可调用同章或其他启用章节中唯一的片段并回流，vars 执行变量操作。旧 if 的目标仍限同章。空目标按 schema 处理，片段后继使用实际调度。[分支](https://docs.avg-engine.com/manual/writing/blocks/branch)

callFragment 指向同章已存在片段，结束返回；当前契约在转换期最多静态展开 30 层，循环按实际调度设计。旧检查器的 main／环／深度提示用于复核；保留已有合法引用。If 语义见[剧情](story-and-voice.md#剧情变量与流程)。

## 局部修改与读回差异

对已有的同范围 JSON 快照，从 Skill 根运行下例。取目标章、片段或单块的完整对象，统一分页和范围。排除响应信封里的请求号与 revision，另核工程、对象 ID 与基线 revision。仅用已有授权范围内的本地样本，不为对比导出整部作品。

```text
python -B scripts/check_edit.py before.json readback.json --plan expected.json --text /fragments/0/blocks/0/content/0/text
```

- `--plan` 指定事先确认的完整预期结果。只给计划可查一般改动。逐项区分已落地、未落地、与预期不同、计划外变化。计划错误仍可能一致，先核授权与合理性。
- `--text` 可重复，每项只允许已有 `type=text` 的单个文字字段。片段从 `/blocks` 开始，单块从 `/content` 开始。两种参数同时给时，计划和读回都必须限于这些字段。仅指定文字路径时只能证明范围，另审措辞。
- 退出 0 表示符合计划或限定范围，1 表示需复核（含空差异、漏改或其他字段变化），2 表示输入无效。报告仅列数量和最多 32 个路径示例。数组长度变化整体比较，不能据旧序号自动合并。仍需实际读回、[处理冲突](mcp-workflow.md#冲突与未知结果)及按影响[验收](verification.md)。

## check_project.py 的实际覆盖

只读检查 JSON、有限布局／索引／ID／片段引用、conditions 与 setver／varOps 操作数，以及嵌套结构配对、分支字段、else 顺序和演出跨界；接受合法旧格式和未知字段。

Stable 另检查 r7 已出现的循环组 JSON 结构、唯一组 ID、start／count 类型，以及暂停／继续动作的必要标识。空循环组保持合法；未知附加字段保留。周期、成员归属和目标是否实际存在仍由宿主与读回验证，检查通过不替代播放。

3.5 的插图退场若填写 `illustrationTargetsJson`，须为编码后的名字数组。检查器定位无效 JSON、非数组及非字符串或空白名称；宿主空默认值保留。另核已填写的插图 ID／路径及声音资源、剪辑 ID 的类型。剪辑缺 URI 提醒回宿主核资源。插图实际目标、混音效果、游戏自动槽须在目标工程验证。可用[路口演出样例生成器](../examples/make_scene.py)按项目资源生成新练习章。

- auto 识别已维护布局；fragments 检查相同有限约定；json-only 只解析语法。
- 退出码 0：检查范围无错误，仍读 warning；1：约定错误；2：无法检查或格式未覆盖。
- main_call_version_sensitive、fragment_cycle、fragment_depth、preprocessing_in_linear_order、if_reuse_decision_risk 交给宿主复核。
- native_empty_narration 用于保留历史原文；未知章节／指令分别统计。

表达式、变量存在性、完整方法合同及玩家路线由目标宿主验证。[选择练习](../examples/选择练习.json)用于 3.0 嵌套结构，新建时生成自己的 ID 与引用。交付注明已完成的文件检查和运行范围。
