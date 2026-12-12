using System.Text.RegularExpressions;

namespace Lumora.Dynamo.Core;

/// <summary>Names an operator-configured environment profile, never a bearer token.</summary>
public sealed class Connection
{
    public string Profile { get; }
    public Connection(string profile = "LUMORA")
    {
        if (!Regex.IsMatch(profile ?? "", "^[A-Za-z_][A-Za-z0-9_]{0,63}$"))
            throw new LumoraException("INVALID_PROFILE");
        Profile = profile!;
    }
    public override string ToString() => $"Lumora · {Profile} (credenciales fuera del gráfico)";

    internal (Uri Url, string Token) Resolve(Func<string, string?> environment)
    {
        var address = environment(Profile + "_API_URL");
        if (!Uri.TryCreate(address, UriKind.Absolute, out var uri) ||
            !(uri.Scheme == "https" || uri.Scheme == "http" && uri.IsLoopback) ||
            !string.IsNullOrEmpty(uri.UserInfo + uri.Query + uri.Fragment))
            throw new LumoraException("INVALID_API_URL");
        var token = environment(Profile + "_AUTOMATION_TOKEN") ?? "";
        if (!Regex.IsMatch(token, "^lmn_[A-Za-z0-9_-]{20,80}$"))
            throw new LumoraException("AUTOMATION_TOKEN_REQUIRED");
        return (new Uri(uri.AbsoluteUri.TrimEnd('/') + "/"), token);
    }
}

/// <summary>Stable, credential-free errors suitable for Dynamo warnings.</summary>
public sealed class LumoraException(string code) : Exception("Lumora · " + code)
{
    public string Code { get; } = code;
}
