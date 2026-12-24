# 0.8.0：用 AI 整理一份交班记录

使用 0.9.1 起提供的会话模型设置或本机朗读，或要处理图片和语音？请看[新版个人工作流程](CORE-WORKFLOWS.zh-CN.md)。要在 0.9.4 检查本机听写，或用虚构提醒测试已配置的模型？见[首次使用说明](DICTATION-AND-MODEL-CHECK.zh-CN.md)。0.9.8 的 Chat Completions／Responses 设置见[协议与目的地址](PROVIDER-PROTOCOLS.zh-CN.md)。以下保留 0.8.0 的文字模型操作与构建方法。

**0.7.1 运行包没有 AI 面板。** 本文只适用于 0.8.0 候选版的 glibc Linux x86-64 运行包。程序在本机浏览器打开；模型在哪儿运行，取决于启动方式。联网模式是请求你配置的服务，不是把模型安装在电脑里。

## 三种启动方式

从运行包解压后的 `SkyPilot-Linux-x64/` 目录，用普通用户的 Bash 终端运行，不需要 sudo：

1. **只用本地工具：** 不配置模型，运行 `./run-skypilot --open`。可整理文件、对比草稿和导出，不向模型发请求。
2. **没有 Key，先试流程：** 运行 `SKYPILOT_AI_MODE=mock ./run-skypilot --open`。用内置虚构交班记录走通核对、确认、返回、导出。模拟只产生固定规则建议，**不是**远程模型，也不能证明模型质量。
3. **要真实 AI：** 使用你自己选定、已获准接收这些文字的 HTTPS 服务。需要其 **Chat Completions 兼容接口**、已开通的精确 **model ID**、该服务的 **API Key**。浏览器不需要 Key；不要把 Key 写进聊天、任务、原文或项目文件。以下指令只在子终端保存设置；密钥不回显，也不进入命令历史：

```bash
(
  set +x
  read -r -p '服务的 HTTPS 基址（不是网页或完整 completions 地址）：' SKYPILOT_AI_BASE_URL
  read -r -p '服务返回的精确模型 ID：' SKYPILOT_AI_MODEL
  read -r -s -p 'API Key（输入不显示）：' SKYPILOT_AI_API_KEY; printf '\n'
  export SKYPILOT_AI_MODE=remote SKYPILOT_AI_BASE_URL SKYPILOT_AI_MODEL SKYPILOT_AI_API_KEY
  exec ./run-skypilot --open
)
```

例如，仅作地址格式说明：`https://provider.example` 对应 `/v1/chat/completions`；`https://provider.example/v1` 对应同一接口。若提供方要求自定义前缀，就填它公布的 API 前缀，例如 `https://provider.example/compatible/v1`。不要填写最后的 `/chat/completions`，也不要在地址里放账号密码、查询参数或片段。`.example` 是示例域名，不能用于实际调用。**不需另外购买 API** 才能使用本机工具或模拟。

## 从记录得到能核对的待办

1. 打开「AI 工作助手」。先看模式；在线时核对目的地主机和 model ID。服务端不会自动验证账户余额或模型权限；看见配置不等于已经连通。
2. 点「填入虚构交班示例」，或手动输入**任务**和**这次使用的原文**。也可以先在文本工具打开笔记，再主动送入助手。例：任务写「列出负责人和待办，没有明确截止时间的，写待确认」；原文写「周二例会：小陈核对附件；封面完成后交小林复核，日期未定。」目录列表、其他文件或活动窗口不会被自动附带。
3. 点「核对本次内容」，逐字检查任务、原文和目的地。只有再次确认才发送；默认和模拟不向外发送。线上模式的提供方能收到这段文字，是否计费按你的服务套餐。
4. 模型可能误读负责人、日期和数量。对照原文确认，再自行复制建议或下载新 TXT；不会自动执行待办、修改文档或发送消息。下载文件由浏览器管理。
5. 放弃未发送的请求可取消；已发出的文字、已复制的结果和已下载的文件不能由「停止并清空」收回。终端 **Ctrl+C** 关闭服务；仅关浏览器不会停止服务。

## 故障判断

- **没看到 AI 工作助手：** 先在「入门指南 → 查看本机运行状态」检查版本。旧版不会因设置 Key 而增加面板。
- **配置后仍未启用：** 检查模式是否为小写 `remote`、三个配置是否完整；停止旧服务，在输入这些变量的终端启动，再打开新地址。仅刷新旧地址不会重新加载环境。
- **显示在线配置，但生成失败：** 不要把 Key 或完整请求发给别人。先按提供方文档核对 HTTPS 基址、接口类型、模型 ID 与账号权限。网络失败、服务拒绝或返回空文本不算生成成功。可切到 mock 验证本地界面，但不能用它代替真实连通结果。
- **要操作其他应用：** 此版只做显式提交的文字协助以及已有本地工具，不抓取整屏或打开的文档，不进行语音输入，也不提供跨应用鼠标、键盘或命令执行。系统应用菜单默认继承的环境可能不同；联网模式建议直接用上面的终端方式启动。

## 从源码构建

需要 glibc Linux x86-64、固定 .NET SDK 10.0.405（运行时 10.0.16）、Python 3、Node、GNU readelf；打包验收环境只允许回环网络。按照 `dist-tools/linux_dist.py` 中 `PINS`、`APP_PACKAGE_PINS` 的**精确版本和 SHA-256**，将五个原始 NuGet 包放在 `dist-tools/input/`。设置 `SKYPILOT_SDK_DIR` 为 SDK 目录，先运行 `python3 -B dist-tools/linux_dist.py pin`。从源码根目录，在已核实网页清单 SHA-256 后运行：

```bash
# UI_PIN 为与发行记录独立核对过的 WEB-v080-SHA256SUMS.txt 的 64 位十六进制 SHA-256
: "${UI_PIN:?Set the independently verified web-manifest SHA-256 first}"
python3 -B dist-tools/linux_dist.py package \
  --source "$PWD" --label local-ai-v080 --version 0.8.0 \
  --web-manifest "$PWD/dist-tools/WEB-v080-SHA256SUMS.txt" --web-pin "$UI_PIN" \
  --tmp-build --verify-release-tests
```

独立目录下的运行包、验证记录和校验清单在 `dist-tools/runs/local-ai-v080/`；不接受覆写已有标签。此构建不调用线上模型。运行包通过静态检查、离线模拟或回环测试，不等于在任意桌面、模型平台或真实账户验证过。
