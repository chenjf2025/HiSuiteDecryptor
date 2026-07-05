# HiSuite Backup Decryptor

华为手机助手 (HiSuite) `.enc` 备份文件批量解密 GUI 工具. 基于开源 [kobackupdec](https://github.com/RealityNet/kobackupdec).

## 特性

- **GUI 操作**: tkinter 原生窗口 (无需额外依赖)
- **一键安装依赖**: 首次启动自动 `git clone` + `pip install`
- **批量解密**: 整目录递归, 把 `kobackupdec.py -e -vv password src dst` 包成按钮
- **实时日志**: stdout 实时推到 UI, 不卡顿
- **跨平台**: macOS / Windows / Linux 都能跑

## 在 Mac 上跑

双击 `bin/run.command`, 或在终端:

```bash
cd ~/Projects/HiSuiteDecryptor
./bin/run.command
```

## 在 Windows 上跑

双击 `bin/run.bat`, 或:

```cmd
cd C:\Projects\HiSuiteDecryptor
bin\run.bat
```

## 用法

1. 启动 GUI
2. [浏览] 选你的 HiSuite 备份目录 (含 `.enc` + `info.xml`)
3. 输入加密密码 (HiSuite 设置的备份密码)
4. 输出目录自动算为 `<备份父目录>/<原名>_decrypted/`, 可改
5. 默认勾上 `-e` 自动解包 `.tar` (含微信 SQLite 数据库等), 可取消
6. 点 [开始解密]
7. 解密完点 [打开输出目录]

## 工程结构

```
HiSuiteDecryptor/
├── README.md                      本文件
├── requirements.txt               工程自身依赖 (空, tkinter 标准库)
├── src/
│   ├── __init__.py                Python 包标识
│   ├── main_gui.py                tkinter 主窗口 + 入口
│   ├── decrypt_worker.py          子进程跑 kobackupdec
│   └── setup_kobackupdec.py       首启动自动 git clone + pip install
├── bin/
│   ├── run.command                Mac 启动脚本 (双击)
│   └── run.bat                    Windows 启动脚本 (双击)
└── kobackupdec/                   首次启动自动克隆, 不在仓库内
```

## 依赖

| 依赖 | 状态 |
|------|------|
| Python 3.10+ (Tk 8.6+/9.0) | **必须装** brew python-tk@3.13 (系统 Python 3.9 Tk 8.5 太老, 跟 macOS 26+ 不兼容, 会黑屏) |
| git | Mac 装 Xcode CLT (xcode-select --install), Windows 装 Git for Windows, Linux apt/yum 装 |
| pycryptodome 等 | 首次启动自动 `pip install -r kobackupdec/requirements.txt` |
| tkinter | Mac brew python-tk@3.13 自带 Tk 9.0.3, Win Python 自带, Linux `apt install python3-tk` |

### Mac 用户第一次跑的步骤

```bash
# 1. 装 brew python-tk@3.13 (run.command 自动探测到这个就 OK)
brew install python-tk@3.13

# 2. 启动
cd ~/Projects/HiSuiteDecryptor
./bin/run.command
```

如果只看到黑色不可操作窗口 = Tk 版本太老, 装上面那个包就行.

## 验证

```bash
cd ~/Projects/HiSuiteDecryptor
# 1. 静态语法
python3 -m py_compile src/main_gui.py src/decrypt_worker.py src/setup_kobackupdec.py
echo "OK 语法通过"

# 2. UI 启动 (会自动弹窗, Ctrl+C 关掉)
timeout 5 python3 src/main_gui.py || echo "(timeout 关掉属正常)"

# 3. 只跑 setup 看依赖是否装上
python3 src/setup_kobackupdec.py
```

## 常见问题

### 1. 备份密码忘了怎么办?

AES 加密暴力破解不现实, 真的没密码就没救. 必须找回 HiSuite 当时设置的密码.

### 2. 找不到 .enc 文件?

- 确认选的是**根目录** (含 `info.xml` 和 `backupinfo.ini`)
- 部分备份是分卷的, 选外层那个 `HUAWEI_2024-XX-XX` 总目录

### 3. 微信数据在哪?

解密后 `apps/<包名>/com.tencent.mm/MicroMsg/<32位hex>/` 里有 `EnMicroMsg.db`,
**用 DB Browser for SQLite 打开 + 输入微信 IMEI 等四要素才能解密里面的数据** (这是微信本身的第二层加密, 本工具只解到华为层).

### 4. 解密完打不开照片?

部分 jpg 是 `tar` 包过的, -e 选项会自动解. 取消勾选的话会拿到 `.tar` 手动 `tar -xf` 也行.

### 5. 取消按钮无反应?

`terminate()` 后子进程不会立刻退出, 留 3-5s 等它 graceful shutdown, 再点一次会强制 SIGKILL (Tk 框架限制, 不完美).

## 安全注意

- 密码字段以 `show="*"` 隐藏, 但**明文存在内存中**, 小心内存 dump 攻击
- 不会上传密码/文件到任何服务器, 纯本地
- 解密输出建议放在**加密硬盘**或**外接 USB**

## 反馈

老板您跑一下, 有报错截屏给我, 我直接改.
