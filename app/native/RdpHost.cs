using System;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Imaging;
using System.IO;
using System.Runtime.InteropServices;
using System.Runtime.InteropServices.ComTypes;
using System.Text;
using System.Threading;
using System.Windows.Forms;

namespace CrashingRdpHost
{
    internal static class NativeMethods
    {
        public const int GWL_STYLE = -16;
        public const int GWL_EXSTYLE = -20;
        public const int GWLP_HWNDPARENT = -8;
        public const uint GW_OWNER = 4;
        public const int WS_CHILD = 0x40000000;
        public const int WS_VISIBLE = 0x10000000;
        public const int WS_POPUP = unchecked((int)0x80000000);
        public const int WS_CLIPSIBLINGS = 0x04000000;
        public const int WS_CLIPCHILDREN = 0x02000000;
        public const int WS_EX_TOOLWINDOW = 0x00000080;
        public const int WS_EX_NOACTIVATE = 0x08000000;
        public const int WS_CAPTION = 0x00C00000;
        public const int WS_THICKFRAME = 0x00040000;
        public const uint SWP_NOSIZE = 0x0001;
        public const uint SWP_NOZORDER = 0x0004;
        public const uint SWP_NOACTIVATE = 0x0010;
        public const uint SWP_FRAMECHANGED = 0x0020;
        public const uint SWP_ASYNCWINDOWPOS = 0x4000;
        public const uint GA_ROOT = 2;

        public const int WH_KEYBOARD_LL = 13;
        public const int WH_MOUSE_LL = 14;

        public const int WM_KEYDOWN = 0x0100;
        public const int WM_KEYUP = 0x0101;
        public const int WM_SYSKEYDOWN = 0x0104;
        public const int WM_SYSKEYUP = 0x0105;

        public const int WM_LBUTTONDOWN = 0x0201;
        public const int WM_RBUTTONDOWN = 0x0204;
        public const int WM_MBUTTONDOWN = 0x0207;

        public const int VK_TAB = 0x09;
        public const int VK_SHIFT = 0x10;
        public const int VK_CONTROL = 0x11;
        public const int VK_MENU = 0x12;
        public const int VK_ESCAPE = 0x1B;
        public const int VK_SPACE = 0x20;
        public const int VK_SNAPSHOT = 0x2C;
        public const int VK_LWIN = 0x5B;
        public const int VK_RWIN = 0x5C;
        public const int VK_F4 = 0x73;
        public const int VK_LSHIFT = 0xA0;
        public const int VK_RSHIFT = 0xA1;
        public const int VK_LCONTROL = 0xA2;
        public const int VK_RCONTROL = 0xA3;
        public const int VK_LMENU = 0xA4;
        public const int VK_RMENU = 0xA5;

        public const uint LLKHF_EXTENDED = 0x01;
        public const uint LLKHF_INJECTED = 0x10;
        public const uint LLKHF_ALTDOWN = 0x20;
        public const uint WM_MOUSEMOVE = 0x0200;

        // Per-Monitor DPI Aware V2 (matches Qt6 on Windows 10/11 across all displays)
        public static readonly IntPtr DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = new IntPtr(-4);

        public delegate IntPtr LowLevelProc(int nCode, IntPtr wParam, IntPtr lParam);
        public delegate bool EnumWindowsProc(IntPtr hWnd, IntPtr lParam);

        [StructLayout(LayoutKind.Sequential)]
        public struct RECT
        {
            public int Left;
            public int Top;
            public int Right;
            public int Bottom;
        }

        [StructLayout(LayoutKind.Sequential)]
        public struct POINT
        {
            public int X;
            public int Y;
        }

        [StructLayout(LayoutKind.Sequential)]
        public struct KBDLLHOOKSTRUCT
        {
            public uint vkCode;
            public uint scanCode;
            public uint flags;
            public uint time;
            public UIntPtr dwExtraInfo;
        }

        [StructLayout(LayoutKind.Sequential)]
        public struct MSLLHOOKSTRUCT
        {
            public POINT pt;
            public uint mouseData;
            public uint flags;
            public uint time;
            public UIntPtr dwExtraInfo;
        }

        [DllImport("user32.dll", SetLastError = true)]
        public static extern IntPtr SetParent(IntPtr hWndChild, IntPtr hWndNewParent);

        [DllImport("user32.dll", SetLastError = true)]
        public static extern bool GetClientRect(IntPtr hWnd, out RECT lpRect);

        [DllImport("user32.dll", SetLastError = true)]
        public static extern bool GetWindowRect(IntPtr hWnd, out RECT lpRect);

        [DllImport("user32.dll", SetLastError = true)]
        public static extern bool SetWindowPos(
            IntPtr hWnd, IntPtr hWndInsertAfter, int X, int Y, int cx, int cy, uint uFlags);

        [DllImport("user32.dll")]
        public static extern bool IsWindow(IntPtr hWnd);

        [DllImport("user32.dll")]
        public static extern bool IsWindowVisible(IntPtr hWnd);

        [DllImport("user32.dll")]
        public static extern bool IsChild(IntPtr hWndParent, IntPtr hWnd);

        [DllImport("user32.dll")]
        public static extern IntPtr GetFocus();

        [DllImport("user32.dll")]
        public static extern IntPtr SetFocus(IntPtr hWnd);

        [DllImport("user32.dll")]
        public static extern IntPtr GetForegroundWindow();

        [DllImport("user32.dll")]
        public static extern IntPtr GetAncestor(IntPtr hWnd, uint gaFlags);

        [DllImport("user32.dll")]
        public static extern IntPtr GetWindow(IntPtr hWnd, uint uCmd);

        [DllImport("user32.dll", EntryPoint = "SetWindowLongPtrW", SetLastError = true)]
        private static extern IntPtr SetWindowLongPtr64(IntPtr hWnd, int nIndex, IntPtr dwNewLong);

        [DllImport("user32.dll", EntryPoint = "SetWindowLongW", SetLastError = true)]
        private static extern IntPtr SetWindowLong32(IntPtr hWnd, int nIndex, IntPtr dwNewLong);

        public static IntPtr SetWindowLongPtr(IntPtr hWnd, int nIndex, IntPtr dwNewLong)
        {
            if (IntPtr.Size == 8)
                return SetWindowLongPtr64(hWnd, nIndex, dwNewLong);
            return SetWindowLong32(hWnd, nIndex, dwNewLong);
        }

        [DllImport("user32.dll")]
        public static extern short GetAsyncKeyState(int vKey);

        [DllImport("user32.dll")]
        public static extern bool EnumChildWindows(IntPtr hWndParent, EnumWindowsProc lpEnumFunc, IntPtr lParam);

        [DllImport("user32.dll", CharSet = CharSet.Unicode)]
        public static extern int GetClassName(IntPtr hWnd, StringBuilder lpClassName, int nMaxCount);

        [DllImport("user32.dll", SetLastError = true)]
        public static extern IntPtr SetWindowsHookEx(int idHook, LowLevelProc lpfn, IntPtr hMod, uint dwThreadId);

        [DllImport("user32.dll", SetLastError = true)]
        public static extern bool UnhookWindowsHookEx(IntPtr hhk);

        [DllImport("user32.dll")]
        public static extern IntPtr CallNextHookEx(IntPtr hhk, int nCode, IntPtr wParam, IntPtr lParam);

