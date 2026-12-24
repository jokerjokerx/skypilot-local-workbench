# Linux 从源码构建：先检查，再编译

已发布的自包含 Linux 运行包**不需要你安装 SDK、Node 或 NuGet**。这份说明仅供从源码自行构建的开发者。构建脚本不自动联网、下载、安装依赖或修改系统网络。

## 固定环境

- x86-64、glibc Linux 普通用户；不要用 root。运行器没有在 ARM、Alpine/musl 或任意其他发行版验收。
- Python 3.10+（建议 3.12）、GNU readelf/binutils、Node.js 20 或更高的稳定版（本轮使用固定 SDK 与 Linux 本机 Node 环境）。
- .NET SDK **10.0.405**（含 10.0.16 的 Microsoft.NETCore.App 与 Microsoft.AspNetCore.App 运行时）。
- 构建工作目录至少剩余 1 GiB 空间。最终复制交付件所在文件系统另检查至少 128 MiB；实际构建如遇空间继续下降仍可失败。本机构建约数百 MiB；保留多个重解包或测试环境时需要更多。
- 完整发行验收要求现有执行环境只暴露启用的回环接口。请使用已有受控、只回环的开发环境；脚本不会更改宿主机接口、路由或代理来制造绿灯。

### 官方固定输入

从 Microsoft [官方 10.0 发布元数据](https://dotnetcli.blob.core.windows.net/dotnet/release-metadata/10.0/releases.json) 查找 SDK 10.0.405 的 linux-x64 项。该版的[官方 SDK 归档](https://builds.dotnet.microsoft.com/dotnet/Sdk/10.0.405/dotnet-sdk-10.0.405-linux-x64.tar.gz) SHA-512 是：

```
04194d97c08e371b9a91fa0617ad23dc6b228d3f7c776201c01af1433d569f95f3f30c88c6617c3bbc70f54eb8b4c4333a8b02bdb3ec80fb684dce54e2a37da5
```

请在解包官方归档之前自行核对摘要；设置 `SKYPILOT_SDK_DIR` 为完成解包的 SDK 目录绝对路径。预检会检查选定 SDK 的精确版本号，并独立比较运行时资产字节；它不代替 SDK 归档的完整来源核对。

以下五个官方 NuGet 原包应预先放在独立的本机目录中（不解压，不改名，不多放其他包）。把该目录的**绝对路径**设为 `SKYPILOT_OFFLINE_INPUT_DIR`。

| 文件 | 精确 SHA-256 |
| --- | --- |
| [microsoft.netcore.app.runtime.linux-x64.10.0.16.nupkg](https://api.nuget.org/v3-flatcontainer/microsoft.netcore.app.runtime.linux-x64/10.0.16/microsoft.netcore.app.runtime.linux-x64.10.0.16.nupkg) | `6a811607ee89e2927046bf0786cf8c8d0acbb884dbd2a6606cac3ad6f0ba234d` |
| [microsoft.aspnetcore.app.runtime.linux-x64.10.0.16.nupkg](https://api.nuget.org/v3-flatcontainer/microsoft.aspnetcore.app.runtime.linux-x64/10.0.16/microsoft.aspnetcore.app.runtime.linux-x64.10.0.16.nupkg) | `644130a97cbfdd3994d37c8bd5fa692200ffb700c72e26093ea94d45a246fd99` |
| [documentformat.openxml.3.5.1.nupkg](https://api.nuget.org/v3-flatcontainer/documentformat.openxml/3.5.1/documentformat.openxml.3.5.1.nupkg) | `71375a11a53eeb554005477ce6ca127909aebed474900e92298360b49a68307f` |
| [documentformat.openxml.framework.3.5.1.nupkg](https://api.nuget.org/v3-flatcontainer/documentformat.openxml.framework/3.5.1/documentformat.openxml.framework.3.5.1.nupkg) | `d317d974986a90d8f6de1832a48fb1052d771ea475a37a2f4e3be85c497fa9c5` |
| [system.io.packaging.10.0.16.nupkg](https://api.nuget.org/v3-flatcontainer/system.io.packaging/10.0.16/system.io.packaging.10.0.16.nupkg) | `234bb27393fdb480bd6bb7c4a8b50f35f1c7d1f6d7c035a6923919fbbde2869c` |

这些软件包有各自的上游版权和通知。见 [项目中的第三方依赖说明](../THIRD-PARTY.md)。源码包、运行包的通知路径不同；无需额外购买 API 或准备业务文件。

## 预检、构建、独立验收

在源码根目录、上述输入已由你准备和验证之后运行：

```sh
export SKYPILOT_SDK_DIR=/你的固定SDK目录
export SKYPILOT_OFFLINE_INPUT_DIR=/你的五个NuGet原包目录
python3 -B dist-tools/linux_dist.py preflight
```

若要用 `--tmp-build` 的发行构建选项，同时传给预检，使预检核对相同的临时文件系统；若 /tmp 空间不足而当前源码所在工作区充足，可在预检和实际 package 命令均不使用此选项，改用正常工作区构建。不要降低阈值。预检会短时收发一个自有 127.0.0.1 临时 TCP 连接中的单字节，立即关闭；启动已选 SDK、GNU readelf 和 Node 的版本检查命令，但不编译应用、不运行应用或浏览器、不修改网络、没有 provider 请求。临时检查的 HOME 是独立的新目录。

`BLOCKED` 就是未满足前置条件，先按具体信息修正。不会开始昂贵的实际构建，不要为了通过而篡改独立 pin、跳过必要测试、切换不受支持的 SDK 或把网络测试当作通过。
`PREREQUISITES_ONLY` 只是通过输入和环境检查，不是可运行成品、UI、Windows 或真实模型验收。下一步仍应按 [完整构建与工作流程说明](CORE-WORKFLOWS.zh-CN.md#从源码构建) 执行具有独立网页清单 SHA-256 和重解测试的构建命令；构建开始前自动再检查这些前置条件，打包时仍独立核对运行时字节、原始许可证和精确的资产/页内容哈希。最后需用实际输出和独立测试结果判断。
