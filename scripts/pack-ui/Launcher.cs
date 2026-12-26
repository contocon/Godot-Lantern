using System;
using System.Linq;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Reflection;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading.Tasks;
using System.Windows.Forms;

[assembly: AssemblyTitle("提灯打包工具")]
[assembly: AssemblyProduct("Godot Lantern")]
[assembly: AssemblyCopyright("Copyright (c) 2026 contocon")]

internal static class ReleaseJob
{
    private static readonly Regex Secret = new Regex(
        @"(?i)github_pat_|gh[pousr]_[\w-]{20,}|sk-[\w-]{20,}|AIza[\w-]{30}|AKIA[A-Z0-9]{16}|-----BEGIN [^-]*PRIVATE KEY|https?://[^\s/]+@|\b(?:basic|bearer)\s+\S{8,}|(?:api[_-]?key|password|passwd|token|secret|authorization)\W+\S+");

    internal static string Clean(string line)
    {
        if (line.Length > 4096 || Secret.IsMatch(line))
            return "[已隐藏敏感或超长输出]";
        return Regex.Replace(line, @"(?i)[a-z]:[\\/]Users[\\/][^\\/\r\n]+", "%USERPROFILE%");
    }

    internal static int Run(string root, Action<string> log)
    {
        if (!File.Exists(Path.Combine(root, @"scripts\package_release.py")))
            throw new FileNotFoundException("请将工具放在提灯源码根目录，确认 scripts\\package_release.py 存在。");
        string python = Path.Combine(root, @".venv\Scripts\python.exe");
        if (!File.Exists(python))
            throw new FileNotFoundException("请先按 PACKAGING.md 配置项目 .venv 和打包依赖。");
        var approved = Path.Combine(root, ".release-tools", "reviewed.txt");
        if (!File.Exists(approved))
            throw new FileNotFoundException("请先按 PACKAGING.md 记录已审查的 Git 提交号。");
        var sha = File.ReadAllText(approved).Trim();
        if (!Regex.IsMatch(sha, "^[a-f0-9]{40}$"))
            throw new InvalidDataException("请填写完整提交号。");
        var start = new ProcessStartInfo(python, "-I -S -X utf8 -u scripts/package_release.py --reviewed " + sha);
        if (Directory.Exists(Path.Combine(root, ".release-tools", "wheels")))
            start.Arguments += " --wheelhouse .release-tools/wheels";
        start.WorkingDirectory = root;
        start.CreateNoWindow = true;
        start.UseShellExecute = false;
        start.RedirectStandardInput = start.RedirectStandardOutput = start.RedirectStandardError = true;
        start.StandardOutputEncoding = start.StandardErrorEncoding = new UTF8Encoding(false);
        var env = start.EnvironmentVariables;
        foreach (string key in env.Keys.Cast<string>().ToArray())
        {
            if (Regex.IsMatch(key, @"(?i)TOKEN|SECRET|PASSWORD|PASSWD|API[_-]?KEY|AUTHORIZATION|CREDENTIAL|^PYTHON(PATH|HOME)$"))
                env.Remove(key);
        }
        env["PYTHONUTF8"] = "1";
        env["PYTHONIOENCODING"] = "utf-8";
        log("核对提交，准备独立的发行环境");
        using (var child = new Process { StartInfo = start })
        {
            DataReceivedEventHandler receive = delegate(object sender, DataReceivedEventArgs args)
            {
                if (!string.IsNullOrWhiteSpace(args.Data)) log(Clean(args.Data));
            };
            child.OutputDataReceived += receive;
            child.ErrorDataReceived += receive;
            child.Start();
            child.StandardInput.Close();
            child.BeginOutputReadLine();
            child.BeginErrorReadLine();
            child.WaitForExit();
            return child.ExitCode;
        }
    }
}

internal sealed class PackWindow : Form
{
    private static readonly Color Gold = Color.FromArgb(245,185,93);
    private static readonly Color Slate = Color.FromArgb(164,176,195);
    private readonly string root = AppDomain.CurrentDomain.BaseDirectory;
    private readonly Stopwatch elapsed = new Stopwatch();
    private readonly Timer timer = new Timer { Interval = 500 };
    private readonly RichTextBox log = new RichTextBox();
    private readonly Label state = new Label();
    private readonly Label clock = new Label();
    private readonly Button pack = new Button();
    private readonly Button open = new Button();
    private readonly float scale;

    private int D(int px) { return (int)Math.Round(px * scale); }

    private void Place(Control part, int x, int y, int w, int h, AnchorStyles anchor)
    {
        part.SetBounds(D(x), D(y), D(w), D(h));
        part.Anchor = anchor;
        Controls.Add(part);
    }

    private Label Caption(string text, float size, Color color, bool strong)
    {
        return new Label { Text=text, TextAlign=ContentAlignment.MiddleLeft, ForeColor=color,
            Font=new Font("Microsoft YaHei UI", size, strong ? FontStyle.Bold : FontStyle.Regular) };
    }

    private void Style(Button button, string text, bool primary)
    {
        button.Text = text;
        button.FlatStyle = FlatStyle.Flat;
        button.FlatAppearance.BorderSize = primary ? 0 : 1;
        button.FlatAppearance.BorderColor = Color.FromArgb(72,80,97);
        button.BackColor = primary ? Gold : Color.FromArgb(35,41,52);
        button.ForeColor = primary ? BackColor : ForeColor;
        button.Font = new Font(Font.FontFamily, 10, FontStyle.Bold);
        button.Cursor = Cursors.Hand;
    }

