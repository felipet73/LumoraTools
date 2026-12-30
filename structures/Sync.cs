using System;
using System.IO;
using System.Linq;
using System.Net.Http;
using System.Runtime.Serialization.Json;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;

namespace Lumora.Structures
{
    public sealed class Change
    {
        public string id, state;
        public Member native, blender;
    }
    public sealed class Review
    {
        public string source, model, revision;
        public Change[] rows;
        public FactorBook book;

        public void Check(Packet live)
        {
            live.Validate(source, model);
            if (rows == null || rows.Length != live.members.Length || string.IsNullOrEmpty(revision))
                throw new InvalidDataException("Cambió la selección. Vuelve a comparar.");
            var now = live.members.ToDictionary(x => x.id);
            foreach (var row in rows)
            {
                if (row.native == null || row.id != row.native.id || !now.TryGetValue(row.id, out var actual))
                    throw new InvalidDataException("Cambió la barra de origen.");
                Sync.Match(row.native, actual);
                now.Remove(row.id);
            }
        }
    }
    public sealed class Request
    {
        public string type, scope, revision, id;
        public Packet packet;
        public string[] ids;
        public double[] delta;
        public string operation;
        public ForcePoint[] samples;
        public string proof;
        public Factor[] terms;
        public string donor, key, combo, caseName;
        public double value, factor;
        public bool overwrite;
    }
    public sealed class Reply<T>
    {
        public string id, type, error;
        public bool ok;
        public T result;
    }

    // Send selections only to the Blender loopback service. Never follow redirects or use a proxy.
    internal sealed class Sync
    {
        readonly int port;
        readonly string token;
        public readonly string scope;
        public Sync(string code, string host, string path)
        {
            var match = Regex.Match(code.Trim(), @"\A(\d{5}):([a-zA-Z0-9_-]{32})\z");
            if (!match.Success || !int.TryParse(match.Groups[1].Value, out port) || port < 48731 || port > 48760)
                throw new InvalidDataException("Pega el código de vínculo de Blender.");
            token = match.Groups[2].Value;
            if (string.IsNullOrWhiteSpace(path) || !Path.IsPathRooted(path))
                throw new InvalidDataException("Guarda el modelo antes de vincularlo.");
            using (var sha = SHA256.Create())
                scope = string.Concat(sha.ComputeHash(Encoding.UTF8.GetBytes(host + "/" + Path.GetFullPath(path).ToUpperInvariant())).Select(x => x.ToString("x2")));
        }
        public T Call<T>(string action, Request request) where T : class
        {
            request.scope = scope;
            request.type = "lumora.blender.member" + action;
            request.id = Guid.NewGuid().ToString("N");
            using (var buffer = new MemoryStream())
            using (var client = new HttpClient(new HttpClientHandler { AllowAutoRedirect = false, UseProxy = false }))
            {
                new DataContractJsonSerializer(typeof(Request)).WriteObject(buffer, request);
                if (buffer.Length > 8 * 1024 * 1024) throw new InvalidDataException("Reduce el tamaño de la selección.");
                client.Timeout = TimeSpan.FromSeconds(90);
                client.MaxResponseContentBufferSize = 16 * 1024 * 1024;
                client.DefaultRequestHeaders.Add("X-Lumora-Token", token);
                using (var body = new StringContent(Encoding.UTF8.GetString(buffer.ToArray()), Encoding.UTF8, "application/json"))
                using (var http = client.PostAsync("http://127.0.0.1:" + port + "/lumora", body).GetAwaiter().GetResult())
                {
                    http.EnsureSuccessStatusCode();
                    using (var stream = http.Content.ReadAsStreamAsync().GetAwaiter().GetResult())
                    {
                        var reply = (Reply<T>)new DataContractJsonSerializer(typeof(Reply<T>)).ReadObject(stream);
                        if (reply == null || reply.id != request.id || reply.type != request.type + ".result" || !reply.ok || reply.result == null)
                            throw new InvalidDataException("Revisa la escena original en modo Objeto y vuelve a comparar. " + reply?.error);
                        return reply.result;
                    }
                }
            }
        }
        static bool Near(double[] a, double[] b, double tolerance) =>
            a == null ? b == null : b != null && a.Length == b.Length && Member.Length(Member.Sub(a, b)) <= tolerance;
        public static void Match(Member expected, Member actual)
        {
            expected.Validate();
            actual.Validate();
            Packet.Match(expected, actual);
            if (!Near(expected.start, actual.start, 0.05) || !Near(expected.end, actual.end, 0.05) ||
                expected.overrideName != actual.overrideName || !LineLoad.Same(expected.loads, actual.loads) ||
                expected.name != actual.name || expected.material != actual.material ||
                !Near(expected.section, actual.section, 0.001) || !Near(expected.normal, actual.normal, 1e-5))
                throw new InvalidDataException("Cambió el modelo. Vuelve a comparar " + expected.name);
        }
        public static void CheckAxis(Member original, Member desired)
        {
            original.Validate();
            desired.Validate();
            if (original.id != desired.id || original.name != desired.name || original.profile != desired.profile ||
                original.sourceGroup != desired.sourceGroup || original.material != desired.material || !Near(original.section, desired.section, 0.001) ||
                !Near(original.normal, desired.normal, 1e-5) ||
                !Near(Member.Unit(Member.Sub(original.end, original.start)), Member.Unit(Member.Sub(desired.end, desired.start)), 1e-5))
                throw new InvalidDataException("Solo se admiten desplazamientos y cambios de longitud sin giro. Revisa " + original.name);
        }
        // Validate every edit before the first write. Hosts do not provide a shared transaction.
        public static void Apply(Change[] changes, Action<Change, bool> write, Action commit, Action<Change> check = null)
        {
            int count = 0;
            try
            {
                foreach (var change in changes) { check?.Invoke(change); count++; write(change, false); }
                commit();
            }
            catch (Exception ex)
            {
                if (count == 0) throw;
                bool failed = false;
                foreach (var change in changes.Take(count).Reverse())
                    try { write(change, true); } catch { failed = true; }
                try { commit(); } catch { failed = true; }
                throw new InvalidOperationException((failed ? "Reversión incompleta. Revisa la copia y los nudos. " : "Se repusieron las barras. Verifica el modelo. ") + ex.Message, ex);
            }
        }
    }
}
