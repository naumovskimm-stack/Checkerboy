// "Checkerboy.exe": shows the start screen and starts the window with the Python that lies in the same folder. Nothing is installed.
using System; using System.Collections.Generic; using System.Diagnostics; using System.Drawing; using System.Drawing.Drawing2D; using System.Drawing.Imaging; using System.IO; using System.Reflection; using System.Runtime.InteropServices; using System.Threading; using System.Windows.Forms;
[assembly: AssemblyTitle("Checkerboy")]
[assembly: AssemblyProduct("Checkerboy")]
static class Launcher {
    [DllImport("user32.dll")] static extern bool SetProcessDPIAware();
    [DllImport("user32.dll")] static extern bool AllowSetForegroundWindow(int pid);
    [STAThread] static int Main(string[] files) {
        string here = AppDomain.CurrentDomain.BaseDirectory, py = Path.Combine(here, @"runtime\pythonw.exe"), main = Path.Combine(here, @"code\app\main.py");
        try {
            if (!File.Exists(py) || !File.Exists(main)) throw new Exception("Some parts of the program are missing.\nPlease keep the whole \"Checkerboy\" folder together.");
            Mutex start = Alone(files); if (start == null) return 0;
            string args = "\"" + main + "\"", name = "Checkerboy " + Guid.NewGuid().ToString("N"); foreach (string f in files) args += " \"" + f + (f.EndsWith("\\") ? "\\" : "") + "\"";      // files dropped onto the icon
            using (EventWaitHandle ready = new EventWaitHandle(false, EventResetMode.ManualReset, name + " ready"), go = new EventWaitHandle(false, EventResetMode.ManualReset, name + " go")) {
                ProcessStartInfo i = new ProcessStartInfo(py, args) { UseShellExecute = false, WorkingDirectory = here }; i.EnvironmentVariables["CHECKERBOY_SPLASH"] = name;
                using (Process p = Process.Start(i)) {
                    try { SetProcessDPIAware(); AllowSetForegroundWindow(p.Id); using (Splash s = new Splash()) s.Run(ready, go, p); } catch (Exception) { }           // the program itself never waits for a broken picture
                    go.Set(); for (int n = 0; n < 200 && !p.HasExited && !IsOpen(); n++) Thread.Sleep(50);
                }
            }
            start.Close(); return 0;
        } catch (Exception e) { MessageBox.Show(e.Message, "Checkerboy", MessageBoxButtons.OK, MessageBoxIcon.Error); return 1; }
    }

    // Only one Checkerboy at a time. A second start shows the open window, gives it the dropped files and ends. The names are the same in main.py and drop.py.
    static bool IsOpen() { Mutex m; if (!Mutex.TryOpenExisting("Checkerboy open", out m)) return false; m.Close(); return true; }
    static Mutex Alone(string[] files) {               // null: another one is open and has everything
        for (Stopwatch w = Stopwatch.StartNew(); w.Elapsed.TotalSeconds < 30; Thread.Sleep(50)) {
            bool first; IntPtr inner; Mutex start = new Mutex(false, "Checkerboy start", out first); if (first && !IsOpen()) return start;
            start.Close(); if (HandOver(files)) { Thread.Sleep(200); if (Find(out inner) != IntPtr.Zero) return null; }            // no window: it is still starting, or just closing
        }
        throw new Exception("Checkerboy is already open, but it does not answer.\nPlease wait a moment and try again.");
    }
    static IntPtr Find(out IntPtr inner) { IntPtr top = IntPtr.Zero, i = IntPtr.Zero; EnumWindows(delegate(IntPtr h, IntPtr x) { i = GetProp(h, "Checkerboy window"); if (i != IntPtr.Zero) top = h; return i == IntPtr.Zero; }, IntPtr.Zero); inner = i; return top; }
    static bool HandOver(string[] files) {
        IntPtr inner, top = Find(out inner); if (top == IntPtr.Zero) return false;
        if (IsIconic(top)) ShowWindow(top, 9); SetForegroundWindow(GetLastActivePopup(top)); if (files.Length == 0) return true;
        string s = string.Join("\n", files); Sent d = new Sent { Kind = (IntPtr)0x43484B52, Size = s.Length * 2, Data = Marshal.StringToHGlobalUni(s) }; IntPtr yes;
        try { return SendMessageTimeout(inner, 0x4A, IntPtr.Zero, ref d, 0, 20000, out yes) != IntPtr.Zero && yes == (IntPtr)1; } finally { Marshal.FreeHGlobal(d.Data); }
    }
    [StructLayout(LayoutKind.Sequential)] struct Sent { public IntPtr Kind; public int Size; public IntPtr Data; }
    delegate bool Each(IntPtr h, IntPtr x);
    [DllImport("user32.dll")] static extern bool EnumWindows(Each f, IntPtr x);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern IntPtr GetProp(IntPtr h, string name);
    [DllImport("user32.dll")] static extern bool IsIconic(IntPtr h);
    [DllImport("user32.dll")] static extern bool ShowWindow(IntPtr h, int how);
    [DllImport("user32.dll")] static extern bool SetForegroundWindow(IntPtr h);
    [DllImport("user32.dll")] static extern IntPtr GetLastActivePopup(IntPtr h);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern IntPtr SendMessageTimeout(IntPtr h, int msg, IntPtr w, ref Sent d, int how, int ms, out IntPtr answer);
}