        [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
        public static extern IntPtr GetModuleHandle(string lpModuleName);

        [DllImport("user32.dll")]
        public static extern bool PrintWindow(IntPtr hwnd, IntPtr hdcBlt, uint nFlags);

        [DllImport("user32.dll", SetLastError = true)]
        public static extern bool PostMessage(IntPtr hWnd, uint Msg, IntPtr wParam, IntPtr lParam);

        [DllImport("user32.dll")]
        public static extern bool SetProcessDPIAware();

        [DllImport("user32.dll")]
        public static extern bool SetProcessDpiAwarenessContext(IntPtr dpiContext);

        [DllImport("shcore.dll")]
        public static extern int SetProcessDpiAwareness(int value);

        public static void EnablePerMonitorV2Dpi()
        {
            try
            {
                if (SetProcessDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2))
                    return;
            }
            catch { }
            try
            {
                if (SetProcessDpiAwareness(2) == 0)
                    return;
            }
            catch { }
            try { SetProcessDPIAware(); } catch { }
        }
    }

    // COM dispinterface IMsTscAxEvents for receiving live RDP lifecycle callbacks
    [ComImport]
    [Guid("336D5562-EFA8-482E-8CB3-C5C0FC7A7DB6")]
    [InterfaceType(ComInterfaceType.InterfaceIsIDispatch)]
    public interface IMsTscAxEvents
    {
        [DispId(1)] void OnConnecting();
        [DispId(2)] void OnConnected();
        [DispId(3)] void OnLoginComplete();
        [DispId(4)] void OnDisconnected(int discReason);
        [DispId(5)] void OnEnterFullScreenMode();
        [DispId(6)] void OnLeaveFullScreenMode();
        [DispId(10)] void OnFatalError(int errorCode);
    }

    [ClassInterface(ClassInterfaceType.None)]
    public sealed class RdpEventSink : IMsTscAxEvents
    {
        private readonly Action<string> _emit;
        private readonly Action _onConnected;
        private readonly Action _onLogin;
        private readonly Action<int> _onDisconnected;

        public RdpEventSink(
            Action<string> emit,
            Action onConnected,
            Action onLogin,
            Action<int> onDisconnected)
        {
            _emit = emit;
            _onConnected = onConnected;
            _onLogin = onLogin;
            _onDisconnected = onDisconnected;
        }

        public void OnConnecting() { _emit("{\"event\":\"connecting\"}"); }
        public void OnConnected() { _onConnected(); _emit("{\"event\":\"connected\"}"); }
        public void OnLoginComplete() { _onLogin(); _emit("{\"event\":\"login_complete\"}"); }
        public void OnDisconnected(int discReason)
        {
            _onDisconnected(discReason);
            _emit("{\"event\":\"disconnected\",\"reason\":" + discReason + "}");
        }
        public void OnEnterFullScreenMode() { _emit("{\"event\":\"fullscreen_enter\"}"); }
        public void OnLeaveFullScreenMode() { _emit("{\"event\":\"fullscreen_leave\"}"); }
        public void OnFatalError(int errorCode)
        {
            _emit("{\"event\":\"fatal\",\"code\":" + errorCode + "}");
        }
    }

    public sealed class RdpAxHost : AxHost
    {
        private ConnectionPointCookie _cookie;
        private RdpEventSink _sink;
        public object Ocx { get { return GetOcx(); } }

        public RdpAxHost(string clsid) : base(clsid)
        {
            Dock = DockStyle.Fill;
        }

        public void AttachEvents(RdpEventSink sink)
        {
            _sink = sink;
            if (Ocx != null && _cookie == null)
            {
                try
                {
                    _cookie = new ConnectionPointCookie(Ocx, _sink, typeof(IMsTscAxEvents));
                }
                catch { }
            }
        }

        protected override void DetachSink()
        {
            if (_cookie != null)
            {
                try { _cookie.Disconnect(); } catch { }
                _cookie = null;
            }
            base.DetachSink();
        }
    }

    public sealed class EmbeddedRdpForm : Form
    {
        private static readonly string[] RdpClsids = new[]
        {
            "1DF7C823-B2D4-4B54-975A-F2AC5D7CF8B8", // MsRdpClient11NotSafeForScripting (Win11)
            "A0C63C30-F08D-4AB4-907C-34905D770C7D", // MsRdpClient10NotSafeForScripting
            "8B918B82-7985-4C24-89DF-C33AD2BBFBCD", // MsRdpClient9NotSafeForScripting
            "A3BC03A0-041D-42E3-AD22-882B7865C9C5"  // MsRdpClient8NotSafeForScripting
        };

        // Official COM IID & vtable slot 14 (offset 112 on x64) for IMsRdpClientNonScriptable::SendKeys
        private static Guid IID_IMsRdpClientNonScriptable = new Guid("2F079C4C-87B2-4AFD-97AB-20CDB43038AE");
        private const int SENDKEYS_VTABLE_SLOT = 14;
        private const short VARIANT_FALSE = 0;
        private const short VARIANT_TRUE = -1; // 0xFFFF in COM VARIANT_BOOL (key UP)

        [UnmanagedFunctionPointer(CallingConvention.StdCall)]
        private delegate int SendKeysNativeDelegate(
            IntPtr pThis,
            int numKeys,
            [In] short[] pbArrayKeyUp,
            [In] int[] plKeyData);

        private readonly IntPtr _parentHwnd;
        private readonly string _host;
        private readonly int _port;
        private readonly string _user;
        private readonly string _domain;
        private readonly string _password;
        private readonly bool _clipboard;
        private readonly bool _drives;
        private readonly bool _smartSizing;

        private RdpAxHost _ax;
        private IntPtr _cachedInputHwnd = IntPtr.Zero;
        private int _keepAlivePhase = 0;
        private long _lastUserInputUtcMs = DateTime.UtcNow.Ticks / TimeSpan.TicksPerMillisecond;

        // GC-pinned low-level hook delegates & handles (installed ONLY when this tab is visible)
        private readonly NativeMethods.LowLevelProc _kbdProc;
        private readonly NativeMethods.LowLevelProc _mouseProc;
        private IntPtr _kbdHook = IntPtr.Zero;
        private IntPtr _mouseHook = IntPtr.Zero;

        private bool _connected;
        private bool _loggedIn;
        private bool _remoteFocused;
        private bool _quitting;
        private bool _isOffscreenMinimized;
        private int _savedX;
        private int _savedY;

        // State tracking for atomic Win / Alt combos over IMsRdpClientNonScriptable::SendKeys
        private bool _remoteWinDown;
        private bool _remoteWinComboUsed;
        private uint _remoteWinScan = 0x5B;
        private bool _remoteAltComboUsed;

        private readonly System.Windows.Forms.Timer _resizeDebounce;
        private readonly System.Windows.Forms.Timer _postConnectSync;
        private readonly System.Windows.Forms.Timer _fgGuard;
        private int _postConnectTries;
        private int _pendingW;
        private int _pendingH;
        private int _pendingScale = 100;
        private int _lastAppliedW;
        private int _lastAppliedH;
        private readonly System.Windows.Forms.Timer _parentGuard;

