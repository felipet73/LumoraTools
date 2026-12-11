using System.Windows.Forms;
using Autodesk.Navisworks.Api.Plugins;

namespace Lumora.Navisworks
{
    /// <summary>"Lumora" ribbon tab with the commands that open or reload the panel.</summary>
    [Plugin("LumoraRibbon", "LUMR", DisplayName = "Lumora")]
    [RibbonLayout("LumoraRibbon.xaml")]
    [RibbonTab("ID_LumoraTab", DisplayName = "Lumora")]
    [Command("ID_OpenLumora", DisplayName = "Abrir Lumora",
        ToolTip = "Abre el panel de LumoraNet: modelos, cantidades y archivos del proyecto")]
    [Command("ID_ReloadLumora", DisplayName = "Recargar",
        ToolTip = "Vuelve a cargar el panel de LumoraNet")]
    public sealed class LumoraRibbon : CommandHandlerPlugin
    {
        public override int ExecuteCommand(string name, params string[] parameters)
        {
            var pane = LumoraPane.Show();
            if (name == "ID_ReloadLumora") pane?.Reload();
            return 0;
        }

        public override CommandState CanExecuteCommand(string name) => new CommandState(true);
    }

    /// <summary>Dockable pane that hosts the LumoraNet panel in WebView2.</summary>
    [Plugin("LumoraPane", "LUMR", DisplayName = "Lumora")]
    [DockPanePlugin(440, 720, FixedSize = false, AutoScroll = false, MinimumWidth = 320, MinimumHeight = 360)]
    public sealed class LumoraPane : DockPanePlugin
    {
        private NavisWebPane? control;

        public override Control CreateControlPane()
        {
            control = new NavisWebPane();
            control.CreateControl();
            return control;
        }

        public override void DestroyControlPane(Control pane)
        {
            pane.Dispose();
            control = null;
        }

        /// <summary>Loads and shows the pane; returns its WebView2 page once created.</summary>
        internal static NavisWebPane? Show()
        {
            var record = Autodesk.Navisworks.Api.Application.Plugins.FindPlugin("LumoraPane.LUMR");
            if (record is not DockPanePluginRecord dock || !dock.IsEnabled) return null;
            if (!dock.IsLoaded) dock.LoadPlugin();
            if (dock.LoadedPlugin is not LumoraPane pane) return null;
            pane.Visible = true;
            return pane.control;
        }
    }
}