// Clips lie in a heap on two tracks, then every scene goes to its own tracks: what the program does. The pictures come from pictures.py.
class Splash : Form {
    struct Clip { public float X, W; public int From, To; public Color Color; public double Late; }
    const double Least = 2.3, Longest = 20, Fade = .28; const int Wide = 720, High = 460;
    static readonly Color Lime = Color.FromArgb(183, 226, 143), Blue = Color.FromArgb(111, 143, 232), Teal = Color.FromArgb(47, 195, 168), Ink = Color.FromArgb(21, 32, 13);
    readonly float s; readonly Bitmap back, light, disc, title, page; readonly List<Clip> clips = new List<Clip>(); readonly bool still; bool skip;

    public Splash() : this(0) { }
    public Splash(float scale) {
        if (scale == 0) using (Graphics g = Graphics.FromHwnd(IntPtr.Zero)) scale = g.DpiX / 96; s = scale;
        int n = 200; foreach (int k in new int[] { 175, 150, 125, 100 }) if (s * 100 <= k + 1) n = k;
        back = Fetch("back", n); light = Fetch("light", n); disc = Fetch("disc", n); title = Fetch("title", n); page = new Bitmap((int)Math.Round(Wide * s), (int)Math.Round(High * s), PixelFormat.Format32bppPArgb);
        int on = 1; SystemParametersInfo(0x1042, 0, ref on, 0); still = on == 0;             // the user has turned animations off in Windows
        Random r = new Random(5); float x = 78; Color[] c = { Lime, Blue, Teal };
        for (int scene = 0; x < 642; scene++) {
            float w = Math.Min(642 - x, 58 + r.Next(40)); if (642 - x - w < 40) w = 642 - x;
            for (int mic = 0; mic < 2; mic++) { float a = mic == 0 ? 0 : r.Next(12), b = mic == 0 ? r.Next(10) : 0; clips.Add(new Clip { X = x + a, W = w - a - b - 4, From = mic, To = scene % 2 * 2 + mic, Color = c[scene % 3], Late = (x - 78) / 564 * .45 + mic * .05 }); }
            x += w;
        }
        Text = "Checkerboy"; FormBorderStyle = FormBorderStyle.None; ShowInTaskbar = false; TopMost = true; StartPosition = FormStartPosition.Manual; Size = page.Size; Rectangle m = Screen.PrimaryScreen.WorkingArea; Location = new Point(m.X + (m.Width - Width) / 2, m.Y + (m.Height - Height) / 2);
        MouseDown += delegate { skip = true; }; KeyDown += delegate { skip = true; };
    }
    static Bitmap Fetch(string name, int n) { using (Stream f = Assembly.GetExecutingAssembly().GetManifestResourceStream(name + "_" + n + ".png")) using (Bitmap b = new Bitmap(f)) return new Bitmap(b); }
    protected override CreateParams CreateParams { get { CreateParams p = base.CreateParams; p.ExStyle |= 0x80000 | 0x80; return p; } }         // see-through window, not in Alt+Tab