        public EmbeddedRdpForm(IntPtr parentHwnd)
        {
            _parentHwnd = parentHwnd;
            _host = Environment.GetEnvironmentVariable("CRDP_HOST") ?? "";
            int.TryParse(Environment.GetEnvironmentVariable("CRDP_PORT") ?? "3389", out _port);
            if (_port <= 0 || _port > 65535) _port = 3389;
            _user = Environment.GetEnvironmentVariable("CRDP_USER") ?? "";
            _domain = Environment.GetEnvironmentVariable("CRDP_DOMAIN") ?? "";
            _password = Environment.GetEnvironmentVariable("CRDP_PASS") ?? "";
            _clipboard = (Environment.GetEnvironmentVariable("CRDP_CLIPBOARD") ?? "1") == "1";
            _drives = (Environment.GetEnvironmentVariable("CRDP_DRIVES") ?? "0") == "1";
            _smartSizing = (Environment.GetEnvironmentVariable("CRDP_SMART_SIZING") ?? "1") == "1";

            int initScale = 100;
            if (int.TryParse(Environment.GetEnvironmentVariable("CRDP_INIT_SCALE") ?? "100", out initScale))
            {
                _pendingScale = Math.Max(100, Math.Min(300, initScale));
            }

            FormBorderStyle = FormBorderStyle.None;
            ShowInTaskbar = false;
            StartPosition = FormStartPosition.Manual;
            AutoScaleMode = AutoScaleMode.None;
            BackColor = Color.FromArgb(11, 13, 18);

            int initX = 0;
            int initY = 0;
            int initW = 1024;
            int initH = 700;
            int envX = 0, envY = 0, envW = 0, envH = 0;
            if (int.TryParse(Environment.GetEnvironmentVariable("CRDP_INIT_X") ?? "0", out envX))
                initX = envX;
            if (int.TryParse(Environment.GetEnvironmentVariable("CRDP_INIT_Y") ?? "0", out envY))
                initY = envY;
            if (int.TryParse(Environment.GetEnvironmentVariable("CRDP_INIT_W") ?? "0", out envW) && envW >= 200)
                initW = envW;
            if (int.TryParse(Environment.GetEnvironmentVariable("CRDP_INIT_H") ?? "0", out envH) && envH >= 150)
                initH = envH;

            Location = new Point(initX, initY);
            Size = new Size(initW, initH);
            _pendingW = initW;
            _pendingH = initH;

            _resizeDebounce = new System.Windows.Forms.Timer { Interval = 320 };
            _resizeDebounce.Tick += (s, e) =>
            {
                _resizeDebounce.Stop();
                FitToParent();
                ApplyDynamicDisplaySettings(_pendingW > 0 ? _pendingW : Width, _pendingH > 0 ? _pendingH : Height, _pendingScale, false);
            };

            _postConnectSync = new System.Windows.Forms.Timer { Interval = 1800 };
            _postConnectSync.Tick += (s, e) =>
            {
                _postConnectTries++;
                FitToParent();
                // NEVER pass force=true here: never call ocx.Reconnect() automatically on a live session!
                ApplyDynamicDisplaySettings(Width, Height, _pendingScale, false);
                if (_postConnectTries >= 2)
                {
                    _postConnectSync.Stop();
                }
            };

            // Passive safety check: when app is minimized or behind another window,
            // release focus AND uninstall global low-level hooks so Windows never freezes restoring Crashing-RDP!
            _fgGuard = new System.Windows.Forms.Timer { Interval = 350 };
            _fgGuard.Tick += (s, e) =>
            {
                if (_quitting)
                    return;
                bool fg = Visible && IsOurWindowForeground();
                if (!fg)
                {
                    if (_remoteFocused)
                        SetRemoteFocused(false);
                    if (_mouseHook != IntPtr.Zero || _kbdHook != IntPtr.Zero)
                        UninstallInputHooks();
                }
                else if (_connected && (_mouseHook == IntPtr.Zero || _kbdHook == IntPtr.Zero))
                {
                    InstallInputHooks();
                }
            };
            _fgGuard.Start();

            _parentGuard = new System.Windows.Forms.Timer { Interval = 1500 };
            _parentGuard.Tick += (s, e) =>
            {
                if (_parentHwnd != IntPtr.Zero && !NativeMethods.IsWindow(_parentHwnd))
                {
                    Close();
                }
                else
                {
                    BindToOwner();
                }
            };
            _parentGuard.Start();

            _kbdProc = KeyboardHookCallback;
            _mouseProc = MouseHookCallback;

            CreateRdpControl();
            InstallInputHooks();
            StartCommandReader();
        }

        private void InstallInputHooks()
        {
            if (_mouseHook != IntPtr.Zero && _kbdHook != IntPtr.Zero)
                return;
            try
            {
                IntPtr hMod = IntPtr.Zero;
                using (Process curProc = Process.GetCurrentProcess())
                using (ProcessModule curMod = curProc.MainModule)
                {
                    hMod = NativeMethods.GetModuleHandle(curMod != null ? curMod.ModuleName : null);
                }
                if (_mouseHook == IntPtr.Zero)
                    _mouseHook = NativeMethods.SetWindowsHookEx(NativeMethods.WH_MOUSE_LL, _mouseProc, hMod, 0);
                if (_kbdHook == IntPtr.Zero)
                    _kbdHook = NativeMethods.SetWindowsHookEx(NativeMethods.WH_KEYBOARD_LL, _kbdProc, hMod, 0);
            }
            catch { }
        }

        private void UninstallInputHooks()
        {
            if (_kbdHook != IntPtr.Zero)
            {
                try { NativeMethods.UnhookWindowsHookEx(_kbdHook); } catch { }
                _kbdHook = IntPtr.Zero;
            }
            if (_mouseHook != IntPtr.Zero)
            {
                try { NativeMethods.UnhookWindowsHookEx(_mouseHook); } catch { }
                _mouseHook = IntPtr.Zero;
            }
        }

        protected override void OnFormClosed(FormClosedEventArgs e)
        {
            ReleaseStuckRemoteModifiers();
            UninstallInputHooks();
            base.OnFormClosed(e);
        }

        private IntPtr GetParentRootHwnd()
        {
            if (_parentHwnd == IntPtr.Zero || !NativeMethods.IsWindow(_parentHwnd))
                return IntPtr.Zero;
            IntPtr root = NativeMethods.GetAncestor(_parentHwnd, NativeMethods.GA_ROOT);
            return root != IntPtr.Zero ? root : _parentHwnd;
        }

        private bool IsOurWindowForeground()
        {
            IntPtr fg = NativeMethods.GetForegroundWindow();
            if (fg == IntPtr.Zero) return false;
            if (fg == Handle || NativeMethods.IsChild(Handle, fg)) return true;
            IntPtr parentRoot = GetParentRootHwnd();
            if (parentRoot != IntPtr.Zero && (fg == parentRoot || NativeMethods.IsChild(parentRoot, fg)))
                return true;
            return false;
        }

        private bool IsPointInsideRdpCanvasFast(NativeMethods.POINT pt)
        {
            if (!Visible || !IsHandleCreated || !NativeMethods.IsWindowVisible(Handle))
                return false;
            NativeMethods.RECT rc;
            if (!NativeMethods.GetWindowRect(Handle, out rc))
                return false;
            if (pt.X < rc.Left || pt.X >= rc.Right || pt.Y < rc.Top || pt.Y >= rc.Bottom)
                return false;

            IntPtr fg = NativeMethods.GetForegroundWindow();
            if (fg == IntPtr.Zero)
                return true;
            IntPtr parentRoot = GetParentRootHwnd();
            if (fg == Handle || NativeMethods.IsChild(Handle, fg))
                return true;
            if (parentRoot != IntPtr.Zero && (fg == parentRoot || NativeMethods.IsChild(parentRoot, fg)))
                return true;

            NativeMethods.RECT fgRc;
            if (NativeMethods.GetWindowRect(fg, out fgRc))
            {
                if (pt.X >= fgRc.Left && pt.X < fgRc.Right && pt.Y >= fgRc.Top && pt.Y < fgRc.Bottom)
                    return false;
            }
            return true;
        }

