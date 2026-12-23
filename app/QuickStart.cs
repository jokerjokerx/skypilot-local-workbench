using System.Text;
using SkyPilot.Daily.Desktop;

namespace SkyPilot.Daily.Guide;

// Read-only, deliberately independent from the authenticated workbench. No token, JS,
// storage, probes, chosen files or user input is read. The sample is fixed release data.
internal static class QuickStart
{
    const string Sample = "整理会议记录\n核对附件\n整理会议记录\n";
    const string Name = "SkyPilot-练习便笺.txt";
    const string Top = """
<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="referrer" content="no-referrer">
""";
    const string Base = """
  <link rel="stylesheet" href="/styles.css">
</head>
<body>
  <a class="skip" href="#content">跳到正文</a>
  <header class="topbar"><div class="shell topbar-inner"><span class="brand">SkyPilot <small>本机使用指南</small></span></div></header>
  <main class="shell" id="content">
""";
    const string HelpBody = """
    <div class="intro"><div><p class="eyebrow">第一次使用</p><h1>先用一张练习便笺</h1>
      <p class="lede">不用自己的文件或模型账号，走一遍“找文件 → 看内容 → 整理文字”。原工作台和其中的草稿不会因打开帮助而刷新。</p></div></div>
    <section class="card setup" aria-labelledby="learn"><h2 id="learn">三步练习</h2>
      <ol>
        <li><strong>拿到样例。</strong> <a href="/guide/example.txt" download>下载合成便笺（TXT）</a>。这是随程序提供的三行文字，其中第一行和第三行相同。</li>
        <li><strong>从文件转到文字。</strong> 回到原工作台，展开“查找文件”，点“选择文件”，选择刚下载的便笺。点文件名看到正文，再点“送到文本工具（原文 A）”。若 A 或 B 已有草稿，不会被覆盖；保留草稿，换个空白工作台再试。</li>
        <li><strong>核对结果。</strong> 确认“处理方式”是“去掉完全重复的行”，点“处理文本”。应得到下面两行；原便笺仍然是三行。</li>
      </ol>
      <pre aria-label="示例预期结果">整理会议记录
核对附件
</pre>
    </section>
    <section class="card setup" aria-labelledby="next"><h2 id="next">转到自己的日常任务</h2>
      <ul>
        <li>查重时先选一个目录；只有点“检查完全重复”才开始检查。分组不会修改或删除文件。</li>
        <li>核对库存表可先用解压目录中 examples 文件夹里的合成 .xlsx；确认导出才会下载新的筛选结果表，不回写原表。</li>
        <li>在工作台页面内按 Ctrl+K 找工具。它不是系统级快捷键；窗口预览也不接管其他应用的键盘和鼠标。</li>
      </ul>
    </section>
    <section class="card setup" aria-labelledby="qh"><h2 id="qh">遇到问题</h2>
      <p>启动后没有弹窗？复制启动终端显示的本机地址，用同一台 Linux 电脑上的浏览器打开；使用期间保留终端。服务重启后请用新的地址。</p>
      <p><a href="/guide/status">查看本机运行状态</a>。只报告当前程序的版本和应用启动入口状态，不读取文件、剪贴板或窗口。</p>
      <p>“停止并清空”会请求本机服务取消待处理任务，以服务端回执为准，不是退出程序。当前页清空，并通知同一浏览器配置内可通信的工作台标签；其他浏览器、不同配置或隔离窗口中的草稿请分别清空。输入法组合中或任务面板已打开时，Esc 不触发停止；要结束本机服务，在启动终端按 Ctrl+C。已经下载的便笺或复制到剪贴板的内容不会被撤回。</p>
    </section>
    <p>继续刚才的任务，请切回原工作台标签。单独打开了帮助？<a href="/" target="_blank" rel="noopener noreferrer">另开工作台首页（新标签页）</a>。</p>
""";
    static string StatusBody()
    {
        var v = typeof(QuickStart).Assembly.GetName().Version;
        var version = v is { Build: >= 0 } ? v.ToString(3) : "未知";
        var desktop = DesktopLaunch.Enabled ? "本次启动允许请求打开固定应用；未检查安装情况，也未打开应用。"
                                            : "本次不可用。若需要，在 Linux 图形桌面里用 ./run-skypilot --desktop 启动。";
        return $$"""
    <div class="intro"><div><p class="eyebrow">只读 · 仅当前程序</p><h1>本机运行状态</h1>
      <p class="lede">以下是打开此页时的状态，不会后台轮询，也不代表所有桌面功能已经通过实测。</p></div></div>
    <section class="card setup" aria-labelledby="answer"><h2 id="answer">本次检查结果</h2>
      <dl>
        <dt>程序版本</dt><dd id="running-version">{{version}}</dd>
        <dt>本机服务</dt><dd>已响应本次检查。断开后，此页不会自动更新。</dd>
        <dt>应用启动入口</dt><dd id="native-mode">{{desktop}}</dd>
      </dl>
      <p>不包含本机用户名、路径、桌面名称、文件、会话码或截图；不验证真实窗口、剪贴板或下载是否成功，也不调用外部模型。</p>
      <p><a href="/guide/status">重新检查</a> · <a href="/guide">返回入门指南</a></p>
    </section>
""";
    }
    static IResult Page(string title, string body) =>
        Results.Content(Top+"\n  <title>"+title+" · SkyPilot</title>\n"+Base+"\n"+body+"\n  </main>\n</body>\n</html>","text/html; charset=utf-8",Encoding.UTF8);
    static IResult Fixed(HttpContext c,Func<IResult> get) =>
        c.Request.QueryString.HasValue ? Results.StatusCode(StatusCodes.Status400BadRequest) : get();

    internal static void Install(WebApplication app)
    {
        app.MapGet("/guide", (HttpContext c) => Fixed(c,() => Page("入门指南",HelpBody)));
        app.MapGet("/guide/status", (HttpContext c) => Fixed(c,() => Page("本机运行状态",StatusBody())));
        app.MapGet("/guide/example.txt", (HttpContext c) => Fixed(c,() =>
            Results.File(Encoding.UTF8.GetBytes(Sample),"text/plain; charset=utf-8",Name,enableRangeProcessing:false)));
    }
}