    public void Run(EventWaitHandle ready, EventWaitHandle go, Process p) {
        Show(); Stopwatch w = Stopwatch.StartNew(); double end = 0;
        for (;;) {
            double t = w.Elapsed.TotalSeconds; Application.DoEvents();
            if (end == 0 && (p.HasExited || t > Longest || ready.WaitOne(0) && (skip || t > (still ? .8 : Least)))) { end = t; go.Set(); }
            if (end > 0 && t > end + Fade) return;
            Draw(still ? 9 : t, still); Put(end > 0 ? 1 - (t - end) / Fade : still ? 1 : Math.Min(1, t / .18));
            if (DwmFlush() != 0) Thread.Sleep(15); else if (still) Thread.Sleep(30);
        }
    }

    static double Part(double t, double from, double to) { return Math.Max(0, Math.Min(1, (t - from) / (to - from))); }
    static double Soft(double v) { return v < .5 ? 4 * v * v * v : 1 - Math.Pow(2 - 2 * v, 3) / 2; }
    static double Out(double v) { return 1 - Math.Pow(1 - v, 3); }
    static double Jump(double v) { return 1 + 2.4 * Math.Pow(v - 1, 3) + 1.4 * Math.Pow(v - 1, 2); }            // a little too far, then back
    void Round(Graphics g, float x, float y, float w, float h, float r, Color c, double a) {
        if (a <= 0 || w * s < .5f) return; x *= s; y *= s; w *= s; h *= s; r = Math.Min(r * s, Math.Min(w, h) / 2);
        using (GraphicsPath p = new GraphicsPath()) using (Brush b = new SolidBrush(Color.FromArgb((int)(255 * Math.Min(1, a)), c))) { p.AddArc(x, y, 2 * r, 2 * r, 180, 90); p.AddArc(x + w - 2 * r, y, 2 * r, 2 * r, 270, 90); p.AddArc(x + w - 2 * r, y + h - 2 * r, 2 * r, 2 * r, 0, 90); p.AddArc(x, y + h - 2 * r, 2 * r, 2 * r, 90, 90); p.CloseFigure(); g.FillPath(b, p); }
    }
    static void Stamp(Graphics g, Image i, float cx, float cy, float w, float h, double a) {
        if (a <= 0 || w < 1) return; using (ImageAttributes t = new ImageAttributes()) { ColorMatrix m = new ColorMatrix(); m.Matrix33 = (float)Math.Min(1, a); t.SetColorMatrix(m); t.SetWrapMode(WrapMode.TileFlipXY); g.DrawImage(i, new Rectangle((int)Math.Round(cx - w / 2), (int)Math.Round(cy - h / 2), (int)Math.Round(w), (int)Math.Round(h)), 0, 0, i.Width, i.Height, GraphicsUnit.Pixel, t); }
    }