        private IntPtr FindInputHwnd()
        {
            if (_ax == null || _ax.IsDisposed || !_ax.IsHandleCreated)
                return IntPtr.Zero;

            if (_cachedInputHwnd != IntPtr.Zero &&
                NativeMethods.IsWindow(_cachedInputHwnd) &&
                NativeMethods.IsChild(_ax.Handle, _cachedInputHwnd))
            {
                return _cachedInputHwnd;
            }

            IntPtr foundIh = IntPtr.Zero;
            IntPtr foundUi = IntPtr.Zero;
            StringBuilder sb = new StringBuilder(64);
            NativeMethods.EnumChildWindows(_ax.Handle, (hChild, lp) =>
            {
                sb.Length = 0;
                NativeMethods.GetClassName(hChild, sb, sb.Capacity);
                string cls = sb.ToString();
                if (cls == "IHWindowClass")
                {
                    foundIh = hChild;
                    return false;
                }
                if (cls == "UIMainClass" && foundUi == IntPtr.Zero)
                {
                    foundUi = hChild;
                }
                return true;
            }, IntPtr.Zero);

            if (foundIh != IntPtr.Zero)
            {
                _cachedInputHwnd = foundIh;
                return foundIh;
            }
            if (foundUi != IntPtr.Zero)
                return foundUi;

            return _ax.Handle;
        }

        // Packs Win32 WM_KEYDOWN / WM_KEYUP lParam bit layout expected by IMsRdpClientNonScriptable::SendKeys
        private static int PackKeyData(uint scanCode, bool isExtended, bool isKeyUp, bool altContext)
        {
            uint lp = 1u | ((scanCode & 0xFFu) << 16);
            if (isExtended) lp |= (1u << 24);
            if (altContext) lp |= (1u << 29);
            if (isKeyUp) lp |= (1u << 30) | (1u << 31);
            return unchecked((int)lp);
        }

        // Invokes IMsRdpClientNonScriptable::SendKeys directly via COM vtable slot 14 on the STA UI thread.
        // Transmits raw hardware scan codes (including Left/Right Windows key 0xE05B / 0xE05C) directly over RDP!
        private bool SendRdpScancodes(short[] keyUp, int[] keyData)
        {
            if (_ax == null || _ax.IsDisposed || _ax.Ocx == null || keyUp == null || keyData == null || keyUp.Length == 0)
                return false;

            IntPtr pUnk = IntPtr.Zero;
            IntPtr pNonScript = IntPtr.Zero;
            try
            {
                pUnk = Marshal.GetIUnknownForObject(_ax.Ocx);
                Guid iid = IID_IMsRdpClientNonScriptable;
                int qiHr = Marshal.QueryInterface(pUnk, ref iid, out pNonScript);
                if (qiHr < 0 || pNonScript == IntPtr.Zero)
                    return false;

                IntPtr vtbl = Marshal.ReadIntPtr(pNonScript);
                IntPtr pFn = Marshal.ReadIntPtr(vtbl, SENDKEYS_VTABLE_SLOT * IntPtr.Size);
                if (pFn == IntPtr.Zero)
                    return false;

                SendKeysNativeDelegate fn = (SendKeysNativeDelegate)Marshal.GetDelegateForFunctionPointer(
                    pFn, typeof(SendKeysNativeDelegate));
                int hr = fn(pNonScript, keyUp.Length, keyUp, keyData);
                return hr >= 0;
            }
            catch
            {
                return false;
            }
            finally
            {
                if (pNonScript != IntPtr.Zero) Marshal.Release(pNonScript);
                if (pUnk != IntPtr.Zero) Marshal.Release(pUnk);
            }
        }

        private bool CanQueryNonScriptable()
        {
            if (_ax == null || _ax.IsDisposed || _ax.Ocx == null)
                return false;
            IntPtr pUnk = IntPtr.Zero;
            IntPtr pNonScript = IntPtr.Zero;
            try
            {
                pUnk = Marshal.GetIUnknownForObject(_ax.Ocx);
                Guid iid = IID_IMsRdpClientNonScriptable;
                int hr = Marshal.QueryInterface(pUnk, ref iid, out pNonScript);
                return hr >= 0 && pNonScript != IntPtr.Zero;
            }
            catch
            {
                return false;
            }
            finally
            {
                if (pNonScript != IntPtr.Zero) Marshal.Release(pNonScript);
                if (pUnk != IntPtr.Zero) Marshal.Release(pUnk);
            }
        }

        // Fallback via IMsRdpClient8::SendRemoteAction (3 = StartScreen, 4 = AppSwitch)
        private void TrySendRemoteAction(int actionType)
        {
            try
            {
                if (_ax != null && _ax.Ocx != null && _connected)
                {
                    ((dynamic)_ax.Ocx).SendRemoteAction(actionType);
                }
            }
            catch { }
        }

        // Sends an atomic [LWin DOWN, LWin UP] tap to open the Remote Server's Start Menu
        private void SendRemoteWindowsStartMenu(uint winScan)
        {
            uint sc = (winScan != 0) ? winScan : 0x5Bu;
            short[] ku = new short[] { VARIANT_FALSE, VARIANT_TRUE };
            int[] kd = new int[]
            {
                PackKeyData(sc, true, false, false),
                PackKeyData(sc, true, true, false)
            };
            if (!SendRdpScancodes(ku, kd))
            {
                TrySendRemoteAction(3); // RemoteSessionActionStartScreen
            }
        }

        private void ReleaseStuckRemoteModifiers()
        {
            if (_remoteWinDown)
            {
                bool hadCombo = _remoteWinComboUsed;
                uint sc = _remoteWinScan;
                _remoteWinDown = false;
                _remoteWinComboUsed = false;
                if (hadCombo && _connected)
                {
                    SendRdpScancodes(
                        new short[] { VARIANT_TRUE },
                        new int[] { PackKeyData(sc, true, true, false) });
                }
            }
            if (_remoteAltComboUsed)
            {
                _remoteAltComboUsed = false;
                if (_connected)
                {
                    SendRdpScancodes(
                        new short[] { VARIANT_TRUE },
                        new int[] { PackKeyData(0x38, false, true, false) });
                }
            }
        }

        private void SetRemoteFocused(bool remote, bool suppressEmit = false)
        {
            if (!remote)
            {
                ReleaseStuckRemoteModifiers();
            }
            if (_remoteFocused == remote)
                return;
            _remoteFocused = remote;
            if (!suppressEmit)
            {
                Emit("{\"event\":\"focus_changed\",\"remote\":" + (remote ? "true" : "false") + "}");
            }
        }

        private void ScheduleRemoteFocus(bool remote)
        {
            if (_remoteFocused == remote)
                return;
            _remoteFocused = remote;
            if (_quitting || IsDisposed || !IsHandleCreated)
                return;
            try
            {
                BeginInvoke(new Action(() =>
                {
                    if (!remote)
                        ReleaseStuckRemoteModifiers();
                    if (!_quitting)
                        Emit("{\"event\":\"focus_changed\",\"remote\":" + (remote ? "true" : "false") + "}");
                }));
            }
            catch { }
        }

