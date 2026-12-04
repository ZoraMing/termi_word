# Termi Word

在电脑上开一个小终端背单词。无需联网和注册，学习记录全部保存在本地，按记忆规律自动安排复习。

- 适合放在屏幕一角或工作间隙背几个词，全程键盘操作。
- 支持背单词、拼写练习、查词、打卡日历、自定义词表与字段映射。
- 内置 850 基础词表以及 CET4、CET6、IELTS 词书，开箱即用。

![演示](docs/assets/demo.gif)

## 下载与启动

| 操作系统 | 下载地址 |
|:---|:---|
| Windows | [termi_word_windows.zip](https://github.com/ZoraMing/termi_word/releases/latest/download/termi_word_windows.zip) |
| Mac | [termi_word_mac_arm64.tar.gz](https://github.com/ZoraMing/termi_word/releases/latest/download/termi_word_mac_arm64.tar.gz) |
| Linux | [termi_word_linux_amd64.tar.gz](https://github.com/ZoraMing/termi_word/releases/latest/download/termi_word_linux_amd64.tar.gz) |

- Windows：完整解压后双击运行 `termi-word.exe`（不要将 exe 单独移出文件夹）。
- Mac：解压后双击运行 `termi-word`。若提示无法验证开发者，在“系统设置 → 隐私与安全性”点击“仍要打开”，或在终端执行 `xattr -dr com.apple.quarantine <解压文件夹路径>`。
- Linux：

```bash
mkdir -p ~/termi_word
tar -xzf termi_word_linux_amd64.tar.gz -C ~/termi_word
~/termi_word/termi-word
```

<details>
<summary>可选：配置在任意终端输入 tw 快速启动（先固定好程序目录位置再配置）</summary>

Windows（在程序目录打开 PowerShell 执行）：

```powershell
Set-Content tw.cmd '@"%~dp0termi-word.exe" %*' -Encoding ascii
[Environment]::SetEnvironmentVariable("Path", [Environment]::GetEnvironmentVariable("Path", "User") + ";$PWD", "User")
```

Mac（zsh，进入解压后的文件夹执行）：

```bash
echo "alias tw='$PWD/termi-word'" >> ~/.zshrc && source ~/.zshrc
```

Linux（bash，按上方默认解压路径）：

```bash
cd ~/termi_word
echo "alias tw='$PWD/termi-word'" >> ~/.bashrc && source ~/.bashrc
```

</details>

## 使用说明

首页按数字键 `1`–`6` 进入对应功能（建议每日顺序：先 `2` 复习，再 `1` 学新词，最后 `3` 拼写）：

| 按键 | 功能 |
|:---|:---|
| 1 | 学习：学新单词，待复习词会穿插出现（约每 3 个复习词配 1 个新词） |
| 2 | 复习：只过一遍当天待复习的单词 |
| 3 | 拼写：看中文释义拼出单词 |
| 4 | 词表：浏览和搜索当前词书 |
| 5 | 日历：查看每日打卡记录，底部可直接调整每日数量 |
| 6 | 设置：调整每日数量（默认每轮新词 20、每日拼写 15）、切换或管理词书 |

### 背单词与复习

![背单词](docs/assets/study.gif)

程序采用 FSRS 记忆算法自动安排复习时间。按空格翻面查看释义与例句，按 `1`–`4` 打分（1 陌生 / 2 熟悉 / 3 记得 / 4 掌握），再按空格确认进入下一词。也可直接按 `1`–`4` 翻面并预选分数。过程中随时按 `f` 收藏、按 `s` 跳过、按 `t` 接 `y` 设为不再出现，按 `Esc` 回首页并自动保存进度。

### 拼写练习

![拼写](docs/assets/spelling.gif)

根据中文释义和音标输入单词，按 `Enter` 判对错并进入下一题，想不起来可按 `Tab` 提示下一个字母。拼错的词会重新安排复习。

### 全局查词

![查词](docs/assets/search.gif)

任意页面按 `Ctrl + /` 打开查词，输入字母实时筛选，`↑` `↓` 选择，`Enter` 锁定或解锁下方释义，按 `Ctrl + F` 只看收藏单词。

### 打卡日历与设置

![日历](docs/assets/calendar.png)
![设置](docs/assets/settings.png)

## 自定义词书

内置 `words`、`CET4`、`CET6`、`IELTS` 四本词书，可在“设置 → 词书与映射管理”中切换。支持导入自定义 CSV 词表：

1. 用 Excel 或 WPS 制作词表，保存为 **CSV UTF-8（逗号分隔）** 格式（否则无法读取中文）。
2. 将文件放入程序目录下的 `termi_data/imports/` 文件夹。
3. 进入“设置 → 词书与映射管理”，选中文件按 `Enter` 启用。

默认列名规范如下（`w` 为必填，其余可选，完整示例见 [termi_data/imports/words.csv](termi_data/imports/words.csv)）：

| 列名 | 含义 | 示例 |
|:---|:---|:---|
| w | 单词（必填） | come |
| zh | 中文释义 | 来,前来 |
| us | 音标 | /kʌm/ |
| en | 英文释义 | move toward the speaker or a place |
| c | 分类 / 词性 | op |
| core | 核心含义 | 朝说话者或目标靠近，让彼此距离变短。 |
| ex | 英文例句 | Come here when you're ready. |
| exz | 例句中文翻译 | 准备好了就过来。 |

- **列名不一致**：无需改表，在“词书与映射管理”中启用后，手动绑定“单词映射(w)”“中文映射(zh)”等对应列（缺失列选 `(未绑定)`），再执行“同步当前词书”即可。也可以在这里开关各个字段的页面展示。
- **修改词书内容**：直接编辑 `imports` 中的文件保存后，在“词书与映射管理”执行“同步当前词书”，已有学习进度会保留。

## 按键速查

在大多数页面按 `?` 可随时显示或隐藏底部的按键提示。

<details>
<summary>展开完整快捷键表</summary>

| 场景 | 按键 | 作用 |
|:---|:---|:---|
| 全局 | `Ctrl + /` | 打开查词 |
| 全局 | `Esc` | 返回上一页；首页连按两次退出 |
| 全局 | `Ctrl + Q` / `Ctrl + Z` / `Ctrl + C` | 退出程序（自动保存） |
| 全局 | `?` | 显示或隐藏底部按键提示 |
| 背词 / 复习 | `空格` / `Enter` | 翻面；确认分数并进入下一词 |
| 背词 / 复习 | `1` / `2` / `3` / `4` | 打分：陌生 / 熟悉 / 记得 / 掌握 |
| 背词 / 复习 | `s` / `f` / `t` | 跳过 / 收藏 / 不再出现（需按 `y` 确认） |
| 背词 / 复习 | `↑` / `↓` | 释义过长时滚动 |
| 拼写 | `Enter` / `Tab` | 判对错或下一题 / 提示下一个字母 |
| 查词 | `↑` `↓` / `Enter` / `Ctrl + F` | 选择或滚动 / 锁定详情 / 只看收藏 |

</details>

## 常见问题

<details>
<summary>学习记录存在哪里？如何备份或升级版本？</summary>

所有记录、设置与词书都在程序目录的 `termi_data` 文件夹中（`termi_word.sqlite3` 为进度和设置，`imports` 为词书）。

升级版本：在发布版程序中打开“设置 → 检查更新”，发现新版本后按 `y`，程序会自动下载、替换文件并重启，`termi_data` 会完整保留。也可以手动下载新版压缩包解压，再把旧目录的 `termi_data` 复制覆盖到新目录。备份或换电脑时，直接复制 `termi_data` 即可。

</details>

<details>
<summary>Windows 双击没反应、闪退或中文显示不对齐</summary>

请先确认已完整解压压缩包，且不要将 `termi-word.exe` 单独移出目录。内容放不下时拉大窗口或用 `↑` `↓` 滚动；Windows 10 若出现中文对齐异常，建议使用微软商店的“Windows 终端”运行。

</details>

## 进阶用法

<details>
<summary>将 JSON 词表转换为 CSV</summary>

需安装 Python 3 并下载 [scripts/convert_json.py](scripts/convert_json.py)，运行后输出到 `termi_data/imports/`：

```bash
python convert_json.py my_words.json D:\termi_word_windows\termi_data\imports\my_words.csv
```

支持对象数组、带 `words` 列表的对象、键值对及 JSON Lines，自动识别 `word`、`headWord`、`translation`、`meaning`、`phonetic`、`example` 等常见字段（可在脚本顶部 `FIELD_MAP` 扩展）。

</details>

<details>
<summary>从源码运行和打包</summary>

见 [docs/development.md](docs/development.md)。

</details>
