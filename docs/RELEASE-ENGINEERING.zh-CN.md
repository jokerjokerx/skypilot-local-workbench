# Linux 候选版发布门禁

此项目的 Linux 发行工具使用 glibc x86-64 上的已核对 .NET SDK 和五个固定 NuGet 包，在隔离工作目录中构建。只接受已审核的精确版本号，不会推测未来版本。构建不会自动从网络补依赖。

## 添加一个版本

1. 先完成实际用户流程及测试，按实更新程序集 `app/SkyPilot.LinuxDesk.csproj` 内的 Version、操作说明与 CHANGELOG。
2. 在 `dist-tools/linux_dist.py` 的唯一 `RELEASE_ORDER` 末尾登记**精确版本**；以 `has_feature(version, "首次出现的已审核版本")` 表达继承的门禁，避免把 0.9.10 当作字典序小于 0.9.9。
3. 新增网页模块时必须在项目 Content 和打包器 `WEB_ADDITIONS` 中逐项登记。未登记、缺失或多出的文件都会被拒绝。与前一版本同样的资源集合仍须重新生成字节哈希清单。新入口、模块引用和本机流程要有负向缺失用例，不只检查文件存在。
4. `RELEASE_DOCS` 为每个版本显式列出要继承的指南和新增说明；不能省略既有指南。对应测试及精确产物重解回归不可跳过。
5. 先逐文件审核仅有合成示例，保留依赖许可证说明；不要把凭据或个人任务记录放进源码、产物、测试或构建报告。源代码 ZIP 清单含 `.gitattributes`，以免 Git 平台默认行尾转换影响 Windows 与 Linux 检出字节。
6. 按 [官方固定输入和预检说明](BUILD-INPUTS.zh-CN.md) 准备本机 SDK 和离线包，先运行预检。使用独立手工核对的网页清单 SHA-256、固定 SDK 与本地包输入运行 `dist-tools/linux_dist.py package`，每次使用未占用标签、`--verify-release-tests`。不得跳过错的 pin 或不匹配样例。命令见 [工作流程和构建说明](CORE-WORKFLOWS.zh-CN.md)。
7. 准确区分已验收范围：实际重解二进制的回环 HTTP、两个启动入口、合成配置与页面/纯函数检查不等于线上模型、任意桌面应用或实体设备的实测。

## 回归与可复现性

`python3 -B dist-tools/tests/test_core_distribution.py` 验证累积版本继承、旧 UI 资产边界、未知版本拒绝，以及内层清单字节变化、错误的独立网页 pin、缺少测试等拒绝路径。

同一冻结源码、相同官方工具链和依赖、相同构建环境的 TAR SHA-256 应一致。重建旧版要用旧版的冻结源码和独立网页 pin，而不是只改新代码的版本号。比较新旧 TAR 文件之前确认二者 SHA-256 与字节数；发布包附带的清单不是代码签名，也不能代表未测试的设备或提供方。


审核后的源码 SHA256SUMS.txt 是**选定文件**清单，不需要将生成缓存、构建输出或个人文件列入。源码交付可执行：

```sh
: "${SOURCE_MANIFEST_PIN:?填写独立核对后的 SHA256SUMS.txt SHA-256}"
python3 -B dist-tools/source_bundle.py --source "$PWD" \
  --manifest-pin "$SOURCE_MANIFEST_PIN" --output /新的绝对路径/SkyPilot-source.zip
```

工具逐项核对审核清单，并只封存已确认的字节快照，重开 ZIP 检查，再安装到未存在的目标。任何未列入清单的文件不会进入 ZIP；已有 ZIP 不覆盖。


## 独立核对一对实际交付件（0.9.12 起）

可将源码 ZIP 和 Linux 运行 TAR 的独立外层 SHA-256 一并交给只读标准库验证器：

```sh
: "${SOURCE_ZIP_SHA:?填入源码 ZIP 独立确认的 SHA-256}"
: "${RUNTIME_TAR_SHA:?填入运行 TAR 独立确认的 SHA-256}"
python3 -B dist-tools/verify_release_pair.py /绝对路径/SkyPilot-source.zip \
  /绝对路径/SkyPilot-Linux-x64-v0.9.14.tar.gz \
  --source-sha256 "$SOURCE_ZIP_SHA" --runtime-sha256 "$RUNTIME_TAR_SHA" --version 0.9.14
```

工具读取真实归档，不解包到磁盘、不运行程序、不联网。核对内外哈希、版本、UI 清单、发布文档与素材、Linux 入口、许可证通知、运行包中相对文档链接和静态证明；有不一致直接拒绝。它核对的是**交付件配对与静态声明**，不是实机模型、浏览器或 Windows 验收。保留独立实际构建与浏览器测试报告。