        private IntPtr MouseHookCallback(int nCode, IntPtr wParam, IntPtr lParam)
        {
            if (nCode >= 0 && Visible && !_quitting)
            {
                int msg = wParam.ToInt32();
                if (_remoteFocused && msg == NativeMethods.WM_MOUSEMOVE)
                {
                    _lastUserInputUtcMs = DateTime.UtcNow.Ticks / TimeSpan.TicksPerMillisecond;
                }
                else if (msg == NativeMethods.WM_LBUTTONDOWN ||
                    msg == NativeMethods.WM_RBUTTONDOWN ||
                    msg == NativeMethods.WM_MBUTTONDOWN)
                {
                    try
                    {
                        NativeMethods.MSLLHOOKSTRUCT info = (NativeMethods.MSLLHOOKSTRUCT)Marshal.PtrToStructure(
                            lParam, typeof(NativeMethods.MSLLHOOKSTRUCT));
                        bool inside = IsPointInsideRdpCanvasFast(info.pt);
                        if (inside)
                        {
                            _lastUserInputUtcMs = DateTime.UtcNow.Ticks / TimeSpan.TicksPerMillisecond;
                            if (!_remoteFocused)
                                ScheduleRemoteFocus(true);
                        }
                        else if (_remoteFocused)
                        {
                            ScheduleRemoteFocus(false);
                        }
                    }
                    catch { }
                }
            }
            return NativeMethods.CallNextHookEx(_mouseHook, nCode, wParam, lParam);
        }

        private IntPtr KeyboardHookCallback(int nCode, IntPtr wParam, IntPtr lParam)
        {
            if (nCode >= 0 && _connected && Visible)
            {
                try
                {
                    NativeMethods.KBDLLHOOKSTRUCT kb = (NativeMethods.KBDLLHOOKSTRUCT)Marshal.PtrToStructure(
                        lParam, typeof(NativeMethods.KBDLLHOOKSTRUCT));

                    if ((kb.flags & NativeMethods.LLKHF_INJECTED) != 0)
                        return NativeMethods.CallNextHookEx(_kbdHook, nCode, wParam, lParam);

                    if (_remoteFocused)
                        _lastUserInputUtcMs = DateTime.UtcNow.Ticks / TimeSpan.TicksPerMillisecond;

                    int msg = wParam.ToInt32();
                    bool isKeyUp = (msg == NativeMethods.WM_KEYUP || msg == NativeMethods.WM_SYSKEYUP);
                    uint vk = kb.vkCode;
                    uint scan = kb.scanCode;
                    bool isExt = (kb.flags & NativeMethods.LLKHF_EXTENDED) != 0 ||
                                 vk == NativeMethods.VK_LWIN || vk == NativeMethods.VK_RWIN;
                    bool altDown = (kb.flags & NativeMethods.LLKHF_ALTDOWN) != 0 ||
                                   (NativeMethods.GetAsyncKeyState(NativeMethods.VK_MENU) & 0x8000) != 0;
                    bool ctrlDown = (NativeMethods.GetAsyncKeyState(NativeMethods.VK_CONTROL) & 0x8000) != 0;
                    bool shiftDown = (NativeMethods.GetAsyncKeyState(NativeMethods.VK_SHIFT) & 0x8000) != 0;

                    // Handle release of Alt after a remote Alt+Tab / Alt+Esc combo
                    if (isKeyUp && _remoteAltComboUsed &&
                        (vk == NativeMethods.VK_MENU || vk == NativeMethods.VK_LMENU || vk == NativeMethods.VK_RMENU))
                    {
                        _remoteAltComboUsed = false;
                        uint altSc = (scan != 0) ? scan : 0x38u;
                        bool altExt = (kb.flags & NativeMethods.LLKHF_EXTENDED) != 0 || vk == NativeMethods.VK_RMENU;
                        BeginInvoke(new Action(() =>
                        {
                            SendRdpScancodes(
                                new short[] { VARIANT_TRUE },
                                new int[] { PackKeyData(altSc, altExt, true, false) });
                        }));
                        return new IntPtr(1);
                    }

                    // Handle release of LWin / RWin when initiated inside RDP
                    if (isKeyUp && _remoteWinDown && (vk == NativeMethods.VK_LWIN || vk == NativeMethods.VK_RWIN))
                    {
                        bool comboWasUsed = _remoteWinComboUsed;
                        uint winSc = _remoteWinScan;
                        _remoteWinDown = false;
                        _remoteWinComboUsed = false;

                        BeginInvoke(new Action(() =>
                        {
                            if (!comboWasUsed)
                            {
                                // Standalone Windows key tap -> open Remote Server Start Menu!
                                SendRemoteWindowsStartMenu(winSc);
                            }
                            else
                            {
                                // Release remote Windows modifier after Win+<Key> combo
                                SendRdpScancodes(
                                    new short[] { VARIANT_TRUE },
                                    new int[] { PackKeyData(winSc, true, true, false) });
                            }
                        }));
                        return new IntPtr(1);
                    }

                    // When NOT clicked inside RDP: let 100% of Win/Alt/Ctrl keys run on the LOCAL PC
                    if (!_remoteFocused || !IsOurWindowForeground())
                    {
                        if (_remoteFocused && !IsOurWindowForeground())
                            ScheduleRemoteFocus(false);
                        return NativeMethods.CallNextHookEx(_kbdHook, nCode, wParam, lParam);
                    }

                    // 1. Windows key press (LWin / RWin) -> capture locally, prepare tap or Win+<Key> combo
                    if (vk == NativeMethods.VK_LWIN || vk == NativeMethods.VK_RWIN)
                    {
                        if (!_remoteWinDown && !isKeyUp)
                        {
                            _remoteWinDown = true;
                            _remoteWinComboUsed = false;
                            _remoteWinScan = (scan != 0) ? scan : (vk == NativeMethods.VK_RWIN ? 0x5Cu : 0x5Bu);
                        }
                        return new IntPtr(1);
                    }

                    // 2. Any Win + <key> shortcut (Win+R, Win+E, Win+D, Win+X, Win+I, Win+Arrows...) -> remote via SendKeys
                    if (_remoteWinDown)
                    {
                        bool firstComboKey = !_remoteWinComboUsed && !isKeyUp;
                        if (firstComboKey)
                            _remoteWinComboUsed = true;
                        uint winSc = _remoteWinScan;
                        uint keySc = scan;
                        bool keyExt = isExt;
                        bool up = isKeyUp;

                        BeginInvoke(new Action(() =>
                        {
                            if (firstComboKey)
                            {
                                SendRdpScancodes(
                                    new short[] { VARIANT_FALSE, VARIANT_FALSE },
                                    new int[]
                                    {
                                        PackKeyData(winSc, true, false, false),
                                        PackKeyData(keySc, keyExt, false, false)
                                    });
                            }
                            else
                            {
                                SendRdpScancodes(
                                    new short[] { up ? VARIANT_TRUE : VARIANT_FALSE },
                                    new int[] { PackKeyData(keySc, keyExt, up, false) });
                            }
                        }));
                        return new IntPtr(1);
                    }

                    // 3. Alt+Tab, Alt+Esc, Alt+F4, Alt+Space -> remote via SendKeys
                    if (altDown && (vk == NativeMethods.VK_TAB || vk == NativeMethods.VK_ESCAPE ||
                                    vk == NativeMethods.VK_F4 || vk == NativeMethods.VK_SPACE))
                    {
                        bool firstAlt = !_remoteAltComboUsed && !isKeyUp;
                        if (firstAlt)
                            _remoteAltComboUsed = true;
                        uint keySc = scan;
                        bool keyExt = isExt;
                        bool up = isKeyUp;
                        bool sh = shiftDown;

                        BeginInvoke(new Action(() =>
                        {
                            if (firstAlt)
                            {
                                if (sh)
                                {
                                    SendRdpScancodes(
                                        new short[] { VARIANT_FALSE, VARIANT_FALSE, VARIANT_FALSE },
                                        new int[]
                                        {
                                            PackKeyData(0x38, false, false, true),
                                            PackKeyData(0x2A, false, false, true),
                                            PackKeyData(keySc, keyExt, false, true)
                                        });
                                }
                                else
                                {
                                    SendRdpScancodes(
                                        new short[] { VARIANT_FALSE, VARIANT_FALSE },
                                        new int[]
                                        {
                                            PackKeyData(0x38, false, false, true),
                                            PackKeyData(keySc, keyExt, false, true)
                                        });
                                }
                            }
                            else
                            {
                                SendRdpScancodes(
                                    new short[] { up ? VARIANT_TRUE : VARIANT_FALSE },
                                    new int[] { PackKeyData(keySc, keyExt, up, true) });
                            }
                        }));
                        return new IntPtr(1);
                    }

                    // 4. Ctrl+Esc / Ctrl+Shift+Esc -> atomic remote sequence via SendKeys
                    if (ctrlDown && vk == NativeMethods.VK_ESCAPE)
                    {
                        if (!isKeyUp)
                        {
                            bool sh = shiftDown;
                            BeginInvoke(new Action(() =>
                            {
                                if (sh)
                                {
                                    SendRdpScancodes(
                                        new short[] { VARIANT_FALSE, VARIANT_FALSE, VARIANT_FALSE, VARIANT_TRUE, VARIANT_TRUE, VARIANT_TRUE },
                                        new int[]
                                        {
                                            PackKeyData(0x1D, false, false, false),
                                            PackKeyData(0x2A, false, false, false),
                                            PackKeyData(0x01, false, false, false),
                                            PackKeyData(0x01, false, true, false),
                                            PackKeyData(0x2A, false, true, false),
                                            PackKeyData(0x1D, false, true, false)
                                        });
                                }
                                else
                                {
                                    SendRemoteWindowsStartMenu(0x5B);
                                }
                            }));
                        }
                        return new IntPtr(1);
                    }

                    // 5. PrintScreen -> remote server via SendKeys
                    if (vk == NativeMethods.VK_SNAPSHOT)
                    {
                        bool up = isKeyUp;
                        BeginInvoke(new Action(() =>
                        {
                            SendRdpScancodes(
                                new short[] { up ? VARIANT_TRUE : VARIANT_FALSE },
                                new int[] { PackKeyData(0x37, true, up, false) });
                        }));
                        return new IntPtr(1);
                    }
                }
                catch { }
            }
            return NativeMethods.CallNextHookEx(_kbdHook, nCode, wParam, lParam);
        }

