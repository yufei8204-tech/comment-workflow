# Comment Workflow · 评论数据采集工作流

**0.3.6-rc.2 · 公开测试版**　[快速上手](先读我.txt) · [平台差异](skills/multi-platform-audience-scrape/references/platforms.md) · [排查问题](skills/multi-platform-audience-scrape/references/pitfalls.md)

在本机收集经授权的公开评论，按平台和记录 ID 去重，检查空值、重复文本及任务完成情况，把可核对的明细和汇总导出为 Excel。既可以用 Python 运行，也可以让支持本地文件和终端的 AI 助手读取 [SKILL.md](skills/multi-platform-audience-scrape/SKILL.md)。

项目包含抖音、微博、B 站、知乎、小红书、快手、今日头条和百度贴吧的适配代码。可用性取决于页面版本、登录状态和访问权限。请仅在允许自动访问且有权处理数据的范围内使用。

## 从离线演示开始

下载并完整解压仓库，在包含本说明的目录打开终端。建议使用 Python 3.12。此步骤无需账号、浏览器或第三方依赖。

~~~sh
python skills/multi-platform-audience-scrape/scripts/demo.py
~~~

演示会在 `demo-output` 下新建独立目录。预期结果为 3 条合成内容，其中完成、待处理、失败各 1 条，共有 4 条模拟评论和 1 组重复文本。样例中的失败状态用于检查统计是否正确。

| 输出 | 可以检查什么 |
| --- | --- |
| `scrape.db` | 内容、评论和处理状态 |
| `quality.json` | 计数、重复、缺失和异常 |
| `明细.xlsx` 与 `汇总.xlsx` | 当前解释器已安装 openpyxl 时生成，演示会校验工作表和行数 |

更习惯使用 AI 助手的话，可以直接发送这句话。

> 请读取当前目录的 skills/multi-platform-audience-scrape/SKILL.md，执行离线演示，告诉我实际质检结果和输出目录。不要登录、采集或自动安装依赖。

合成演示脚本仅在本机运行。AI 客户端本身可能使用网络，运行真实任务前请核对客户端的数据处理设置。

## 用自己的任务试一次

这部分是可选的。先选一个允许自动访问且你有权处理数据的平台，限定关键词和小样本范围。需用你自己的电脑、账号和 Chrome、Edge 或 Chromium。网页变化、登录状态、访问权限都会影响结果。不同客户端、不同平台的真实采集仍需各自验证。

1. 从本目录创建独立 Python 环境。只有装依赖时才需要连接软件源。后续命令始终用这个环境里的 Python。若已在可用环境中，无需重复安装。
2. 按下列示例发起任务，将平台和主题换成自己有权使用的内容。AI 会先检查环境，再打开试用专用窗口等待你登录。只在平台自己的页面操作，不向 AI 或作者提供任何密码、验证码或登录信息。
3. 确认登录后在原对话说「已登录」。如遇验证、访问限制或账号异常，暂停该平台。试用后请自行退出专用窗口内的账号并关闭窗口。

> 请读 skills/multi-platform-audience-scrape/SKILL.md，在我确认允许的 B 站范围内，以“图书馆无障碍”为关键词试 2 条内容，每条目标 5 条评论，最多运行 5 分钟。单独建目录，收到我回复已登录后再开始。请说明实际拿到几条和停止原因。

Windows PowerShell

~~~powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r skills/multi-platform-audience-scrape/requirements.txt
.\.venv\Scripts\python.exe skills/multi-platform-audience-scrape/scripts/doctor.py --strict
~~~

macOS 或 Linux

~~~sh
python3 -m venv .venv
.venv/bin/python -m pip install -r skills/multi-platform-audience-scrape/requirements.txt
.venv/bin/python skills/multi-platform-audience-scrape/scripts/doctor.py --strict
~~~

如只需演示 Excel，可在已创建的虚拟环境里用该环境的 Python 执行 `-m pip install openpyxl==3.1.5`，再用同一解释器运行演示。环境安装失败时记录报错类型即可，无需修改全局设置。

