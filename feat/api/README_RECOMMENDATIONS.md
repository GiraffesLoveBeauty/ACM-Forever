# 成员个性化推题（规则版）

入口：成员题库 `/my-problems.html` → **为我推荐 → 查看推荐**。默认折叠，不增加原题库首屏请求。

## 能力与边界

- 纯本地计算，不调用 AI、不向 OJ 发请求、不读取 `.env`。
- 首版支持 CF、AtCoder、洛谷公开 P 题。各平台分别估计难度；不跨平台比较原始分数。
- 最近 90 天最多 30 道不同的、难度已知且时间可靠的 AC 题中位数作为参考难度；少于 5 道时明确标记证据较少。没有可靠历史时使用自评起点。
- CF 起点 800/1200/1800，ATC 起点 200/800/1600，洛谷起点 1/3/5。它们只是可调整的产品初值，并非跨平台换算。
- 标签画像使用具体算法标签，忽略临时大类。至少两个不同未解决题才标记相关标签“建议练习”；一次多标签失败不是各知识点不掌握的证明。掌握分只是启发式训练参考。
- 排除已 AC、身份别名重复、需复核的标签和不可信来源链接。只有明确到期的复习题允许再次推荐已 AC 题。
- 优先安排两道巩固/复习、两道薄弱项/补题、一道进阶；缺项可由其他合适候选填充，主要标签最多两题。数量不足时少返回，不硬塞高难度题。进阶最多增加一个新具体标签。
- 排序初值：难度 40%、训练需求 25%、复习 15%、知识衔接 10%、新颖性 10%。距离评分复用 `training_logic.score_candidate`，先转换成本平台的相对难度步长；权重尚未经线上效果验证。
- 未知难度可以在候选不足时返回，但明确显示未知，不声称已匹配能力。没有本地题面也可推荐有可信原站链接的题；不在读取推荐时抓题面。
- 记录覆盖不足时提示可能出现尚未同步的已完成题；不把缺失记录当失败，不把提交时间差当解题耗时。

## 数据连接

读取现有 `problem_listing`、`submissions`、`submission_attempts`、`user_platform_sync_state`、`review_states`，只查询元数据和本人行为，不读取源码或题面正文。

默认从数据库所在目录下的 `labels/`（或 `TAG_DATA_ROOT`）读取已有 `Repository` / `TagManager.get_effective_tags_many()`，优先采用标签根目录同级的 `local_tag_management/overrides.jsonl`，其次使用根目录内的人工历史。覆盖后的空集合保持为空。不会修改词表、映射、预测或人工历史。

服务嵌入时可设置 `app.config['RECOMMENDATION_TAG_ROOT']`、`RECOMMENDATION_OVERRIDE_FILE`，或注入 `app.extensions['recommendation_label_provider']` 批量查询函数。`local_demo` 已连接其现有 `labels.views`。路径属于服务端配置，用户请求不能指定。

现有自动发布仅打包 `feat/`。发布前的 `tools/package_recommendation_resources.py` 从规范实验目录生成只含 Python 源码和三个固定词表/提示词资源的 `label_runtime/`，校验复制哈希；该生成目录已忽略，不包含任何用户数据。工作流已接入该步骤。独立手动部署 `feat/` 时也需先执行该脚本，目标目录必须不存在；本阶段没有发布或运行部署工作流。

没有持久标签时，只对原站标签做现有 CF 精确映射或词表 ID/中文名称的精确匹配，不生成 AI 标签。持久标签损坏或人工历史孤立时返回 503，不用原始标签冒充有效标签。

## 接口

| 方法 | 地址 | 用途 |
|---|---|---|
| GET | `/api/me/recommendations?platform=all&level=beginner&limit=5` | 保存并返回可审计的推荐批次 |
| GET | `/api/me/recommendation-profile?level=beginner` | 只读画像及覆盖情况 |
| POST | `/api/me/recommendations/feedback` | 保存当前用户对批次内题目的反馈，要求 CSRF |

`platform` 为 all/codeforces/atcoder/luogu，`level` 为 beginner/intermediate/advanced，`limit` 为 1–10。

反馈 JSON：

```json
{"recommendation_id":"<返回的64位摘要>","problem_key":"<返回的题目标识>","kind":"too_hard"}
```

`kind`：too_hard / too_easy / skip / useful。重复相同反馈幂等；修改反馈按操作序号排序，即使发生在同一秒。太难、跳过对该题冷却 7 天；近期难度反馈按不同题目计票、最多调整一个本平台难度步长。适合我记录为正面反馈，不声称已证明用户掌握。

用户身份取自会话；不能通过请求里的 QQ 查询其他人。批次过期后拒绝反馈。每次查询重新读取做题证据和有效标签，AC、新题、标签修正、反馈、到期时间边界或策略版本变化均重新生成；相同日期/输入重复查询稳定。每日按 UTC 分批，不受服务器本地时区影响。

## 新增数据库表

`recommendation_batches` 保存批次、生成/过期时间、画像摘要、题目及评分理由；`recommendation_feedback` 保存反馈。初始化是加表，不改现有业务表或真实标签数据。两表已加入账号注销私有数据清理。

本次开发只在临时 SQLite 中验证迁移；未迁移正在使用的数据库。正式启用时由现有服务启动初始化应用新表。表不会自动清理，部署前需按团队的数据保留政策安排归档/清理；本版不自动删除用户数据。

## 离线验收

在项目根目录使用已有 Python 环境：

```powershell
python -B -X utf8 -m unittest discover -s feat/api/tests -p 'test_recommendation_*.py'
Set-Location -LiteralPath '.\feat\web'
node --test tests/personal-recommendations.test.mjs
npm run build
```

测试使用合成题目、临时数据库和隔离人工历史，禁止网络；页面测试使用 Mock HTTP 响应，不能当成真实推荐效果证明。

后续先采集尝试率、完成率、难度反馈及多样性，再做按时间划分的离线评估；不得用未来 AC 记录生成历史画像，也不得用推荐分宣称推荐准确率。点击“开始做题”不等于实际开始解题，本版以已采集的提交记录判断尝试。
