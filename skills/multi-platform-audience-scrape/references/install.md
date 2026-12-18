# 在其他客户端试用

可以让能操作本机文件和终端的客户端直接读取本技能的 `SKILL.md`。若希望客户端自动发现技能，先在客户端确认它扫描哪个目录。脚本只复制本地 Skill，不注册插件、不安装 Python 依赖。不同版本的客户端能否自动发现，请在本机验证。

## 预览再复制

在**希望使用技能的项目根目录**打开终端。以下命令假设这里正好有解压后的 `skills` 目录。若解压在别处，将脚本参数替换为原脚本的绝对路径并保留引号。

```shell
python "skills/multi-platform-audience-scrape/scripts/install_platform.py" --list
python "skills/multi-platform-audience-scrape/scripts/install_platform.py" --target dsh-project
```

可用的预设包括 DSH 项目的 `dsh-project`（`.dsh/skills`）和 Codex 项目的 `codex-project`（`.agents/skills`）。预设均以终端当前目录为基准。若客户端使用别的位置，将 `--target dsh-project` 换成 `--dest "本机实际技能父目录"`。脚本会在父目录下新建 `multi-platform-audience-scrape`。

核对预览位置后，在同一条命令末尾加 `--apply` 才会写入。若目标已存在，脚本会停止，不删除或覆盖任何旧文件。若预览路径含用户名，请勿转发原始终端截图。

## 确认生效

打开对应项目，在客户端核对技能名称和来源路径。可要求客户端「使用 multi-platform-audience-scrape 运行离线演示，不登录、不联网」。若未识别，先核对是否多套了一层目录，技能文件应位于所选父目录下的 `multi-platform-audience-scrape/SKILL.md`。仍未识别可直接读取这个文件。

撤销时将此次新建的技能子目录移到扫描范围外。不要移动整个技能父目录。

## Windows 恢复步骤

如果 WorkBuddy 升级后提示找不到 Python、`No Python at ...` 或 `ModuleNotFoundError`，先确认客户端选用了哪个解释器。升级后终端的默认 Python 可能改变，旧虚拟环境依赖的基础 Python 也可能已被移走。遇到平台登录或验证提示时，重装依赖通常帮不上忙。

### 先用现有环境离线复查

在解压目录中包含 `先读我.txt` 的文件夹打开 PowerShell。以下命令只检查本机环境，不会登录平台或安装依赖。若你已另建虚拟环境，将 `$py` 改成该环境的解释器。仅运行自己创建或信任的环境。

```powershell
$skill = ".\skills\multi-platform-audience-scrape"
$py = ".\.venv\Scripts\python.exe"
Test-Path -LiteralPath $py -PathType Leaf
& $py --version
& $py -m pip check
& $py "$skill\scripts\doctor.py" --strict
```

- 如果文件不存在或解释器无法启动，跳到下一节。旧路径失效时，诊断脚本本身也无法启动。
- 如果上述检查通过，而客户端直接使用 `python` 却报导入错误，请让客户端在同一工作目录使用 `$py` 指向的解释器执行所有步骤，包括登录、采集和导出。新开终端后重新设置变量。无需改全局 PATH。
- 如果能启动但导入失败，检查 `doctor.py` 显示的模块、版本记录及错误类型。即使 `pip check` 通过，也可能缺少整个包。可在下面的新环境中复查。仅浏览器、数据库或可写目录异常时，按对应提示处理。

### 旧环境无法使用时另建环境

先确认电脑上有可用的独立 Python。以下示例使用 Windows 的 `py -3`，如未安装启动器，可改用已确认可用的 `python`。建议选择 Python 3.12 或 3.13。新目录已存在时换一个空闲名称，保留旧环境、任务数据库和专用浏览器目录。

```powershell
$skill = ".\skills\multi-platform-audience-scrape"
$new = ".\.venv-recovery"
$py = $null
if (Test-Path -LiteralPath $new) {
    throw "请换一个新的环境目录名"
} else {
    py -3 -m venv $new
    if ($LASTEXITCODE -ne 0) { throw "创建失败，请检查基础 Python" }
    $py = "$new\Scripts\python.exe"
    & $py --version
}
```

确认允许从软件源下载依赖后，再在同一窗口执行下面的命令。安装范围仅限刚创建的环境。

```powershell
& $py -m pip install -r "$skill\requirements.txt"
& $py -m pip check
& $py "$skill\scripts\doctor.py" --strict
```

检查通过后，明确告诉客户端「本项目使用新环境中的 Python，所有脚本都用这个解释器执行」。若使用 `.venv-recovery`，诊断可能继续显示未使用旧的 `.venv`，这条提示不影响退出码。转发反馈时只保留 Python 版本、失败模块、错误类型和退出码，省去完整路径、账号和日志。