        protected override CreateParams CreateParams
        {
            get
            {
                var cp = base.CreateParams;
                cp.Style = NativeMethods.WS_POPUP | NativeMethods.WS_CLIPSIBLINGS | NativeMethods.WS_CLIPCHILDREN | NativeMethods.WS_VISIBLE;
                cp.ExStyle |= NativeMethods.WS_EX_TOOLWINDOW;
                if (_parentHwnd != IntPtr.Zero && NativeMethods.IsWindow(_parentHwnd))
                {
                    // Setting cp.Parent on a WS_POPUP sets Win32 window ownership (GWLP_HWNDPARENT)
                    // with ZERO cross-process WS_CHILD AttachThreadInput coupling.
                    cp.Parent = _parentHwnd;
                }
                return cp;
            }
        }

        private void BindToOwner()
        {
            if (_parentHwnd == IntPtr.Zero || !IsHandleCreated || !NativeMethods.IsWindow(_parentHwnd))
                return;
            try
            {
                if (NativeMethods.GetWindow(Handle, NativeMethods.GW_OWNER) != _parentHwnd)
                {
                    NativeMethods.SetWindowLongPtr(Handle, NativeMethods.GWLP_HWNDPARENT, _parentHwnd);
                }
            }
            catch { }
        }

        protected override void OnHandleCreated(EventArgs e)
        {
            base.OnHandleCreated(e);
            BindToOwner();
            FitToParent();
        }

        protected override void OnShown(EventArgs e)
        {
            base.OnShown(e);
            BindToOwner();
            FitToParent();
            bool nsOk = CanQueryNonScriptable();
            Emit("{\"event\":\"ready\",\"hwnd\":" + Handle.ToInt64() + ",\"sendkeys\":" + (nsOk ? "true" : "false") + "}");
            BeginInvoke(new Action(ConnectRdp));
        }

        protected override void OnSizeChanged(EventArgs e)
        {
            base.OnSizeChanged(e);
            if (_ax != null && !_ax.IsDisposed)
            {
                _ax.Bounds = new Rectangle(0, 0, ClientSize.Width, ClientSize.Height);
            }
        }

        private void CreateRdpControl()
        {
            foreach (string cid in RdpClsids)
            {
                try
                {
                    var ax = new RdpAxHost(cid);
                    ((System.ComponentModel.ISupportInitialize)ax).BeginInit();
                    Controls.Add(ax);
                    ((System.ComponentModel.ISupportInitialize)ax).EndInit();
                    ax.CreateControl();
                    if (ax.Ocx != null)
                    {
                        _ax = ax;
                        _ax.Bounds = new Rectangle(0, 0, ClientSize.Width, ClientSize.Height);
                        var sink = new RdpEventSink(
                            Emit,
                            () =>
                            {
                                _connected = true;
                                _cachedInputHwnd = IntPtr.Zero;
                                _postConnectTries = 0;
                                _postConnectSync.Start();
                            },
                            () =>
                            {
                                _connected = true;
                                _loggedIn = true;
                                _cachedInputHwnd = IntPtr.Zero;
                                _postConnectTries = 0;
                                _postConnectSync.Start();
                            },
                            (reason) =>
                            {
                                _connected = false;
                                _loggedIn = false;
                                _cachedInputHwnd = IntPtr.Zero;
                                _postConnectSync.Stop();
                                if (!_quitting && !IsDisposed && IsHandleCreated)
                                {
                                    try
                                    {
                                        BeginInvoke(new Action(() =>
                                        {
                                            SetRemoteFocused(false);
                                            UninstallInputHooks();
                                        }));
                                    }
                                    catch { }
                                }
                            }
                        );
                        _ax.AttachEvents(sink);
                        return;
                    }
                    Controls.Remove(ax);
                    ax.Dispose();
                }
                catch
                {
                }
            }
            Emit("{\"event\":\"error\",\"message\":\"No se pudo inicializar MsRdpClient ActiveX.\"}");
        }

        private void FitToParent()
        {
            if (_ax != null && !_ax.IsDisposed)
            {
                int w = Math.Max(200, ClientSize.Width);
                int h = Math.Max(150, ClientSize.Height);
                _ax.Bounds = new Rectangle(0, 0, w, h);
            }
        }