    public PackWindow()
    {
        Text = "提灯打包工具";
        Font = new Font("Microsoft YaHei UI", 10);
        BackColor = Color.FromArgb(23,26,33);
        ForeColor = Color.FromArgb(237,241,248);
        AutoScaleMode = AutoScaleMode.None;
        StartPosition = FormStartPosition.CenterScreen;
        Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        using (var g = CreateGraphics()) scale = g.DpiX / 96f;
        ClientSize = new Size(D(676), D(448));
        MinimumSize = SizeFromClientSize(new Size(D(550), D(340)));
        var tl = AnchorStyles.Top | AnchorStyles.Left;
        var tr = AnchorStyles.Top | AnchorStyles.Right;
        var br = AnchorStyles.Bottom | AnchorStyles.Right;
        var logo = new PictureBox { Image = new Icon(Icon, D(48), D(48)).ToBitmap(), SizeMode = PictureBoxSizeMode.Zoom };
        Place(logo, 20, 22, 49, 49, tl);
        Place(Caption("提灯打包工具",16,ForeColor,true),80,16,290,34,tl);
        Place(Caption("安装程序  ·  便携版  ·  源码  ·  SHA-256",9,Slate,false),81,49,312,24,tl);
        var target = Caption("Windows x64",10,Gold,true);
        target.TextAlign = ContentAlignment.MiddleRight;
        Place(target, 526, 22, 124, 34, tr);

        state.TextAlign = ContentAlignment.MiddleLeft;
        state.Text = "准备就绪";
        Place(state,26,88,305,30,tl);
        clock.TextAlign = ContentAlignment.MiddleRight;
        clock.ForeColor = Slate;
        clock.Text = "00:00";
        Place(clock, 500, 88, 150, 30, tr);

        var frame = new Panel { BackColor = Color.FromArgb(13,16,22), Padding = new Padding(D(14)) };
        log.BackColor = frame.BackColor;
        log.ForeColor = Color.FromArgb(186,201,220);
        log.ReadOnly = true;
        log.DetectUrls = false;
        log.Font = new Font("Consolas", 10);
        log.BorderStyle = BorderStyle.None;
        log.Dock = DockStyle.Fill;
        log.ScrollBars = RichTextBoxScrollBars.Vertical;
        log.AccessibleName = "打包日志";
        log.Text = "点击「一键打包」后，这里会实时显示构建日志。";
        frame.Controls.Add(log);
        Place(frame,26,124,624,232,tl | br);

        Place(Caption("输出到 releases 文件夹",9,Slate,false),26,380,192,42,AnchorStyles.Bottom | AnchorStyles.Left);
        Style(pack,"一键打包",true);
        Style(open,"打开目录",false);
        Place(open,373,380,122,42,br);
        Place(pack,507,380,143,42,br);
        open.Visible = Directory.Exists(Path.Combine(root, "releases"));
        pack.Click += StartBuild;
        open.Click += OpenOutput;
        timer.Tick += delegate { UpdateTime(); };
        Shown += delegate { pack.Focus(); };
        FormClosing += delegate(object sender, FormClosingEventArgs args)
        {
            if (elapsed.IsRunning && args.CloseReason == CloseReason.UserClosing)
            {
                args.Cancel = true;
                state.Text = "打包中，请在完成后关闭窗口";
            }
        };
    }

    private void UpdateTime()
    {
        clock.Text = ((int)elapsed.Elapsed.TotalMinutes).ToString("00") + ":" + elapsed.Elapsed.Seconds.ToString("00");
    }

    private void Append(string message)
    {
        if (log.TextLength > 96000)
        {
            log.Select(0, 32000);
            log.SelectedText = "";
        }
        log.AppendText(message + Environment.NewLine);
        log.SelectionStart = log.TextLength;
        log.ScrollToCaret();
    }

    private async void StartBuild(object sender, EventArgs args)
    {
        if (elapsed.IsRunning) return;
        pack.Enabled = open.Enabled = false;
        pack.Text = "打包中…";
        state.ForeColor = Gold;
        state.Text = "正在构建";
        log.Clear();
        elapsed.Restart();
        UpdateTime();
        timer.Start();
        bool ok = false;
        try
        {
            string dir = Path.Combine(root, "releases");
            var before = Directory.Exists(dir) ? Directory.GetDirectories(dir) : new string[0];
            int rc = await Task.Run(() => ReleaseJob.Run(root, message =>
                BeginInvoke(new Action<string>(Append), message)));
            ok = rc == 0 && Directory.Exists(dir) && Directory.GetDirectories(dir)
                .Except(before).Any(d => File.Exists(Path.Combine(d, "SHA256SUMS.txt")) &&
                    File.Exists(Path.Combine(d, "BUILD.json")));
            Append(ok ? "完成。可打开目录查看打包结果。" : rc == 0 ?
                "脚本结束，但未找到 releases 文件夹。" : "打包脚本退出码为 " + rc);
        }
        catch (Exception e) { Append(ReleaseJob.Clean(e.Message)); }
        elapsed.Stop();
        timer.Stop();
        UpdateTime();
        state.ForeColor = ok ? Color.FromArgb(87,201,160) : Color.FromArgb(237,114,114);
        state.Text = ok ? "打包完成" : "打包失败，请检查上方日志";
        pack.Text = ok ? "重新打包" : "重试";
        pack.Enabled = true;
        open.Enabled = true;
        open.Visible = Directory.Exists(Path.Combine(root, "releases"));
    }

    private void OpenOutput(object sender, EventArgs args)
    {
        string output = Path.Combine(root, "releases");
        if (!Directory.Exists(output)) { open.Visible = false; return; }
        try { Process.Start(new ProcessStartInfo(output) { UseShellExecute = true }); }
        catch (Exception e) { Append(ReleaseJob.Clean(e.Message)); }
    }

    [STAThread]
    private static void Main()
    {
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        Application.Run(new PackWindow());
    }
}
