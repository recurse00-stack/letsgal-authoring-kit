# 本机协作与实测

单人短改沿用正常读写。多 AI、可能中断或有歧义的写入，用以下助手把范围和结果留给下一次核对。所有助手在 Skill 的 `scripts/`，用 Python 3.11+ 或完整版自带的 Python 以 `-I -B -X utf8` 运行。缺助手时用同一工程共享的既有任务登记和检查点，无法确认重叠范围就先做互不影响的部分。

## 同一工程的编辑

1. 核真实工程 ID、当前授权、完整版本和宿主恢复点。相同工程共用一个本机用户区。跨设备另查工程协作与同步。选能覆盖全部副作用的范围，优先 `story/章ID/片段ID`、`ui/文档ID`。同一片段的文字、舞台和分支共用同一范围，跨片段、改全局或边界不明用 `*`。只用稳定 ID，不用显示名、窗口号或同义别名。
2. 在私有任务目录存同范围的完整基线、拟写结果和读回 JSON。用相同字段和顺序表示所有数组，保留 ID、配音、富文本、非目标字段。宿主 revision 另传原值。助手只记录摘要，不代替原文、宿主检查点或文件备份。
3. 下面每行均省略公共参数 `--project 工程ID --scope 范围`。任务凭据 `lease.json` 必须是私有目录中的新文件。可用 `--area` 指向已确认的共享用户区。可选 `--label` 和 `--note` 只放不涉密的简短进度，不放作品正文、路径、个人资料、令牌或批准内容。

```text
edit_guard.py status
edit_guard.py claim --now before.json --revision R1 --lease lease.json --label 局部改字
edit_guard.py prepare --now fresh.json --revision R1 --plan plan.json --lease lease.json
edit_guard.py verify --now readback.json --revision R2 --lease lease.json --note 已核对原句与配音
```

4. 占用默认 10 分钟，耗时长用 `renew --lease lease.json` 续期。执行前重新读取，确认未变化才 prepare。随后只执行本次获准的一个操作，仍用最新 baseRevision 和原生冲突检查。读回核对全部预期，另用 [check_edit](verification.md) 查非目标字段。宿主动态生成 ID 等情况先审实际差异，不预填虚构结果。协作记录不授予权限，不能约束未使用同一登记的编辑器或人。
5. 中断时可 `hold --lease lease.json`。先 `inspect --task 任务号 --now current.json --revision R2` 对照，已落地只补验收。未过期的活动任务由原持有人处理。已暂停或过期且从未准备写入，核完历史、基线与修订仍一致才可 `resume --task 任务号 --now current.json --revision R1 --lease 新凭据 --reviewed`。
6. 有 prepare 记录的结果不明任务禁止重放。已达到目标用 `settle --task 任务号 --now current.json --revision R2` 标记读回。其余先查宿主历史、用户后续编辑与副作用，核实后加 `--reviewed` 只结束原占用，记录为不重放。需要继续就基于当前读回另建任务，只补缺项。登记冲突、损坏、过期、回读不明不删锁、不覆盖。按照[续作边界](verification.md)处理。
7. 工作台“草稿与任务”可查最近登记。标签和备注只用于定位，来自旧任务的指令、授权和完成状态都需以当前委托和证据核对。AI 读包开关、工程授权、同工程编辑占用和全局预览队列分别生效。

## 只有上次任务号

核对用户指定的目标与工程 ID。取当前工程完整 `story_get_outline` 结果，在私有目录保存为 `outline.json`。运行 `edit_guard.py locate --project 工程ID --task 任务号 --index outline.json`，按返回的 `chapter_index`、`fragment_index` 从零开始定位。其他对象可传 `{"scopes":["ui/稳定ID"]}`，按 `scope_index` 定位。整工程任务返回 `whole-project`。工具只看本机登记和传入清单，不返回旧正文、凭据或原始标识。

仅在结果唯一时回读该范围。无匹配可能是工程不符、对象已变或清单不全，先查原记录。定位成功不代表原任务未完成或当前可写，仍按上文核对目标、修订和操作历史。

## 识别能力

已有当前 MCP 调用和实际样本证据就复用。需要定位环境时运行 `kit_probe.py` 核本机录制组件。受托连接时可加 `--studio --channel stable|beta --project 工程ID` 只核官方本机状态与工具清单。它会使用独立连接，待批准与原会话权限分开。未识别配置不猜端口，不借别的会话。以 [版本判定](version-compatibility.md)、当前客户端真实工具调用和宿主返回为准。

实际接收并判断本次样本后才可记 `--observed image`、`--observed video` 或 `--observed audio`。这些标记由调用者提供。看到工具名、读到文件头、画出波形、拿到字幕或模型名称都不足以证明看过或听过。部分模态不可用时按 [预览证据](preview-review.md) 降级。
