using System.Text.Json;

namespace Lumora.Dynamo.Core;

public sealed record Receipt(string PayloadHash, string CredentialHash, string State, string Summary);
public interface IReceiptStore
{
    IDisposable Acquire(string key);
    Receipt? Read(string key);
    void Write(string key, Receipt receipt);
}

/// <summary>Per-user receipts, shared across host restarts. Contains no bearer tokens or model payloads.</summary>
public sealed class FileReceiptStore : IReceiptStore
{
    private readonly string directory;
    public FileReceiptStore(string? directory = null) => this.directory = directory ?? Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Lumora", "Dynamo", "receipts");
    private string PathFor(string key, string extension)
    {
        if (key.Length != 64 || key.Any(c => !Uri.IsHexDigit(c))) throw new LumoraException("INVALID_RECEIPT_KEY");
        Directory.CreateDirectory(directory);
        return Path.Combine(directory, key + extension);
    }
    public IDisposable Acquire(string key)
    {
        try { return new FileStream(PathFor(key, ".lock"), FileMode.OpenOrCreate, FileAccess.ReadWrite, FileShare.None); }
        catch (IOException) { throw new LumoraException("EXECUTION_BUSY_OR_STORE_UNAVAILABLE"); }
        catch (UnauthorizedAccessException) { throw new LumoraException("RECEIPT_STORE_UNAVAILABLE"); }
    }
    public Receipt? Read(string key)
    {
        try
        {
            var path = PathFor(key, ".json");
            return File.Exists(path) ? JsonSerializer.Deserialize<Receipt>(File.ReadAllText(path))
                ?? throw new LumoraException("INVALID_RECEIPT") : null;
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or JsonException)
        { throw new LumoraException("RECEIPT_STORE_UNAVAILABLE"); }
    }
    public void Write(string key, Receipt receipt)
    {
        var temp = "";
        try
        {
            var path = PathFor(key, ".json");
            temp = path + "." + Guid.NewGuid().ToString("N") + ".tmp";
            File.WriteAllText(temp, JsonSerializer.Serialize(receipt));
            File.Move(temp, path, true);
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException)
        { throw new LumoraException("RECEIPT_STORE_UNAVAILABLE"); }
        finally { try { if (temp.Length > 0 && File.Exists(temp)) File.Delete(temp); } catch (IOException) { } catch (UnauthorizedAccessException) { } }
    }
}