        private void ConnectRdp()
        {
            if (_ax == null || _ax.Ocx == null) return;
            try
            {
                if (Visible)
                    InstallInputHooks();

                FitToParent();
                dynamic ocx = _ax.Ocx;

                try
                {
                    if ((short)ocx.Connected != 0)
                        ocx.Disconnect();
                }
                catch { }

                int w = Math.Max(800, Math.Min(8192, (Width / 2) * 2));
                int h = Math.Max(600, Math.Min(8192, (Height / 2) * 2));
                _lastAppliedW = w;
                _lastAppliedH = h;
                _cachedInputHwnd = IntPtr.Zero;
                SetRemoteFocused(false);

                ocx.Server = _host;
                if (!string.IsNullOrEmpty(_user)) ocx.UserName = _user;
                if (!string.IsNullOrEmpty(_domain)) ocx.Domain = _domain;
                ocx.DesktopWidth = w;
                ocx.DesktopHeight = h;
                ocx.ColorDepth = 32;
                ocx.FullScreenTitle = "Crashing-RDP — " + _host;

                try { ocx.SecuredSettings2.KeyboardHookMode = 0; }
                catch
                {
                    try { ocx.SecuredSettings.KeyboardHookMode = 0; } catch { }
                }

                dynamic adv = ocx.AdvancedSettings9;
                adv.RDPPort = _port;
                adv.EnableCredSspSupport = true;
                adv.NegotiateSecurityLayer = true;
                adv.AuthenticationLevel = 2u;
                adv.SmartSizing = _smartSizing;
                adv.RedirectClipboard = _clipboard;
                adv.RedirectDrives = _drives;
                adv.DisplayConnectionBar = true;
                adv.PinConnectionBar = false;
                adv.EnableAutoReconnect = true;
                try { adv.MaxReconnectAttempts = 10; } catch { }
                try { adv.KeepAliveInterval = 30000; } catch { }
                try { adv.MinutesToIdleTimeout = 0; } catch { }
                adv.Compress = 1;
                try { adv.GrabFocusOnConnect = false; } catch { }

                if (!string.IsNullOrEmpty(_password))
                {
                    adv.ClearTextPassword = _password;
                }
                else
                {
                    try { ocx.PromptForCredentials = true; } catch { }
                }

                ocx.Connect();
            }
            catch (Exception ex)
            {
                string safe = ex.Message.Replace("\\", "\\\\").Replace("\"", "'").Replace("\r", " ").Replace("\n", " ");
                Emit("{\"event\":\"error\",\"message\":\"" + safe + "\"}");
            }
        }

        private void ApplyDynamicDisplaySettings(int w, int h, int scale, bool force)
        {
            if (!_connected || _ax == null || _ax.Ocx == null) return;
            int evenW = Math.Max(800, Math.Min(8192, (w / 2) * 2));
            int evenH = Math.Max(600, Math.Min(8192, (h / 2) * 2));

            if (!force && Math.Abs(evenW - _lastAppliedW) < 8 && Math.Abs(evenH - _lastAppliedH) < 8)
                return;

            uint uw = (uint)evenW;
            uint uh = (uint)evenH;
            uint physW = (uint)Math.Max(100, Math.Min(10000, (int)Math.Round(evenW * 25.4 / 96.0)));
            uint physH = (uint)Math.Max(100, Math.Min(10000, (int)Math.Round(evenH * 25.4 / 96.0)));
            uint usc = (uint)Math.Max(100, Math.Min(300, scale));

            dynamic ocx = _ax.Ocx;
            bool ok = false;
            try
            {
                ocx.UpdateSessionDisplaySettings(uw, uh, physW, physH, 0u, usc, 100u);
                ok = true;
            }
            catch
            {
                try
                {
                    ocx.UpdateSessionDisplaySettings(uw, uh, physW, physH, 0u, 100u, 100u);
                    ok = true;
                }
                catch { }
            }

            if (ok)
            {
                _lastAppliedW = evenW;
                _lastAppliedH = evenH;
            }
            // Note: NEVER fall back to ocx.Reconnect(uw, uh) — SmartSizing already scales cleanly
            // without dropping live Terminal Server / RDS sessions!
        }

        private void CapturePng(string path)
        {
            if (string.IsNullOrEmpty(path) || !Visible || Width < 60 || Height < 60 || !IsOurWindowForeground()) return;
            try
            {
                using (var bmp = new Bitmap(Width, Height, PixelFormat.Format32bppArgb))
                {
                    using (var g = Graphics.FromImage(bmp))
                    {
                        IntPtr hdc = g.GetHdc();
                        bool ok = NativeMethods.PrintWindow(Handle, hdc, 2);
                        if (!ok) ok = NativeMethods.PrintWindow(Handle, hdc, 0);
                        g.ReleaseHdc(hdc);
                        if (!ok)
                        {
                            var pt = PointToScreen(Point.Empty);
                            g.CopyFromScreen(pt, Point.Empty, Size);
                        }
                    }
                    using (var thumb = new Bitmap(640, 360))
                    using (var tg = Graphics.FromImage(thumb))
                    {
                        tg.InterpolationMode = System.Drawing.Drawing2D.InterpolationMode.HighQualityBicubic;
                        tg.DrawImage(bmp, 0, 0, 640, 360);
                        thumb.Save(path, ImageFormat.Png);
                    }
                }
                Emit("{\"event\":\"captured\"}");
            }
            catch { }
        }

        private void StartCommandReader()
        {
            var t = new Thread(() =>
            {
                try
                {
                    string line;
                    while ((line = Console.ReadLine()) != null)
                    {
                        string cmd = line.Trim();
                        if (string.IsNullOrEmpty(cmd)) continue;
                        if (IsDisposed || !IsHandleCreated) break;
                        BeginInvoke(new Action(() => HandleCommand(cmd)));
                    }
                }
                catch { }
            }) { IsBackground = true };
            t.Start();
        }

