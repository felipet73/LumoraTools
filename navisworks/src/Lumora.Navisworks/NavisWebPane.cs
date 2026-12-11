using System;
using System.Drawing;
using System.IO;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

namespace Lumora.Navisworks
{
    /// <summary>WebView2 page of the Lumora pane, bound to <see cref="NavisBridge"/>.</summary>
    internal sealed class NavisWebPane : UserControl
    {
        private readonly Uri? portal = PanelAddress.Resolve(Environment.GetEnvironmentVariable(PanelAddress.Setting));
        private readonly Label status = new() { Dock = DockStyle.Fill, Padding = new Padding(12), AutoSize = false };
        private WebView2? browser;
        private bool started;

        internal NavisWebPane()
        {
            BackColor = SystemColors.Window;
            status.Text = portal is null
                ? $"Configura {PanelAddress.Setting} con la URL HTTPS de LumoraNet y reinicia Navisworks."
                : "Cargando LumoraNet…";
            Controls.Add(status);
            HandleCreated += (_, _) => _ = StartAsync();
        }

        internal void Reload()
        {
            if (browser?.CoreWebView2 is { } core && portal is not null) core.Navigate(portal.AbsoluteUri);
            else _ = StartAsync(force: true);
        }

        private async Task StartAsync(bool force = false)
        {
            if (portal is null || IsDisposed || (started && !force)) return;
            started = true;
            try
            {
                var profile = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                    "Lumora", "Navisworks", "WebView2");
                var environment = await CoreWebView2Environment.CreateAsync(userDataFolder: profile);
                if (IsDisposed) return;
                if (browser is null)
                {
                    browser = new WebView2 { Dock = DockStyle.Fill };
                    Controls.Add(browser);
                    browser.BringToFront();
                }
                await browser.EnsureCoreWebView2Async(environment);
                if (IsDisposed) return;
                Configure(browser.CoreWebView2);
                status.Visible = false;
                browser.CoreWebView2.Navigate(portal.AbsoluteUri);
            }
            catch (WebView2RuntimeNotFoundException)
            {
                started = false;
                ShowStatus("Instala Microsoft Edge WebView2 Runtime y pulsa Lumora › Recargar.");
            }
            catch (Exception error)
            {
                started = false;
                ShowStatus($"No se pudo abrir LumoraNet ({error.Message}). Pulsa Lumora › Recargar.");
            }
        }

        private void ShowStatus(string text)
        {
            status.Text = text;
            status.Visible = true;
            status.BringToFront();
        }

        private void Configure(CoreWebView2 core)
        {
            core.Settings.AreHostObjectsAllowed = false;
            core.Settings.IsWebMessageEnabled = true;
            core.WebMessageReceived += (_, args) =>
            {
                // Only the configured panel page may talk to the model.
                if (!IsPanel(args.Source) || !IsPanel(core.Source)) return;
                var message = args.WebMessageAsJson;
                // Navisworks' API runs on the UI thread: answer after the current event.
                BeginInvoke(new Action(() =>
                {
                    if (IsDisposed || !IsPanel(core.Source)) return;
                    var reply = NavisBridge.Respond(message);
                    if (reply is not null) core.PostWebMessageAsJson(reply);
                }));
            };
            core.NavigationStarting += (_, args) =>
            {
                if (!NavisProtocol.IsSafeUrl(args.Uri)) args.Cancel = true;
            };
            core.NewWindowRequested += (_, args) =>
            {
                args.Handled = true;
                if (args.IsUserInitiated && NavisProtocol.IsSafeUrl(args.Uri))
                    System.Diagnostics.Process.Start(new System.Diagnostics.ProcessStartInfo(args.Uri) { UseShellExecute = true });
            };
        }

        private bool IsPanel(string source) =>
            portal is not null && Uri.TryCreate(source, UriKind.Absolute, out var address)
            && string.Equals(address.GetLeftPart(UriPartial.Authority), portal.GetLeftPart(UriPartial.Authority),
                StringComparison.OrdinalIgnoreCase)
            && address.AbsolutePath.StartsWith(portal.AbsolutePath, StringComparison.Ordinal);

        protected override void Dispose(bool disposing)
        {
            if (disposing)
            {
                browser?.Dispose();
                browser = null;
            }
            base.Dispose(disposing);
        }
    }
}