    public Bitmap Draw(double t, bool quiet) {
        using (Graphics g = Graphics.FromImage(page)) {
            g.SmoothingMode = SmoothingMode.AntiAlias; g.PixelOffsetMode = PixelOffsetMode.HighQuality; g.InterpolationMode = InterpolationMode.HighQualityBicubic; g.CompositingMode = CompositingMode.SourceCopy; g.DrawImage(back, new Rectangle(0, 0, page.Width, page.Height)); g.CompositingMode = CompositingMode.SourceOver; g.SetClip(new RectangleF(40 * s, 40 * s, 640 * s, 380 * s));
            // the logo jumps in, its three clips slide in from the left
            float cx = Wide / 2f * s, cy = 140 * s; double v = Part(t, .1, .62), big = v == 0 ? 0 : Jump(v), glow = Part(t, .3, .9); if (!quiet) glow *= .88 + .12 * Math.Sin((t - .9) * 3);
            Stamp(g, light, cx, cy, 300 * s, 300 * s, glow); Stamp(g, disc, cx, cy, (float)(104 * s * big), (float)(104 * s * big), Part(t, .1, .2));
            float[] from = { 0, 6 / 16f, 0 }, to = { 7 / 16f, 1, 9 / 16f };
            for (int i = 0; i < 3; i++) { double u = Out(Part(t, .42 + i * .09, .8 + i * .09)); float l = 58, x = 360 - l / 2 + from[i] * l; Round(g, x, 118.5f + i * 17, (float)((to[i] - from[i]) * l * u), 9, 4.5f, Ink, u * 3); }
            double n = Out(Part(t, .62, 1.05)); Stamp(g, title, cx, (float)(230 + 10 * (1 - n)) * s, 420 * s, 64 * s, n);
            // the tracks: first everything on the upper two, then scene by scene in turns
            double all = Part(t, .15, .5); for (int i = 0; i < 4; i++) Round(g, 78, 288 + i * 25, 564, 18, 5, Color.White, .035 * all);
            double pos = quiet || t < 1.75 ? -1 : 78 + 564 * ((t - 1.75) / 1.5 % 1); float head = (float)pos;
            foreach (Clip c in clips) {
                double come = Out(Part(t, .15 + c.Late * .6, .5 + c.Late * .6)), move = Soft(Part(t, .95 + c.Late, 1.4 + c.Late)); float y = 288 + 25 * (float)(c.From + (c.To - c.From) * move);
                double hit = pos < 0 ? 0 : head >= c.X && head <= c.X + c.W ? 1 : head > c.X + c.W ? Math.Max(0, 1 - (head - c.X - c.W) / 90) : 0; Round(g, c.X, y + 6 * (float)(1 - come), c.W, 18, 5, c.Color, (.5 + .42 * hit) * come);
            }
            if (pos >= 0) { double e = Math.Min(1, Math.Min(pos - 78, 642 - pos) / 24); Round(g, head - 4, 282, 8, 105, 4, Lime, .16 * e); Round(g, head - .8f, 282, 1.6f, 105, .8f, Color.White, .9 * e); }
        }
        return page;
    }

    // Windows shows the picture with its own see-through edge
    [StructLayout(LayoutKind.Sequential)] struct Two { public int X, Y; public Two(int x, int y) { X = x; Y = y; } }
    [StructLayout(LayoutKind.Sequential, Pack = 1)] struct Blend { public byte Op, Flags, Alpha, Format; }
    [DllImport("user32.dll")] static extern bool UpdateLayeredWindow(IntPtr w, IntPtr screen, ref Two at, ref Two size, IntPtr from, ref Two start, int key, ref Blend b, int kind);
    [DllImport("user32.dll")] static extern bool SystemParametersInfo(int what, int n, ref int v, int save);
    [DllImport("user32.dll")] static extern IntPtr GetDC(IntPtr w);
    [DllImport("user32.dll")] static extern int ReleaseDC(IntPtr w, IntPtr dc);
    [DllImport("gdi32.dll")] static extern IntPtr CreateCompatibleDC(IntPtr dc);
    [DllImport("gdi32.dll")] static extern bool DeleteDC(IntPtr dc);
    [DllImport("gdi32.dll")] static extern IntPtr SelectObject(IntPtr dc, IntPtr o);
    [DllImport("gdi32.dll")] static extern bool DeleteObject(IntPtr o);
    [DllImport("dwmapi.dll")] static extern int DwmFlush();
    void Put(double strong) {
        IntPtr screen = GetDC(IntPtr.Zero), dc = CreateCompatibleDC(screen), b = page.GetHbitmap(Color.FromArgb(0)), old = SelectObject(dc, b); Two at = new Two(Left, Top), size = new Two(page.Width, page.Height), zero = new Two(0, 0); Blend k = new Blend { Alpha = (byte)(255 * Math.Max(0, Math.Min(1, strong))), Format = 1 };
        UpdateLayeredWindow(Handle, screen, ref at, ref size, dc, ref zero, 0, ref k, 2); SelectObject(dc, old); DeleteObject(b); DeleteDC(dc); ReleaseDC(IntPtr.Zero, screen);
    }
}