        private void HandleCommand(string cmd)
        {
            try
            {
                if (cmd.StartsWith("RECT:"))
                {
                    var parts = cmd.Substring(5).Split(',');
                    int x = 0, y = 0, w = 0, h = 0, sVal = 100;
                    if (parts.Length >= 4 &&
                        int.TryParse(parts[0], out x) &&
                        int.TryParse(parts[1], out y) &&
                        int.TryParse(parts[2], out w) &&
                        int.TryParse(parts[3], out h))
                    {
                        if (x <= -20000 || y <= -20000)
                            return;
                        _isOffscreenMinimized = false;
                        BindToOwner();
                        int sc = (parts.Length >= 5 && int.TryParse(parts[4], out sVal)) ? sVal : 100;
                        int cw = Math.Max(200, w);
                        int ch = Math.Max(150, h);
                        bool sizeChanged = (cw != Width || ch != Height);
                        NativeMethods.SetWindowPos(
                            Handle, IntPtr.Zero, x, y, cw, ch,
                            NativeMethods.SWP_NOZORDER | NativeMethods.SWP_NOACTIVATE | NativeMethods.SWP_ASYNCWINDOWPOS);
                        if (sizeChanged)
                        {
                            if (_ax != null && !_ax.IsDisposed)
                            {
                                _ax.Bounds = new Rectangle(0, 0, cw, ch);
                            }
                            _pendingW = cw;
                            _pendingH = ch;
                            _pendingScale = sc;
                            _resizeDebounce.Stop();
                            _resizeDebounce.Start();
                        }
                    }
                }
                else if (cmd.StartsWith("RESIZE:"))
                {
                    var parts = cmd.Substring(7).Split(',');
                    int w = 0, h = 0, sVal = 100;
                    if (parts.Length >= 2 && int.TryParse(parts[0], out w) && int.TryParse(parts[1], out h))
                    {
                        int sc = (parts.Length >= 3 && int.TryParse(parts[2], out sVal)) ? sVal : 100;
                        int cw = Math.Max(200, w);
                        int ch = Math.Max(150, h);
                        NativeMethods.SetWindowPos(
                            Handle, IntPtr.Zero, Left, Top, cw, ch,
                            NativeMethods.SWP_NOZORDER | NativeMethods.SWP_NOACTIVATE | NativeMethods.SWP_ASYNCWINDOWPOS);
                        if (_ax != null && !_ax.IsDisposed)
                        {
                            _ax.Bounds = new Rectangle(0, 0, cw, ch);
                        }
                        _pendingW = cw;
                        _pendingH = ch;
                        _pendingScale = sc;
                        _resizeDebounce.Stop();
                        _resizeDebounce.Start();
                    }
                }
                else if (cmd == "FIT")
                {
                    FitToParent();
                    ApplyDynamicDisplaySettings(Width, Height, _pendingScale, true);
                }
                else if (cmd == "SHOW")
                {
                    Visible = true;
                    BindToOwner();
                    InstallInputHooks();
                    FitToParent();
                    _resizeDebounce.Stop();
                    _resizeDebounce.Start();
                }
                else if (cmd == "HIDE")
                {
                    SetRemoteFocused(false);
                    UninstallInputHooks();
                    Visible = false;
                }
                else if (cmd == "SUSPEND_HOOKS")
                {
                    SetRemoteFocused(false);
                    UninstallInputHooks();
                }
                else if (cmd == "MINIMIZE_OFFSCREEN")
                {
                    SetRemoteFocused(false);
                    UninstallInputHooks();
                    if (!_isOffscreenMinimized && Left > -20000 && Top > -20000)
                    {
                        _savedX = Left;
                        _savedY = Top;
                    }
                    _isOffscreenMinimized = true;
                    NativeMethods.SetWindowPos(
                        Handle, IntPtr.Zero, -32000, -32000, 0, 0,
                        NativeMethods.SWP_NOSIZE | NativeMethods.SWP_NOZORDER | NativeMethods.SWP_NOACTIVATE | NativeMethods.SWP_ASYNCWINDOWPOS);
                }
                else if (cmd == "RESTORE_ONSCREEN")
                {
                    BindToOwner();
                    if (_isOffscreenMinimized)
                    {
                        _isOffscreenMinimized = false;
                        if (_savedX > -20000 && _savedY > -20000)
                        {
                            NativeMethods.SetWindowPos(
                                Handle, IntPtr.Zero, _savedX, _savedY, 0, 0,
                                NativeMethods.SWP_NOSIZE | NativeMethods.SWP_NOZORDER | NativeMethods.SWP_NOACTIVATE | NativeMethods.SWP_ASYNCWINDOWPOS);
                        }
                    }
                    if (Visible && _connected && IsOurWindowForeground())
                        InstallInputHooks();
                }
                else if (cmd == "RESUME_HOOKS")
                {
                    if (Visible && _connected && IsOurWindowForeground())
                        InstallInputHooks();
                }
                else if (cmd == "RELEASE_FOCUS")
                {
                    SetRemoteFocused(false);
                }
                else if (cmd == "GRAB_FOCUS")
                {
                    InstallInputHooks();
                    IntPtr target = FindInputHwnd();
                    if (target != IntPtr.Zero)
                    {
                        try { NativeMethods.SetFocus(target); } catch { }
                    }
                    SetRemoteFocused(true);
                }
                else if (cmd == "SEND_WIN_KEY")
                {
                    SendRemoteWindowsStartMenu(0x5B);
                }
                else if (cmd == "KEEPALIVE_TICK")
                {
                    SendKeepAliveNudge();
                }
                else if (cmd == "RECONNECT")
                {
                    ConnectRdp();
                }
                else if (cmd == "DISCONNECT")
                {
                    SetRemoteFocused(false);
                    UninstallInputHooks();
                    try { if (_ax != null && _ax.Ocx != null) ((dynamic)_ax.Ocx).Disconnect(); } catch { }
                }
                else if (cmd == "FULLSCREEN")
                {
                    try { if (_ax != null && _ax.Ocx != null && _connected) ((dynamic)_ax.Ocx).FullScreen = true; } catch { }
                }
                else if (cmd.StartsWith("CAPTURE:"))
                {
                    CapturePng(cmd.Substring(8).Trim());
                }
                else if (cmd == "QUIT")
                {
                    _quitting = true;
                    UninstallInputHooks();
                    SetRemoteFocused(false, suppressEmit: true);
                    Visible = false;
                    var exitWatchdog = new Thread(() =>
                    {
                        Thread.Sleep(1100);
                        try { Environment.Exit(0); } catch { }
                    }) { IsBackground = true };
                    exitWatchdog.Start();
                    try { if (_ax != null && _ax.Ocx != null && _connected) ((dynamic)_ax.Ocx).Disconnect(); } catch { }
                    Close();
                    Application.Exit();
                }
            }
            catch { }
        }

        private void SendKeepAliveNudge()
        {
            if (!_connected || _ax == null || _ax.IsDisposed)
                return;

            // Skip only if the user actively typed/moved inside this remote session within the last 30s
            long nowMs = DateTime.UtcNow.Ticks / TimeSpan.TicksPerMillisecond;
            if (_remoteFocused && (nowMs - _lastUserInputUtcMs) < 30000L)
                return;

            try
            {
                // 1. Primary (works even when tab is hidden or app is minimized):
                // Send harmless F15 (scancode 0x66) directly via IMsRdpClientNonScriptable::SendKeys.
                // Resets Windows Server / RDS MaxIdleTime & screensaver without typing or triggering shortcuts.
                SendRdpScancodes(
                    new short[] { VARIANT_FALSE, VARIANT_TRUE },
                    new int[]
                    {
                        PackKeyData(0x66, false, false, false),
                        PackKeyData(0x66, false, true, false)
                    });

                // 2. Secondary (when visible): subtle 1px alternating WM_MOUSEMOVE inside client area
                if (Visible)
                {
                    IntPtr target = FindInputHwnd();
                    if (target != IntPtr.Zero)
                    {
                        int cx = Math.Max(40, Width / 2);
                        int cy = Math.Max(40, Height / 2);
                        int dx = (_keepAlivePhase & 1) == 0 ? 1 : 0;
                        _keepAlivePhase++;
                        IntPtr lParam = (IntPtr)(((cy & 0xFFFF) << 16) | ((cx + dx) & 0xFFFF));
                        NativeMethods.PostMessage(target, NativeMethods.WM_MOUSEMOVE, IntPtr.Zero, lParam);
                    }
                }
            }
            catch { }
        }

        private static readonly object _emitLock = new object();
        private static void Emit(string jsonLine)
        {
            lock (_emitLock)
            {
                try
                {
                    Console.WriteLine(jsonLine);
                    Console.Out.Flush();
                }
                catch { }
            }
        }
    }

    internal static class Program
    {
        [STAThread]
        private static void Main(string[] args)
        {
            NativeMethods.EnablePerMonitorV2Dpi();
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);

            IntPtr parent = IntPtr.Zero;
            for (int i = 0; i < args.Length - 1; i++)
            {
                long val = 0;
                if ((args[i] == "--owner" || args[i] == "--parent") && long.TryParse(args[i + 1], out val))
                {
                    parent = new IntPtr(val);
                }
            }

            Application.Run(new EmbeddedRdpForm(parent));
        }
    }
}
