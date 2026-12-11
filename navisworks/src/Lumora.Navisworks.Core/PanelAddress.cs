using System;

namespace Lumora.Navisworks
{
    /// <summary>Address of the Navisworks tools panel: LUMORA_WEB_URL or the local development server.</summary>
    public static class PanelAddress
    {
        public const string Setting = "LUMORA_WEB_URL";
        public const string Default = "http://127.0.0.1:4305/tools/navisworks/";

        public static Uri? Resolve(string? configured)
        {
            var address = string.IsNullOrWhiteSpace(configured) ? Default : configured!.Trim();
            if (!Uri.TryCreate(address, UriKind.Absolute, out var url) || !NavisProtocol.IsSafeUrl(url.AbsoluteUri))
                return null;
            var path = url.AbsolutePath.TrimEnd('/');
            if (path.EndsWith("/tools/navisworks", StringComparison.Ordinal)) { }
            else if (path.EndsWith("/tools", StringComparison.Ordinal)) path += "/navisworks";
            else path += "/tools/navisworks";
            return new UriBuilder(url) { Path = path + "/", Query = string.Empty, Fragment = string.Empty }.Uri;
        }
    }
}