## 从 rc.1 继续原任务

将新包解压到独立目录，用新目录里的 `skills/multi-platform-audience-scrape/scripts/run.py --version` 确认是 `0.3.6-rc.2`。命令前加当前环境的 Python。可从新包运行脚本，继续使用原任务专用的 `SCRAPE_DATA_DIR`，不要覆盖数据库。仅重测上次中断的平台时，保持原关键词和累计目标。若目录含多个任务请先分清计数范围。

本版将短暂登录跳转和实际登录要求分开处理。自然恢复后继续，持续登录页、明确验证码、HTTP 拒绝和临时限流分别记录。见[停站诊断](skills/multi-platform-audience-scrape/references/pitfalls.md)和 [WorkBuddy 升级后的环境修复](skills/multi-platform-audience-scrape/references/install.md)。

## 进阶使用与排障

- [进阶选项与迁移](skills/multi-platform-audience-scrape/references/advanced.md) 说明字段保存、旧库导出、浏览器目录和等待策略。默认 10 分钟的任务无法等完首次 15 分钟的冷却。临时限流可显式选择等待，验证和访问拒绝仍需暂停。旧版外部调试地址不再兼容。
- [平台说明](skills/multi-platform-audience-scrape/references/platforms.md) 和 [常见问题](skills/multi-platform-audience-scrape/references/pitfalls.md) 记录标题异常、字段差异和零评论排查方法。
- [网络检查](skills/multi-platform-audience-scrape/references/network.md) 默认离线。[跨客户端安装](skills/multi-platform-audience-scrape/references/install.md) 默认预览，不覆盖同名目录。
- [核验流程](skills/multi-platform-audience-scrape/references/playbook.md) 说明如何区分新增量、数据库总量和可用样本。

离线演示通过只说明本机能处理合成样例。严格环境检查通过后，仍须分别验证客户端能否加载、账号能否访问、平台返回的数据是否正确。试用后在原对话说「生成试用反馈」，核对摘要后手动转发即可。

## 文件与隐私

- 保留 8 个平台的适配代码。以实际运行结果为准。登录检查只看登录迹象，无法证明权限或采集完整性。按平台与记录 ID 去重。相同文字仍可能是不同评论。
- 新记录默认不保存作者、昵称和平台展示的属地。两份 Excel 默认也不展示这些专用字段，读取旧库时同样适用。正文不会自动匿名化。合成样例使用虚构的占位信息。评论正文、标题、链接、数据库、日志和浏览器目录仍可能包含敏感信息，请勿转发。
- 独立浏览器会保存登录状态。Windows 目录为 `%LOCALAPPDATA%\comment-data-collection-workflow\trial-browser`，macOS 为 `~/Library/Application Support/comment-data-collection-workflow/trial-browser`，Linux 为 `~/.local/share/comment-data-collection-workflow/trial-browser`。移除解压包不会自动清除此目录。清理前退出并关闭试用浏览器，核对只处理本次专用目录。
- 无需全局安装。可直接按路径读技能。若使用客户端的本地技能目录，复制完整的 `skills/multi-platform-audience-scrape` 子目录并保留同级资源，避免覆盖同名旧版本。插件入口与直接读取任选一种，插件能否导入请以本机客户端为准。

## 反馈问题

在原对话输入「生成试用反馈」，核对并删去私人信息后，可将必要部分贴到仓库的 Issues。请说明版本、操作系统、Python 版本、复现步骤、预期结果和实际结果。若任务暂停，可提供平台代号、搜索或评论阶段、诊断码和固定命中项。请勿提交真实样本、完整日志、浏览器资料或含参数的链接。

## 项目来源与许可

工作流最初用于解决调研中的重复劳动，参考了 [Scrapling](https://github.com/D4Vinci/Scrapling) 等开源项目。运行时使用的依赖及上游声明详见 [组件与来源](skills/multi-platform-audience-scrape/THIRD_PARTY_NOTICES.md)。

本项目原创部分采用 [MIT](LICENSE) 许可。第三方材料仍适用各自的许可。
