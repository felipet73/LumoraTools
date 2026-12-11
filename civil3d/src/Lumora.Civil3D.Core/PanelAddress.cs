namespace Lumora.Civil3D;

/// <summary>Address of the Civil 3D tools panel: LUMORA_WEB_URL or the local development server.</summary>
public static class PanelAddress
{
    public const string Setting = "LUMORA_WEB_URL";
    public const string Default = "http://127.0.0.1:4305/tools/civil3d/";

    public static Uri? Resolve(string? configured)
    {
        var address = string.IsNullOrWhiteSpace(configured) ? Default : configured.Trim();
        if (!Uri.TryCreate(address, UriKind.Absolute, out var url) || !CivilProtocol.IsSafeUrl(url.AbsoluteUri))
            return null;
        var path = url.AbsolutePath.TrimEnd('/');
        if (path.EndsWith("/tools/civil3d", StringComparison.Ordinal)) { }
        else if (path.EndsWith("/tools", StringComparison.Ordinal)) path += "/civil3d";
        else path += "/tools/civil3d";
        return new UriBuilder(url) { Path = path + "/", Query = string.Empty, Fragment = string.Empty }.Uri;
    }
}
