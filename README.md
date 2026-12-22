<h1 align="center">ACM-Forever</h1>

**面向 CJLU ACM 队伍的算法训练与交流平台。**

在这里找题、跟进队内训练、观察算法运行过程、和队友交流题解。**代码在原在线评测平台（OJ）提交，本站同步刷题记录。**

[成员入门](#成员入门) · [本地运行](#本地运行) · [下载 Android 客户端](https://github.com/GiraffesLoveBeauty/ACM-Forever/releases/latest) · [开发与运维](#开发与运维)

![ACM-Forever 首页图编辑器，展示画布工具、图布局选择和 BFS 代码演示](docs/images/readme-home.png)

*首页可以编辑和导入图，再逐步播放 BFS 与 Dijkstra，联动展示正在执行的代码、搜索状态和路径结果。*

![ACM-Forever 论坛页面，展示互动图谱、话题分类、热门话题和帖子列表](docs/images/readme-community.png)

*论坛页展示本地浏览器回归测试生成的合成帖子。*

## 能做什么

| 功能 | 使用场景 |
| --- | --- |
| **题库与过题记录** | 浏览已收录的 Codeforces、AtCoder、洛谷和牛客题目，按平台、标签、难度或 AC 状态筛选；站内题面与样例可直接阅读。目录收录和个人通过记录分别维护，进度以本站已同步的数据为准。 |
| **算法可视化与图编辑** | 在首页拖动或新增节点、连接边、修改标签和权重，切换图布局，导入边表 / 邻接表 / 坐标等格式并导出 SVG 或 PNG；BFS 和 Dijkstra 根据当前编辑的图播放，联动显示代码行、节点状态、队列 / 候选距离与路径变化。 |
| **训练与推荐** | 使用每日挑战、训练任务和赛事复盘；个性化推荐结合平台、难度偏好和已同步的做题情况筛选候选题。管理员可查看逐题完成情况并导出训练任务 Excel。 |
| **论坛、Wiki 与个人战绩** | 发布题解或求助帖、查看审核进度和回复通知；在 Wiki 阅读知识点；个人中心按平台查看 AC 记录和做题日历。 |
| **成员管理与统计** | 成员可查看社区排行榜并维护个人资料；管理员可管理账号、平台数据和社区内容。 |

## 成员入门

1. 向队内管理员获取站点地址与账号。登录后，在 **个人中心** 检查个人资料、OJ 绑定和记录同步状态；AtCoder 支持成员自助绑定。
2. 从主导航进入 **题库**，或从个人中心打开今日训练、训练任务和赛事复盘。题目代码仍提交到原 OJ，站内提供题目目录、已同步记录和训练进度。
3. 同步平台记录后回站查看个人战绩和训练任务完成情况。实际记录范围取决于相应平台的数据与同步能力。

### 当前覆盖范围

- 题库平台包括 Codeforces、AtCoder、洛谷和牛客；管理员可在题库管理中按平台采集目录或补齐题面。题库中是否已有某场比赛或题目，以站内当前收录数据为准。
- 个人 AC、尝试记录和训练进度根据服务端已同步的数据展示。目录与成员记录分开更新，因此“已收录题数”不代表平台整场比赛的官方总题数。
- 个性化推荐和平台战绩卡可用数据受账号绑定、平台公开信息及同步覆盖范围影响。

第一次接到队内题单？参阅 [训练任务使用指南](docs/training-tasks/member.md)。

## 本地运行

以 **Windows PowerShell** 为例。需要 Git、Python 3.12、Node.js ≥ 22.13 和 pnpm 11.25.0。

```powershell
git clone https://github.com/GiraffesLoveBeauty/ACM-Forever.git
cd ACM-Forever

py -3.12 -m venv .venv
$python = (Resolve-Path .\.venv\Scripts\python.exe).Path
& $python -m pip install -r feat/api/requirements.txt
pnpm --dir feat/web install --frozen-lockfile
pnpm --dir feat/web build

$env:ACM_API_HOST = '127.0.0.1'
$env:ACM_API_PORT = '8088'
$env:ACM_DATABASE_PATH = 'feat/data/local-dev.sqlite3'
$env:ACM_WEBUI_SECRET_KEY = & $python -c "import secrets; print(secrets.token_urlsafe(48))"
& $python -m feat.api
```

浏览器打开 <http://127.0.0.1:8088>。首次运行会建立本地 SQLite 库，不包含正式站的账号和题目。要测试登录，可按 [API 服务说明](feat/api/README.md#数据库与部署) 初始化本地账号。按 `Ctrl+C` 停止服务。

- **修改前端**：保持 API 运行，另开终端执行 `pnpm --dir feat/web dev`，访问 <http://127.0.0.1:5173>。参见 [前端开发指南](feat/web/README.md)。
- **验收标签与翻译**：运行 [隔离演示](local_demo/README.md)，按文档生成合成题目，无需连接正式环境。

## 开发与运维

| 目录 | 职责 | 入口 |
| --- | --- | --- |
| [`feat/web/`](feat/web/) | Vue 3 + Vite Web 前端 | [前端开发](feat/web/README.md) |
| [`feat/api/`](feat/api/) | Python / Quart API、SQLite 数据访问与 Web 静态资源服务 | [API 文档](docs/api.md) |
| [`Android_APP/`](Android_APP/) | 原生 Android 客户端 | [构建与发布](docs/android-app.md) · [1.0.6 完整离线包](docs/android-v1.0.6-offline-bundle.md) · [1.0.5 业务连接兼容修复](docs/android-v1.0.5-business-connection.md) · [1.0.4 登录入口修复](docs/android-v1.0.4-login-origin.md) · [题单 XCPC 计分板](docs/android-xcpc-scoreboard.md) |
| [`tools/crawlers/`](tools/crawlers/) | 题目元数据、题面与样例采集 | [采集说明](docs/crawler-samples.md) |
| [`local_demo/`](local_demo/) · [`experiments/`](experiments/) | 算法标签与翻译实验、本地验收 | [交付说明](docs/algorithm-tagging-delivery.md) |

`feat/` 的变更合并到 `main` 后，[部署工作流](.github/workflows/sync-feat-to-server.yml) 会构建前端并同步应用。数据库、上传文件与环境配置应独立于代码部署目录。操作前请阅读 [部署与迁移](docs/public-server-deployment.md) 和 [备份与恢复](docs/backup-and-diagnostics.md)。

更多文档：[训练任务管理](docs/training-tasks/admin.md) · [android-xcpc-scoreboard.md（管理员题单计分板）](docs/android-xcpc-scoreboard.md) · [Wiki 维护](docs/wiki.md) · [浏览器回归测试](docs/browser-regression.md) · [全部工程文档与历史记录](docs/)。

## 参与贡献

欢迎通过 [Issues](https://github.com/GiraffesLoveBeauty/ACM-Forever/issues) 报告问题或讨论需求。开发请使用主题分支，通过 Pull Request 合并到 `main`，并在 PR 中说明变更范围、验证步骤和结果。不要提交业务数据库、环境密钥或签名文件。
